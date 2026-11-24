"""Read-only corpus operations isolated from the Windows MCP stdio runtime."""
from contextlib import redirect_stdout
import json
import os
from pathlib import Path
import sys

sys.path.insert(0,str(Path(os.environ.get('LOCALSTUDY_APP_DIR',Path(__file__).resolve().parent))))


def run(payload):
    from studio_core.ebook_sources import find_sources, collect_sources
    if payload['operation']=='find':
        return find_sources(payload['keyword'],payload.get('limit',10),payload.get('offset',0))
    if payload['operation']=='collect':
        return collect_sources(payload['selections'],keyword=payload.get('keyword',''))
    raise ValueError('지원하지 않는 전자책 작업입니다.')


if __name__=='__main__':
    try:
        with redirect_stdout(sys.stderr):
            result=run(json.loads(sys.stdin.read()))
        print(json.dumps(result,ensure_ascii=False))
    except Exception as error:
        print(f'{type(error).__name__}: {error}',file=sys.stderr)
        sys.exit(1)
