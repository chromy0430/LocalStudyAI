"""Client-only Astryx appearance selector. Does not rerun Python or touch indexes."""
from functools import lru_cache
import json
from pathlib import Path
import streamlit as st

ASSETS = Path(__file__).with_name('theme_assets')
FONTS = {
    'studio': 'Pretendard',
    'neutral': 'Figtree', 'stone': 'Figtree', 'gothic': 'Fustat',
    'matcha': '"DM Sans"', 'chocolate': '"Albert Sans"',
    'butter': 'Outfit', 'y2k': 'Poppins',
}
STUDIO_THEME = {
    'name': 'Studio Cobalt',
    'darkOnly': False,
    'tokens': {
        '--color-background-body': 'light-dark(#f3f5f9, #090e1a)',
        '--color-background-surface': 'light-dark(#ffffff, #0f172a)',
        '--color-background-muted': 'light-dark(#edf1f7, #162136)',
        '--color-text-primary': 'light-dark(#0f172a, #f1f5f9)',
        '--color-text-secondary': 'light-dark(#475569, #94a3b8)',
        '--color-accent': 'light-dark(#1d4ed8, #60a5fa)',
        '--color-text-accent': 'light-dark(#1d4ed8, #60a5fa)',
        '--color-on-accent': 'light-dark(#ffffff, #07101f)',
        '--color-border': 'light-dark(#dce3ec, #23314b)',
        '--color-syntax-background': 'light-dark(#edf1f7, #162136)',
        '--color-syntax-keyword': 'light-dark(#1d4ed8, #93c5fd)',
        '--color-syntax-string': 'light-dark(#0f766e, #5eead4)',
        '--color-syntax-comment': 'light-dark(#475569, #94a3b8)',
        '--radius-element': '8px',
        '--radius-container': '10px',
    },
}
_HTML = '''
<section class="lsa-appearance" aria-label="화면 모양">
  <label for="lsa-theme">테마</label><select id="lsa-theme" aria-label="테마"></select>
  <label for="lsa-mode">화면 밝기</label><select id="lsa-mode" aria-label="화면 밝기">
    <option value="light">밝게</option><option value="dark">어둡게</option>
  </select><p id="lsa-status" role="status" aria-live="polite"></p>
</section>
'''
_CONTROL_CSS = '''
.lsa-appearance{font-family:var(--lsa-font),"Malgun Gothic",sans-serif;color:var(--color-text-primary);display:grid;gap:7px;padding:14px 0}
label{font-size:13px;font-weight:600}select{width:100%;min-height:40px;padding:8px 10px;border:1px solid var(--color-border);border-radius:var(--radius-element);background:var(--color-background-surface);color:var(--color-text-primary);font:inherit}
select:focus-visible{outline:2px solid var(--color-accent);outline-offset:2px}select:disabled{opacity:.6}p{font-size:12px;line-height:1.6;color:var(--color-text-secondary);margin:3px 0 0}
'''
_SWITCHER = st.components.v2.component(
    'localstudyai_appearance', html=_HTML, css=_CONTROL_CSS,
    js=(ASSETS / 'switcher.js').read_text(encoding='utf-8'),
)


@lru_cache(maxsize=1)
def appearance_data():
    catalog = json.loads((ASSETS / 'tokens.json').read_text(encoding='utf-8'))
    themes = {'studio': STUDIO_THEME, **catalog['themes']}
    return {'themes': themes, 'fonts': {k: v+',Pretendard' for k,v in FONTS.items()},
            'css': (ASSETS / 'fonts.css').read_text(encoding='utf-8') + '\n' +
                   (ASSETS / 'app.css').read_text(encoding='utf-8')}


def render_appearance():
    """Cosmetic preferences live in this browser, never in a shared server file."""
    _SWITCHER(data=appearance_data(), key='studio_appearance', width='stretch', height='content')
