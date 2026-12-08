export const STORAGE_KEY = 'localstudyai.appearance.v1';
export const WORKBENCH_KEY = 'localstudyai.workbench.v1';
export const CHATS_KEY = 'localstudyai.conversations.v1';

const SEARCH_MODES = ['hybrid', 'semantic', 'keyword'];
const PROVIDERS = ['ollama', 'gemini'];

export function browserStorage() {
  try {
    return window.localStorage;
  } catch {
    return undefined;
  }
}

export function normalize(value) {
  return {
    theme: 'studio',
    mode: value?.mode === 'dark' ? 'dark' : 'light',
  };
}

export function readPreferences(storage) {
  try {
    return normalize(JSON.parse(storage.getItem(STORAGE_KEY)));
  } catch {
    return normalize(null);
  }
}

export function savePreferences(storage, value) {
  try {
    storage.setItem(STORAGE_KEY, JSON.stringify(normalize(value)));
    return true;
  } catch {
    return false;
  }
}

export function initialPreferences(storage, url) {
  const saved = readPreferences(storage);
  const explicitMode = url.searchParams.get('mode');
  if (explicitMode === 'dark' || explicitMode === 'light') {
    return {...saved, mode: explicitMode};
  }
  return saved;
}

export function normalizeWorkbench(value) {
  const count = Number(value?.count);
  return {
    provider: PROVIDERS.includes(value?.provider) ? value.provider : 'ollama',
    model: typeof value?.model === 'string' ? value.model : '',
    searchMode: SEARCH_MODES.includes(value?.searchMode)
      ? value.searchMode
      : 'hybrid',
    generate: Boolean(value?.generate),
    count: Number.isFinite(count) && count >= 3 && count <= 15 ? count : 6,
  };
}

export function readWorkbench(storage) {
  try {
    return normalizeWorkbench(JSON.parse(storage.getItem(WORKBENCH_KEY)));
  } catch {
    return normalizeWorkbench(null);
  }
}

export function saveWorkbench(storage, value) {
  try {
    storage.setItem(WORKBENCH_KEY, JSON.stringify(normalizeWorkbench(value)));
    return true;
  } catch {
    return false;
  }
}

function compactSource(src) {
  if (!src || typeof src !== 'object') return null;
  const text = typeof src.text === 'string' ? src.text.slice(0, 2500) : '';
  const code = typeof src.code === 'string' ? src.code.slice(0, 2500) : text;
  return {
    source_id: src.source_id || '',
    filename: src.filename || '',
    title: src.title || '',
    file: src.file || '',
    project: src.project || '',
    kind: src.kind || '',
    kind_group: src.kind_group || 'document',
    page: src.page,
    start: src.start,
    end: src.end,
    line_start: src.line_start,
    line_end: src.line_end,
    language: src.language || '',
    function: src.function || '',
    text,
    code,
  };
}

export function loadConversations(storage) {
  try {
    const raw = JSON.parse(storage.getItem(CHATS_KEY));
    if (!Array.isArray(raw)) return [];
    return raw
      .filter((c) => c && typeof c === 'object' && !c.example && c.id)
      .slice(0, 30)
      .map((c) => {
        const turns = Array.isArray(c.turns)
          ? c.turns
          : c.question
            ? [
                {
                  id: `${c.id}-1`,
                  question: String(c.question),
                  answer: String(c.answer || ''),
                  sources: Array.isArray(c.sources) ? c.sources : [],
                  error: String(c.error || ''),
                },
              ]
            : [];
        return {
          id: String(c.id),
          title: String(c.title || turns[0]?.question || '저장된 대화'),
          example: false,
          updatedAt: Number(c.updatedAt) || Date.now(),
          turns: turns
            .filter((t) => t && t.question)
            .slice(-20)
            .map((t) => ({
              id: String(t.id || Math.random()),
              question: String(t.question),
              answer: String(t.answer || ''),
              error: String(t.error || ''),
              modelLabel: typeof t.modelLabel === 'string' ? t.modelLabel : '',
              sources: Array.isArray(t.sources)
                ? t.sources.map(compactSource).filter(Boolean)
                : [],
            })),
        };
      })
      .filter((c) => c.turns.length > 0);
  } catch {
    return [];
  }
}

export function saveConversations(storage, list) {
  try {
    const serializable = (list || [])
      .filter((c) => c && !c.example && Array.isArray(c.turns) && c.turns.length > 0)
      .slice(-30)
      .map((c) => ({
        id: c.id,
        title: c.title || c.turns[0]?.question || '저장된 대화',
        updatedAt: c.updatedAt || Date.now(),
        turns: c.turns.slice(-20).map((t) => ({
          id: t.id,
          question: t.question,
          answer: (t.answer || '').slice(0, 24000),
          error: t.error || '',
          modelLabel: t.modelLabel || '',
          sources: (t.sources || []).map(compactSource).filter(Boolean),
        })),
      }));
    storage.setItem(CHATS_KEY, JSON.stringify(serializable));
    return true;
  } catch {
    return false;
  }
}
