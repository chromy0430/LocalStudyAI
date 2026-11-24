"""Local model adapter. Never substitutes fake vectors or invented model results."""
import base64
import json
import os
import httpx
import numpy as np

BASE = 'http://127.0.0.1:11434'
EMBED_MODEL = os.environ.get('EXAM_EMBED_MODEL', 'embeddinggemma:latest')
EMBED_PROFILE = 'retrieval-v2'


def call(path, payload=None, timeout=300):
    try:
        with httpx.Client(timeout=httpx.Timeout(timeout, connect=8), trust_env=False) as client:
            response = client.get(BASE + path) if payload is None else client.post(BASE + path, json=payload)
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise RuntimeError('로컬 모델 요청에 실패했습니다. Ollama 실행 상태와 선택한 모델을 확인하세요.') from exc


def catalog():
    names = call('/api/tags', timeout=10).get('models', [])
    result = []
    for item in names:
        caps = call('/api/show', {'model': item['name']}, timeout=10).get('capabilities', [])
        result.append({'name': item['name'], 'capabilities': caps, 'digest': item.get('digest', '')})
    return result


def require_model(model, vision=False):
    if not isinstance(model, str) or not model or len(model) > 150:
        raise ValueError('출제·인식 모델을 선택하세요.')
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


def embed(texts,purpose='document',titles=None):
    if purpose not in ('document','query'):raise ValueError('임베딩 용도가 올바르지 않습니다.')
    if titles is not None and len(titles)!=len(texts):raise ValueError('자료 제목 수가 일치하지 않습니다.')
    identity = embedding_identity()
    result = []
    for offset in range(0, len(texts), 8):
        batch = texts[offset:offset + 8]
        if EMBED_MODEL.startswith('embeddinggemma'):
            batch=[f'task: search result | query: {text}' if purpose=='query' else
                   f'title: {titles[offset+i] if titles else "none"} | text: {text}' for i,text in enumerate(batch)]
        values = call('/api/embed', {'model': EMBED_MODEL, 'input': batch, 'truncate': False,
                                     'keep_alive': 0}).get('embeddings', [])
        array = np.asarray(values, dtype=np.float32)
        if array.ndim != 2 or len(array) != len(batch) or not np.isfinite(array).all():
            raise RuntimeError('임베딩 응답이 올바르지 않습니다.')
        norms = np.linalg.norm(array, axis=1, keepdims=True)
        if np.any(norms == 0):
            raise RuntimeError('빈 임베딩이 반환되었습니다.')
        result.extend((array / norms).tolist())
    return result, identity


def complete(model, system, text, image=None, schema=None):
    caps = require_model(model, bool(image))
    message = {'role': 'user', 'content': text}
    if image:
        message['images'] = [base64.b64encode(image).decode('ascii')]
    payload = {'model': model, 'messages': [{'role': 'system', 'content': system}, message],
               'stream': False, 'keep_alive': 0,
               'options': {'temperature': 0.15, 'num_ctx': 12288, 'num_predict': 4500}}
    if 'thinking' in caps:
        payload['think'] = False
    if schema:
        payload['format'] = schema
    result = call('/api/chat', payload)
    if result.get('done_reason') == 'length':
        if image:
            raise RuntimeError('이미지 인식 응답이 길이 제한에 도달했습니다. 사진을 문단·문제별로 나누거나 다른 이미지 지원 모델로 다시 분석하세요.')
        raise RuntimeError('모델 응답이 길이 제한에 도달했습니다. 문항 수를 줄여 다시 생성하세요.')
    content = result.get('message', {}).get('content', '').strip()
    if not content:
        raise RuntimeError('모델이 빈 결과를 반환했습니다. 다른 모델로 다시 시도하세요.')
    return json.loads(content) if schema else content
