"""Readable A4 planning documents with embedded Korean fonts and automatic pagination."""
from __future__ import annotations

from html import escape
from io import BytesIO
from pathlib import Path
import os
import re
import threading

FONT_LOCK = threading.RLock()


def blocks(markdown):
    """Parse the small Markdown subset shared by preview and PDF export."""
    lines = markdown.splitlines()
    result = []
    index = 0
    while index < len(lines):
        line = lines[index].strip()
        if not line:
            index += 1
            continue
        if line.startswith('```'):
            language = line[3:].strip()
            content = []
            index += 1
            while index < len(lines) and not lines[index].strip().startswith('```'):
                content.append(lines[index])
                index += 1
            result.append(('flow' if language == 'flow' else 'code', '\n'.join(content)))
        elif re.match(r'^#{1,6}\s', line):
            result.append(('heading', re.sub(r'^#+\s*', '', line)))
        elif line.startswith('|') and index+1 < len(lines) and re.match(r'^\s*\|?[\s:|\-]+\|\s*$', lines[index+1]):
            rows = [[cell.strip() for cell in line.strip('|').split('|')]]
            index += 2
            while index < len(lines) and lines[index].strip().startswith('|'):
                rows.append([cell.strip() for cell in lines[index].strip().strip('|').split('|')])
                index += 1
            width = max(map(len, rows))
            if width > 8:
                raise ValueError('PDF 표는 8열 이하로 나눠 주세요.')
            result.append(('table', [row + [''] * (width-len(row)) for row in rows]))
            continue
        elif re.match(r'^(?:[-*+]\s+|\d+[.)]\s+)', line):
            result.append(('list', line))
        elif re.match(r'^[-*_]{3,}$', line):
            result.append(('rule', ''))
        else:
            content = [line]
            while index+1 < len(lines):
                following = lines[index+1].strip()
                if not following or re.match(r'^(?:#|\||```|[-*+]\s|\d+[.)]\s)', following):
                    break
                content.append(following)
                index += 1
            result.append(('paragraph', ' '.join(content)))
        index += 1
    return result


def plain(text):
    text = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'\1 (\2)', text)
    return text.replace('**', '').replace('`', '').replace('\u200b', '')


def inline(text):
    text = escape(text)
    text = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', text)
    text = re.sub(r'`([^`]+)`', r'<b>\1</b>', text)
    return text


def export_pdf(document):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (BaseDocTemplate, Frame, HRFlowable, KeepTogether, LongTable,
                                   PageBreak, PageTemplate, Paragraph, Spacer, Table, TableStyle)
    from reportlab.platypus.tableofcontents import TableOfContents
    from .planning import validate_document

    validate_document(document)
    font_dir = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts'
    regular = Path(os.environ.get('LOCALSTUDY_PDF_FONT', str(font_dir / 'malgun.ttf')))
    bold = Path(os.environ.get('LOCALSTUDY_PDF_BOLD_FONT', str(font_dir / 'malgunbd.ttf')))
    if not regular.is_file() or not bold.is_file():
        raise ValueError('한글 PDF 글꼴을 찾지 못했습니다. 맑은 고딕 또는 LOCALSTUDY_PDF_FONT/BOLD_FONT를 설정하세요.')
    with FONT_LOCK:
        if 'PlanKorean' not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont('PlanKorean', str(regular)))
            pdfmetrics.registerFont(TTFont('PlanKoreanBold', str(bold)))
            pdfmetrics.registerFontFamily('PlanKorean', normal='PlanKorean', bold='PlanKoreanBold',
                                          italic='PlanKorean', boldItalic='PlanKoreanBold')
    content = ' '.join([document['title'], document['author'], document['version'],
                        document['genre'], document['platform']]
                       + [section['title']+' '+section['body'] for section in document['sections']])
    character_map = pdfmetrics.getFont('PlanKorean').face.charToGlyph
    missing = sorted({char for char in plain(content) if not char.isspace() and ord(char) not in character_map})
    if missing:
        raise ValueError('PDF 글꼴이 지원하지 않는 문자를 바꿔 주세요: ' + ' '.join(missing[:12]))

    layout = document['layout']
    size = layout['font_size']
    margin = layout['margin_mm'] * mm
    width = A4[0] - margin*2
    body = ParagraphStyle('body', fontName='PlanKorean', fontSize=size,
                          leading=size*layout['leading'], wordWrap='CJK', alignment=TA_LEFT,
                          spaceAfter=8, splitLongWords=True, allowWidows=0, allowOrphans=0)
    heading = ParagraphStyle('heading', parent=body, fontName='PlanKoreanBold',
                             fontSize=18, leading=25, spaceBefore=16, spaceAfter=12, keepWithNext=True)
    subheading = ParagraphStyle('subheading', parent=heading, fontSize=13, leading=19,
                                spaceBefore=10, spaceAfter=7)
    title_style = ParagraphStyle('title', parent=heading, fontSize=25, leading=34, spaceBefore=8)
    small = ParagraphStyle('small', parent=body, fontSize=9, leading=14)
    table_style = ParagraphStyle('cell', parent=body, fontSize=max(9, size-1),
                                 leading=max(9, size-1)*1.45, spaceAfter=0)
    blue = colors.HexColor('#234A70')
    output = BytesIO()

    class PlanningDoc(BaseDocTemplate):
        def afterFlowable(self, flowable):
            entry = getattr(flowable, 'toc_entry', None)
            if entry:
                label, anchor = entry
                self.canv.bookmarkPage(anchor)
                self.canv.addOutlineEntry(label, anchor, level=0)
                self.notify('TOCEntry', (0, escape(label), self.page, anchor))

    def furniture(canvas, doc):
        canvas.saveState()
        canvas.setFont('PlanKorean', 8)
        canvas.setFillColor(colors.HexColor('#607080'))
        canvas.drawString(margin, A4[1]-12*mm, document['title'][:48])
        canvas.drawRightString(A4[0]-margin, 11*mm, f'{document["version"]}  |  {doc.page}')
        canvas.restoreState()

    pdf = PlanningDoc(output, pagesize=A4, leftMargin=margin, rightMargin=margin,
                      topMargin=margin, bottomMargin=margin,
                      title=document['title'], author=document['author'])
    pdf.addPageTemplates(PageTemplate(id='planning', frames=[Frame(margin, margin, width, A4[1]-margin*2,
                             leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)], onPage=furniture))

    def paragraphs(markdown):
        items = []
        for kind, value in blocks(markdown):
            if kind == 'heading':
                items.append(Paragraph(inline(value), subheading))
            elif kind == 'table':
                rows = [[Paragraph(inline(cell), table_style) for cell in row] for row in value]
                table = LongTable(rows, colWidths=[width/len(rows[0])]*len(rows[0]), repeatRows=1,
                                  splitByRow=1, splitInRow=1, hAlign='LEFT', spaceAfter=12)
                table.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#E7EEF5')),
                    ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#CED7E0')),
                    ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                    ('LEFTPADDING', (0, 0), (-1, -1), 7), ('RIGHTPADDING', (0, 0), (-1, -1), 7),
                    ('TOPPADDING', (0, 0), (-1, -1), 6), ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
                ]))
                items.append(table)
            elif kind == 'flow':
                steps = [step.strip() for step in value.splitlines() if step.strip()]
                flow_items = []
                for number, step in enumerate(steps):
                    box = Table([[Paragraph(inline(step), body)]], colWidths=[width], splitInRow=1)
                    box.setStyle(TableStyle([('BOX', (0,0), (-1,-1), 0.6, blue),
                                            ('BACKGROUND', (0,0), (-1,-1), colors.HexColor('#F2F6FA')),
                                            ('TOPPADDING', (0,0), (-1,-1), 8),
                                            ('BOTTOMPADDING', (0,0), (-1,-1), 4)]))
                    flow_items.append(box)
                    if number+1 < len(steps):
                        flow_items.append(Paragraph('↓', small))
                flow_items.append(Spacer(1, 10))
                height = sum(item.wrap(width, A4[1])[1] for item in flow_items)
                if height < A4[1]-margin*2:
                    items.append(KeepTogether(flow_items))
                else:
                    items.extend(flow_items)
            elif kind == 'code':
                for line in value.splitlines():
                    items.append(Paragraph(escape(line or ' ').replace(' ', '&#160;'), small))
            elif kind == 'rule':
                items.append(HRFlowable(width='100%', color=colors.HexColor('#CED7E0'), spaceAfter=8))
            else:
                items.append(Paragraph(inline(value), body))
        return items

    story = [Paragraph(inline(document['title']), title_style),
             Paragraph(inline(f'버전 {document["version"]} · 작성자 {document["author"] or "미정"}'), small),
             Paragraph(inline(f'장르 {document["genre"] or "미정"} · 플랫폼 {document["platform"] or "미정"}'), small),
             Spacer(1, 10)]
    for number, section in enumerate(document['sections'], 1):
        label = f'{number}. {section["title"]}'
        paragraph = Paragraph(inline(label), heading)
        paragraph.toc_entry = (label, f'section-{number}')
        story.append(paragraph)
        story.extend(paragraphs(section['body'] or '[미정] 작성 전'))
        if number == 1 and len(document['sections']) > 1:
            story.extend([PageBreak(), Paragraph('목차', heading)])
            toc = TableOfContents()
            toc.levelStyles = [ParagraphStyle('toc', parent=body, leading=22, spaceAfter=7)]
            story.extend([toc, PageBreak()])
    pdf.multiBuild(story)
    return output.getvalue()
