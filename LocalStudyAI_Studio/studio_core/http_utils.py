"""Shared HTTP request/response helpers for Studio and Ebook routes."""
from __future__ import annotations

import re
from urllib.parse import quote

from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse


async def read_json_dict(
    request,
    max_bytes: int | None = None,
    error: str = '올바른 요청 형식이 아닙니다.',
) -> dict:
    """Parse a JSON request body and ensure it is a dict within optional byte limits."""
    if max_bytes is not None and int(request.headers.get('content-length', '0')) > max_bytes:
        raise ValueError('요청이 너무 큽니다.')
    data = await request.json()
    if not isinstance(data, dict):
        raise ValueError(error)
    return data


async def run_json(
    operation,
    *args,
    error_status: int = 400,
    fallback_error: str | None = None,
    caught=(ValueError, RuntimeError, TypeError, KeyError),
) -> JSONResponse:
    """Execute a blocking operation in a threadpool and map failures to JSON errors."""
    try:
        return JSONResponse(await run_in_threadpool(operation, *args))
    except caught as exc:
        return JSONResponse({'error': str(exc)}, status_code=error_status)
    except Exception:
        if fallback_error:
            return JSONResponse({'error': fallback_error}, status_code=500)
        raise


def attachment_headers(title: str, ext: str) -> dict[str, str]:
    """Build an RFC 5987 UTF-8 Content-Disposition header for file downloads."""
    safe_title = re.sub(r'[^\w\- 가-힣]', '_', title).strip() or 'document'
    clean_ext = ext.lstrip('.')
    return {'Content-Disposition': f"attachment; filename*=UTF-8''{quote(safe_title)}.{clean_ext}"}
