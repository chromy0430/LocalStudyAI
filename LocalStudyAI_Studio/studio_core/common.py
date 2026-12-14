from __future__ import annotations
from pathlib import Path
import hashlib
import json
import os
import re

ROOT = Path(os.environ.get('LOCALSTUDY_ROOT') or Path(__file__).resolve().parents[2]).resolve()
INDEX_DIR = ROOT / 'index'
PDF_DIR = ROOT / 'pdfs'
VIDEO_DIR = ROOT / 'videos'
DOCUMENT_DIR = ROOT / 'documents'
CODE_DIR = ROOT / 'code'
STUDIO_DIR = INDEX_DIR / 'studio'
STUDIO_PARTS = STUDIO_DIR / 'parts'
STUDIO_PREVIEWS = STUDIO_DIR / 'previews'
STUDIO_CACHE = STUDIO_DIR / 'cache'
JOBS_DIR = ROOT / 'studio_logs'

for folder in (PDF_DIR, VIDEO_DIR, DOCUMENT_DIR, CODE_DIR, INDEX_DIR, STUDIO_DIR, JOBS_DIR):
    folder.mkdir(parents=True, exist_ok=True)

KINDS = {
    'pdf_text': 'PDF 본문', 'pdf_image': 'PDF 그림·도표',
    'transcript': '영상 자막', 'video': '영상 화면', 'audio': '영상 음향',
    'text_document': '텍스트 문서', 'source_code': '소스코드',
}
VIDEO_EXTS = {'.mp4', '.mkv', '.mov', '.m4v', '.webm'}
PROVIDER_LABELS = {'ollama': 'Ollama (로컬)', 'gemini': 'Gemini API'}


def provider_label(provider: str) -> str:
    """Resolve an API provider key ('ollama' | 'gemini') to its display label."""
    if provider not in PROVIDER_LABELS:
        raise ValueError('모델 제공자가 올바르지 않습니다.')
    return PROVIDER_LABELS[provider]


def kind_group(kind: str) -> str:
    """Map an internal record kind into one of the four UI filter groups."""
    if kind.startswith('pdf_'):
        return 'pdf'
    if kind in ('video', 'audio', 'transcript'):
        return 'video'
    if kind == 'source_code':
        return 'code'
    return 'document'


def allowed_kinds_for_groups(groups) -> set[str]:
    """Expand UI source-type filter groups into concrete index record kinds."""
    wanted = set(groups)
    return {kind for kind in KINDS if kind_group(kind) in wanted}


def terminate_process_tree(
    pid: int,
    timeout: float = 5.0,
    force_kill: bool = False,
    include_self: bool = True,
) -> None:
    """Terminate or kill a process and all descendants without leaking orphaned workers."""
    import psutil
    try:
        proc = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return
    try:
        children = proc.children(recursive=True)
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        children = []
    if force_kill:
        targets = [*reversed(children), proc] if include_self else list(reversed(children))
    else:
        targets = [*children, proc] if include_self else list(children)
    for target in targets:
        try:
            target.kill() if force_kill else target.terminate()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    if timeout > 0 and not force_kill:
        _, alive = psutil.wait_procs(targets, timeout=timeout)
        for left in alive:
            try:
                left.kill()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

def within_root(rel_path: str) -> Path:
    resolved = (ROOT / rel_path).resolve()
    if not resolved.is_relative_to(ROOT):
        raise ValueError(f'허용되지 않는 파일 경로: {rel_path}')
    return resolved

def read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default
    except (ValueError, OSError):
        return default

def atomic_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(temporary, path)

def file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()

def file_key(path: Path) -> str:
    return hashlib.sha1(str(path.resolve()).encode('utf-8')).hexdigest()[:18]

def timecode(seconds: float | None) -> str:
    s = max(0, int(seconds or 0))
    return f'{s // 3600:02}:{(s // 60) % 60:02}:{s % 60:02}'

def safe_upload_name(name: str) -> str:
    name = Path(name.replace('\\', '/')).name
    name = re.sub(r'[^\w.()\- 가-힣]', '_', name, flags=re.UNICODE)
    if not name or name.startswith('.'):
        raise ValueError('사용할 수 없는 파일명입니다')
    return name
