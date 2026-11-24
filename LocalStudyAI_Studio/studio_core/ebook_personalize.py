"""Personalize project-local generated styles; never modify the pinned BookForge vendor."""
import json
from pathlib import Path

AUTHOR='''#let cover-author(meta, fg, size: 10pt) = {
  let author = meta.at("author", default: "")
  let editor = meta.at("editor", default: "")
  if author != "" or editor != "" {
    block(width: 121mm, text(size: size, fill: fg, {
      if author != "" { text(weight: "bold", author) }
      if author != "" and editor != "" { linebreak() }
      if editor != "" { text(weight: "regular", editor) }
    }))
  }
}

'''
PUBLISHER='''#let cover-pub-lockup(meta, fg) = {
  let publisher = meta.at("publisher", default: "")
  if publisher != "" {
    box(baseline: 0.12em, rect(width: 2.6mm, height: 2.6mm, fill: fg))
    h(2.2mm)
    text(size: 8.5pt, weight: "semibold", tracking: 0.18em, fill: fg, publisher)
  }
}

'''
COLOPHON='''#let colophon(meta, t) = {
  pagebreak(weak: true)
  page(header: none, footer: none, {
    set text(size: 8pt, fill: t.muted)
    set par(first-line-indent: 0em)
    v(1fr)
    line(length: 30%, stroke: 0.5pt + t.muted)
    v(6pt)
    text(size: 9.5pt, fill: t.ink, weight: "semibold", meta.title)
    if meta.at("subtitle", default: "") != "" { linebreak(); text(meta.subtitle) }
    for key in ("author", "editor", "publisher") {
      let value = meta.at(key, default: "")
      if value != "" { linebreak(); text(value) }
    }
    if meta.at("date", default: "") != "" { linebreak(); text(meta.date) }
    linebreak()
    [자료 출처는 본문의 인용과 출처 목록을 따릅니다.]
  })
}
'''


def replace_section(text,start,end,value):
    begin=text.index(start);finish=text.index(end,begin)
    return text[:begin]+value+text[finish:]


def personalize(directory):
    directory=Path(directory)
    style=directory/'typeset/_style'
    theme=(style/'theme.typ').read_text(encoding='utf-8')
    theme=replace_section(theme,'#let cover-pub-lockup(', '#let cover-author(',PUBLISHER)
    theme=replace_section(theme,'#let cover-author(', '// variant "block"',AUTHOR)
    theme=theme.replace('upper(meta.at("publisher", default: "bookforge")) + " PRACTICAL"','meta.at("publisher", default: "")')
    theme=theme.replace('upper(meta.at("publisher", default: meta.at("author", default: "bookforge")))','meta.at("publisher", default: "")')
    theme=theme.replace('if "author" in meta {','if meta.at("author", default: "") != "" {')
    theme=theme.replace('text(weight: "regular", " 지음")','')
    theme=theme.replace('author: meta.at("author", default: "bookforge")','author: meta.at("author", default: "")')
    # Keep publication credits in front matter. Upstream QC identifies a rear
    # colophon by its hardcoded vendor credit, which optional credits must not require.
    # Front matter already has its own structural classification in the unchanged gate.
    anchor='  title-page(meta, t)\n  if toc'
    if anchor not in theme:raise ValueError('BookForge 앞부속 구조가 변경되어 표기 적용을 중단합니다.')
    theme=theme.replace(anchor,'  title-page(meta, t)\n  colophon(meta, t)\n  if toc',1)
    (style/'theme.typ').write_text(theme,encoding='utf-8')
    base=(style/'base.typ').read_text(encoding='utf-8')
    base=replace_section(base,'#let colophon(', '// ---- table of contents',COLOPHON+'\n')
    base=base.replace('author: meta.at("author", default: "bookforge")','author: meta.at("author", default: "")')
    (style/'base.typ').write_text(base,encoding='utf-8')
    main=directory/'typeset/main.typ'
    main.write_text(main.read_text(encoding='utf-8').replace('#colophon(meta, TT)',''),encoding='utf-8')
    meta=json.loads((style/'meta.json').read_text(encoding='utf-8'))
    for field in ('author','editor','publisher'):meta[field]=str(meta.get(field) or '').strip()
    (style/'meta.json').write_text(json.dumps(meta,ensure_ascii=False),encoding='utf-8')
