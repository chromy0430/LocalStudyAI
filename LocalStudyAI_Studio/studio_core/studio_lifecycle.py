"""Cooperative Windows shutdown for a single Studio installation."""
from contextlib import contextmanager
import os
from pathlib import Path
import time
from uuid import NAMESPACE_URL, uuid5

import psutil


def event_name(app):
    return "Local\\LocalStudyAI.Stop." + str(uuid5(NAMESPACE_URL, app.resolve().as_uri()))


@contextmanager
def shutdown_signal(app):
    if os.name != "nt":
        yield lambda: False
        return

    import win32api
    import win32event
    handle = win32event.CreateEvent(None, True, False, event_name(app))
    try:
        if win32api.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            raise SystemExit("이 Studio가 시작 또는 종료 중입니다. 잠시 뒤 다시 실행해 주세요.")
        yield lambda: win32event.WaitForSingleObject(handle, 0) == win32event.WAIT_OBJECT_0
    finally:
        handle.Close()


def open_signal(app):
    import pywintypes
    import win32event
    try:
        return win32event.OpenEvent(win32event.EVENT_MODIFY_STATE, False, event_name(app))
    except pywintypes.error as exc:
        if exc.winerror == 2:  # ERROR_FILE_NOT_FOUND
            return None
        raise


def tools_process(app, port=8502):
    for conn in psutil.net_connections(kind="tcp"):
        if conn.status != psutil.CONN_LISTEN or conn.laddr.port != port or not conn.pid:
            continue
        try:
            process = psutil.Process(conn.pid)
            args = process.cmdline()
            if (conn.laddr.ip == "127.0.0.1" and process.name().lower() in ("python.exe", "pythonw.exe")
                    and args[1:4] == ["-m", "streamlit", "run"] and len(args) > 4
                    and Path(args[4]) == app / "studio_app.py"):
                return process
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return None


def stop(app, main_is_running):
    import win32event
    handle = open_signal(app)
    if handle is not None:
        try:
            win32event.SetEvent(handle)
        finally:
            handle.Close()
        print("[종료 중] 진행 중인 메인 서버 요청이 끝나기를 기다립니다.", flush=True)
        deadline = time.monotonic() + 90
        while True:
            handle = open_signal(app)
            if handle is None:
                break
            handle.Close()
            if time.monotonic() >= deadline:
                raise SystemExit("종료를 요청했습니다. 처리 중인 작업이 끝나면 서버가 닫힙니다. 잠시 뒤 다시 확인하세요.")
            time.sleep(0.2)
    elif main_is_running():
        raise SystemExit("이전 실행기가 동작 중입니다. 해당 Studio 실행 창에서 Ctrl+C로 한 번 종료해 주세요.")

    # A tools process reused after an earlier unclean exit has no owning launcher.
    orphan = tools_process(app)
    if orphan is not None:
        try:
            orphan.terminate()
            orphan.wait(timeout=10)
        except psutil.NoSuchProcess:
            pass
        except psutil.TimeoutExpired:
            raise SystemExit("이 프로젝트의 보조 도구가 아직 종료 중입니다.")
    print("[종료 완료] 이 프로젝트의 Studio 서버와 보조 도구가 종료된 상태입니다.", flush=True)

