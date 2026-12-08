"""Local and optional Gemini model adapter. Never substitutes fake vectors or invented model results."""
import base64
import ctypes
from ctypes import wintypes
import json
import os
import time
import httpx
import numpy as np
from . import store

BASE = 'http://127.0.0.1:11434'
GEMINI_BASE = 'https://generativelanguage.googleapis.com/v1beta'
EMBED_MODEL = os.environ.get('EXAM_EMBED_MODEL', 'embeddinggemma:latest')
EMBED_PROFILE = 'retrieval-v2'
_gemini_cache = (0.0, '', [])


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [('cbData', wintypes.DWORD), ('pbData', ctypes.POINTER(ctypes.c_char))]


def _key_file():
    return store.DATA / 'gemini_key.dpapi'


def _dpapi_protect(raw_bytes):
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(raw_bytes, len(raw_bytes))
    in_blob = _DATA_BLOB(len(raw_bytes), buf)
    out_blob = _DATA_BLOB()
    if not crypt32.CryptProtectData(ctypes.byref(in_blob), 'ExamStudio', None, None, None, 0, ctypes.byref(out_blob)):
        raise RuntimeError('Windows 보안 저장소 암호화에 실패했습니다.')
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def _dpapi_unprotect(enc_bytes):
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(enc_bytes, len(enc_bytes))
    in_blob = _DATA_BLOB(len(enc_bytes), buf)
    out_blob = _DATA_BLOB()
    if not crypt32.CryptUnprotectData(ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)):
        return b''
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)


def get_gemini_key():
    env_key = (os.environ.get('EXAM_GEMINI_API_KEY') or os.environ.get('GEMINI_API_KEY') or '').strip()
    if env_key:
        return env_key
    path = _key_file()
    if not path.is_file():
        return ''
    try:
        raw = path.read_bytes()
        if os.name == 'nt':
            return _dpapi_unprotect(raw).decode('utf-8').strip()
        return ''
    except OSError:
        return ''


def has_gemini_key():
    return bool(get_gemini_key())


def save_gemini_key(api_key):
    global _gemini_cache
    cleaned = (api_key or '').strip()
    _gemini_cache = (0.0, '', [])
    path = _key_file()
    if not cleaned:
        path.unlink(missing_ok=True)
        return False
    if len(cleaned) > 256 or any(c.isspace() for c in cleaned):
        raise ValueError('올바른 형식의 Gemini API 키를 입력해 주세요.')
    store.DATA.mkdir(parents=True, exist_ok=True)
    if os.name != 'nt':
        raise RuntimeError('Windows 보안 저장소에서만 키 저장을 지원합니다.')
    path.write_bytes(_dpapi_protect(cleaned.encode('utf-8')))
    return True


def is_gemini_model(model):
    return isinstance(model, str) and model.startswith('gemini:')


def gemini_catalog(api_key):
    global _gemini_cache
    if not api_key:
        return []
    now_t = time.monotonic()
    if _gemini_cache[1] == api_key and now_t - _gemini_cache[0] < 300:
        return _gemini_cache[2]
    try:
        with httpx.Client(timeout=httpx.Timeout(12, connect=6)) as client:
            resp = client.get(
                f'{GEMINI_BASE}/models',
                headers={'x-goog-api-key': api_key},
                params={'pageSize': 100},
            )
        resp.raise_for_status()
        items = resp.json().get('models', [])
    except (httpx.HTTPError, ValueError) as exc:
        raise RuntimeError('Gemini 모델 목록을 불러오지 못했습니다. API 키와 네트워크 상태를 확인하세요.') from exc

    excluded = ('tts', 'embedding', 'imagen', 'veo', 'aqa', 'audio', 'live', 'robotics')
    found = []
    for item in items:
        methods = item.get('supportedGenerationMethods') or []
        if 'generateContent' not in methods:
            continue
        short = item.get('name', '').removeprefix('models/')
        lower = short.lower()
        if not lower.startswith('gemini-') or any(tag in lower for tag in excluded):
            continue
        found.append({
            'name': f'gemini:{short}',
            'capabilities': ['completion', 'vision'],
            'digest': 'gemini-api',
        })
    found.sort(key=lambda m: (0 if 'flash' in m['name'] else 1, m['name']))
    _gemini_cache = (now_t, api_key, found)
    return found


def call(path, payload=None, timeout=300):
    try:
        with httpx.Client(timeout=httpx.Timeout(timeout, connect=8), trust_env=False) as client:
            response = client.get(BASE + path) if payload is None else client.post(BASE + path, json=payload)
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise RuntimeError('로컬 모델 요청에 실패했습니다. Ollama 실행 상태와 선택한 모델을 확인하세요.') from exc


def catalog():
    result = []
    ollama_err = None
    try:
        names = call('/api/tags', timeout=10).get('models', [])
        for item in names:
            caps = call('/api/show', {'model': item['name']}, timeout=10).get('capabilities', [])
            result.append({'name': item['name'], 'capabilities': caps, 'digest': item.get('digest', '')})
    except RuntimeError as exc:
        ollama_err = exc

    g_key = get_gemini_key()
    if g_key:
        try:
            result.extend(gemini_catalog(g_key))
        except RuntimeError:
            if not result and ollama_err:
                raise ollama_err
    elif ollama_err:
        raise ollama_err
    return result


def supports_vision(model):
    if not isinstance(model, str) or not model or len(model) > 150:
        return False
    if is_gemini_model(model):
        return has_gemini_key()
    try:
        caps = call('/api/show', {'model': model}, timeout=8).get('capabilities', [])
        return 'completion' in caps and 'vision' in caps
    except RuntimeError:
        return False


def require_model(model, vision=False):
    if not isinstance(model, str) or not model or len(model) > 150:
        raise ValueError('출제·인식 모델을 선택하세요.')
    if is_gemini_model(model):
        if not has_gemini_key():
            raise ValueError('Gemini 모델을 사용하려면 모델 설정에서 Gemini API 키를 저장하세요.')
        return ['completion', 'vision']
    caps = call('/api/show', {'model': model}, timeout=10).get('capabilities', [])
    if 'completion' not in caps:
        raise ValueError('선택한 모델은 문제 생성을 지원하지 않습니다.')
    if vision and 'vision' not in caps:
        raise ValueError('사진·도표를 읽으려면 이미지 인식을 지원하는 모델을 선택하세요.')
    return caps


def embedding_identity():
    tags = call('/api/tags', timeout=10).get('models', [])
    match = next((x for x in tags if x['name'] == EMBED_MODEL), None)
    if not match:
        raise ValueError(f'임베딩 모델 {EMBED_MODEL}을 Ollama에 설치하세요.')
    return EMBED_MODEL + '@' + match['digest'] + '|' + EMBED_PROFILE


def embed(texts, purpose='document', titles=None):
    if purpose not in ('document', 'query'):
        raise ValueError('임베딩 용도가 올바르지 않습니다.')
    if titles is not None and len(titles) != len(texts):
        raise ValueError('자료 제목 수가 일치하지 않습니다.')
    identity = embedding_identity()
    result = []
    for offset in range(0, len(texts), 8):
        batch = texts[offset:offset + 8]
        if EMBED_MODEL.startswith('embeddinggemma'):
            batch = [
                f'task: search result | query: {text}'
                if purpose == 'query'
                else f'title: {titles[offset + i] if titles else "none"} | text: {text}'
                for i, text in enumerate(batch)
            ]
        values = call(
            '/api/embed',
            {'model': EMBED_MODEL, 'input': batch, 'truncate': False, 'keep_alive': 0},
        ).get('embeddings', [])
        array = np.asarray(values, dtype=np.float32)
        if array.ndim != 2 or len(array) != len(batch) or not np.isfinite(array).all():
            raise RuntimeError('임베딩 응답이 올바르지 않습니다.')
        norms = np.linalg.norm(array, axis=1, keepdims=True)
        if np.any(norms == 0):
            raise RuntimeError('빈 임베딩이 반환되었습니다.')
        result.extend((array / norms).tolist())
    return result, identity


def _complete_gemini(model, system, text, image=None, schema=None, max_tokens=4500, temperature=0.15):
    api_key = get_gemini_key()
    if not api_key:
        raise ValueError('Gemini API 키가 설정되지 않았습니다.')
    short = model.removeprefix('gemini:')
    parts = [{'text': text}]
    if image:
        parts.append({
            'inline_data': {
                'mime_type': 'image/jpeg',
                'data': base64.b64encode(image).decode('ascii'),
            }
        })
    gen_cfg = {
        'temperature': temperature,
        'maxOutputTokens': max_tokens,
    }
    if schema:
        gen_cfg['responseMimeType'] = 'application/json'
        gen_cfg['responseJsonSchema'] = schema
    body = {
        'system_instruction': {'parts': [{'text': system}]},
        'contents': [{'role': 'user', 'parts': parts}],
        'generationConfig': gen_cfg,
    }
    try:
        with httpx.Client(timeout=httpx.Timeout(180, connect=10)) as client:
            resp = client.post(
                f'{GEMINI_BASE}/models/{short}:generateContent',
                headers={'x-goog-api-key': api_key, 'Content-Type': 'application/json'},
                json=body,
            )
        resp.raise_for_status()
        data = resp.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise RuntimeError('Gemini API 요청에 실패했습니다. 키 권한과 모델 선택을 확인하세요.') from exc

    candidates = data.get('candidates') or []
    if not candidates:
        raise RuntimeError('Gemini가 응답을 반환하지 않았습니다.')
    parts_out = candidates[0].get('content', {}).get('parts') or []
    content = ''.join(p.get('text', '') for p in parts_out if not p.get('thought')).strip()
    if not content:
        raise RuntimeError('Gemini가 빈 결과를 반환했습니다.')
    return json.loads(content) if schema else content


def complete_vision_line(model, system, text, image):
    """Low-temperature bounded completion dedicated to cropped OCR line/block proofreading."""
    if is_gemini_model(model):
        return _complete_gemini(model, system, text, image=image, max_tokens=1200, temperature=0.05)
    caps = require_model(model, True)
    message = {
        'role': 'user',
        'content': text,
        'images': [base64.b64encode(image).decode('ascii')],
    }
    payload = {
        'model': model,
        'messages': [{'role': 'system', 'content': system}, message],
        'stream': False,
        'keep_alive': '2m',
        'options': {'temperature': 0.05, 'num_ctx': 4096, 'num_predict': 900},
    }
    if 'thinking' in caps:
        payload['think'] = False
    result = call('/api/chat', payload, timeout=90)
    if result.get('done_reason') == 'length':
        return ''
    return result.get('message', {}).get('content', '').strip()


def complete(model, system, text, image=None, schema=None):
    if is_gemini_model(model):
        return _complete_gemini(model, system, text, image=image, schema=schema)
    caps = require_model(model, bool(image))
    message = {'role': 'user', 'content': text}
    if image:
        message['images'] = [base64.b64encode(image).decode('ascii')]
    payload = {
        'model': model,
        'messages': [{'role': 'system', 'content': system}, message],
        'stream': False,
        'keep_alive': 0,
        'options': {'temperature': 0.15, 'num_ctx': 12288, 'num_predict': 4500},
    }
    if 'thinking' in caps:
        payload['think'] = False
    if schema:
        payload['format'] = schema
    result = call('/api/chat', payload)
    if result.get('done_reason') == 'length':
        if image:
            raise RuntimeError(
                '이미지 인식 응답이 길이 제한에 도달했습니다. 사진을 문단·문제별로 나누거나 다른 이미지 지원 모델로 다시 분석하세요.'
            )
        raise RuntimeError('모델 응답이 길이 제한에 도달했습니다. 문항 수를 줄여 다시 생성하세요.')
    content = result.get('message', {}).get('content', '').strip()
    if not content:
        raise RuntimeError('모델이 빈 결과를 반환했습니다. 다른 모델로 다시 시도하세요.')
    return json.loads(content) if schema else content
