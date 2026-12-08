async function request(path, options, fallback) {
  const response = await fetch(path, options);
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    throw Error(data?.error || fallback);
  }
  return data;
}

export function get(path, signal, fallback = '서버에 연결할 수 없습니다.') {
  return request(path, {signal}, fallback);
}

export function post(
  path,
  body,
  {signal, fallback = '요청을 처리하지 못했습니다.'} = {},
) {
  const isForm = typeof FormData !== 'undefined' && body instanceof FormData;
  const options = isForm
    ? {method: 'POST', body, signal}
    : {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(body === undefined ? {} : body),
        signal,
      };
  return request(path, options, fallback);
}

export async function chat(payload, onEvent, signal) {
  const response = await fetch('/api/chat', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(payload),
    signal,
  });
  if (!response.ok) {
    const error = await response.json().catch(() => null);
    throw Error(error?.error || '요청을 처리하지 못했습니다.');
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let pending = '';
  while (true) {
    const {done, value} = await reader.read();
    pending += decoder.decode(value, {stream: !done});
    const lines = pending.split('\n');
    pending = lines.pop();
    for (const line of lines) {
      if (line.trim()) onEvent(JSON.parse(line));
    }
    if (done) break;
  }
  if (pending.trim()) onEvent(JSON.parse(pending));
}
