export const STORAGE_KEY = 'localstudyai.appearance.v1';
export function browserStorage() { try { return window.localStorage; } catch { return undefined; } }
const THEMES = ['neutral','stone','gothic','matcha','chocolate','butter','y2k'];
export function normalize(value) {
  return {theme: THEMES.includes(value?.theme) ? value.theme : 'y2k', mode: value?.mode === 'dark' ? 'dark' : 'light'};
}
export function readPreferences(storage) {
  try { return normalize(JSON.parse(storage.getItem(STORAGE_KEY))); }
  catch { return normalize(null); }
}
export function savePreferences(storage, value) {
  try { storage.setItem(STORAGE_KEY, JSON.stringify(normalize(value))); return true; }
  catch { return false; }
}
export function initialPreferences(storage, url) {
  const saved = readPreferences(storage);
  const explicit = url.searchParams.get('theme') || (/^\/themes\/([^/]+)\/?$/.exec(url.pathname)?.[1]);
  return explicit && THEMES.includes(explicit) ? {...saved, theme:explicit} : saved;
}
