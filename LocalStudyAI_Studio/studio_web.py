"""Start the local Studio web app and its embedded Streamlit tools."""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
from urllib.error import URLError
from urllib.request import build_opener, ProxyHandler
from uuid import NAMESPACE_URL, uuid5

APP = Path(__file__).resolve().parent
ROOT = APP.parent
HOST = "127.0.0.1"
TOOLS_PORT = 8502


def announce(message):
    print(message, flush=True)


def listening(port):
    try:
        with socket.create_connection((HOST, port), timeout=0.35):
            return True
    except OSError:
        return False


def probe(url):
    # Loopback probes must work even when Windows has a system HTTP proxy.
    try:
        with build_opener(ProxyHandler({})).open(url, timeout=1) as reply:
            return reply.read(1024)
    except (OSError, URLError, ValueError):
        return b""


def studio_ready(url):
    try:
        data = json.loads(probe(url + "api/studio/health"))
        identity = str(uuid5(NAMESPACE_URL, (APP / "web").as_uri()))
        return isinstance(data, dict) and data.get("service") == "LocalStudyAI Studio" and data.get("installation") == identity
    except (ValueError, UnicodeError):
        return False


def show_url(url, open_browser):
    announce(f"[준비 완료] Studio 메인 화면  {url}")
    if open_browser:
        try:
            import webbrowser
            if not webbrowser.open(url, new=2):
                announce("기본 브라우저에서 위 주소를 직접 열어 주세요.")
        except OSError as exc:
            announce(f"브라우저를 자동으로 열 수 없습니다. 위 주소를 직접 열어 주세요. ({exc})")


def stop_tools(child):
    import psutil
    # The Windows venv executable can start a second Python process.
    try:
        for process in psutil.Process(child.pid).children(recursive=True):
            try:
                args = process.cmdline()
                if "streamlit" in args and str(APP / "studio_app.py") in args:
                    process.terminate()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        pass
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--open-browser", action="store_true")
    parser.add_argument("--stop", action="store_true")
    parser.add_argument("--legacy-tools", action="store_true")
    options = parser.parse_args()
    from studio_core.studio_lifecycle import shutdown_signal, stop
    port = int(os.environ.get("LOCALSTUDY_WEB_PORT", "8501"))
    url = f"http://{HOST}:{port}/"
    if options.stop:
        stop(APP, lambda: studio_ready(url))
        return
    announce(f"[시작 확인] {url}")
    if port == TOOLS_PORT:
        raise SystemExit("8502는 보조 도구 전용입니다. 메인 포트를 8501로 설정해 주세요.")
    if listening(port):
        if studio_ready(url):
            announce("이 프로젝트의 Studio가 이미 실행 중입니다.")
            show_url(url, options.open_browser)
            return
        raise SystemExit(f"{port} 포트를 다른 프로그램 또는 이전 Studio가 사용 중입니다. 해당 실행 창을 종료한 뒤 다시 실행하세요.")

    with shutdown_signal(APP) as stopping:
        serve(port, url, options.open_browser, stopping, legacy_tools=options.legacy_tools)


def serve(port, url, open_browser, stopping, legacy_tools=False):
    from studio_core.studio_lifecycle import tools_process
    reuse_tools = legacy_tools and listening(TOOLS_PORT)
    if reuse_tools and (tools_process(APP) is None or probe(f"http://{HOST}:{TOOLS_PORT}/_stcore/health").strip() != b"ok"):
        raise SystemExit("8502 포트를 다른 프로그램이 사용 중입니다. 해당 프로그램을 확인한 뒤 다시 실행하세요.")

    for name, value in {"HF_HOME": ROOT/"models/huggingface", "HF_HUB_CACHE": ROOT/"models/huggingface/hub",
                        "TORCH_HOME": ROOT/"models/torch", "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}.items():
        os.environ.setdefault(name, str(value))
    import uvicorn
    from studio_core.web_api import create_app
    app = create_app(APP / "web")
    logs = ROOT / "studio_logs"
    logs.mkdir(exist_ok=True)
    tools_log = logs / "studio-tools.log"
    child = None
    if legacy_tools:
        announce(f"[보조 도구] {'기존 서버 연결' if reuse_tools else '시작 중'} · 로그  {tools_log}")
    else:
        announce("[단일 앱 모드] 모든 기능을 8501 포트에서 제공합니다.")
    try:
        if legacy_tools and not reuse_tools:
            with tools_log.open("a", encoding="utf-8") as log:
                child = subprocess.Popen(
                    [sys.executable, "-m", "streamlit", "run", str(APP / "studio_app.py"),
                     "--server.address", HOST, "--server.port", str(TOOLS_PORT), "--server.headless", "true",
                     "--browser.gatherUsageStats", "false"],
                    cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            deadline = time.monotonic() + 45
            while probe(f"http://{HOST}:{TOOLS_PORT}/_stcore/health").strip() != b"ok":
                if stopping():
                    return
                if child.poll() is not None or time.monotonic() >= deadline:
                    raise SystemExit(f"보조 도구를 시작하지 못했습니다. 로그를 확인하세요: {tools_log}")
                time.sleep(0.25)

        def when_ready():
            for _ in range(120):
                if stopping():
                    return
                if studio_ready(url):
                    show_url(url, open_browser)
                    return
                time.sleep(0.25)
            announce(f"응답 확인이 지연되고 있습니다. 실행 로그를 확인해 주세요. {url}")

        announce("[메인 서버] 시작 중 · 사용 중에는 이 창을 열어 두세요. 종료하려면 STOP_STUDIO.bat을 실행하거나 Ctrl+C를 누르세요.")
        threading.Thread(target=when_ready, daemon=True).start()
        class StudioServer(uvicorn.Server):
            async def on_tick(self, counter):
                return stopping() or await super().on_tick(counter)

        bind_host = HOST
        if os.environ.get("LOCALSTUDY_AUTH_TOKEN", "").strip():
            bind_host = os.environ.get("LOCALSTUDY_BIND_HOST", HOST).strip() or HOST
        config = uvicorn.Config(app, host=bind_host, port=port, log_level="info", access_log=False)
        if not stopping():
            StudioServer(config).run()
    finally:
        if child is not None:
            stop_tools(child)


if __name__ == "__main__":
    main()

