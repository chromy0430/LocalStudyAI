"""Printable Korean exam: black ink, two columns, ruled passages and answer booklet."""
from html import escape
from io import BytesIO
from pathlib import Path
from threading import RLock
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import BaseDocTemplate, PageTemplate, Frame, Paragraph, Spacer, KeepInFrame, Table, TableStyle, BalancedColumns
from reportlab.pdfgen.canvas import Canvas
from .store import APP

LOCK = RLock()


def fonts():
    if 'ExamBody' in pdfmetrics.getRegisteredFontNames():
        return
    local = APP / 'frontend/public/fonts'
    serif = Path('C:/Windows/Fonts/batang.ttc')
    try:
        pdfmetrics.registerFont(TTFont('ExamBody', str(serif if serif.exists() else local / 'Pretendard-Regular.ttf')))
    except Exception:
        pdfmetrics.registerFont(TTFont('ExamBody', str(local / 'Pretendard-Regular.ttf')))
    pdfmetrics.registerFont(TTFont('ExamBold', str(local / 'Pretendard-Bold.ttf')))
    pdfmetrics.registerFontFamily('ExamBody', normal='ExamBody', bold='ExamBold', italic='ExamBody', boldItalic='ExamBold')


def safe(text):
    return escape(str(text)).replace('\n', '<br/>')


def location(evidence):
    loc = evidence['locator']
    if 'page' in loc:
        return f"{evidence['title']} · {loc['page']}쪽"
    if 'start' in loc:
        seconds = int(loc['start'])
        return f"{evidence['title']} · {seconds//60:02}:{seconds%60:02}"
    return evidence['title']


def render(exam, answers=False):
    with LOCK:
        return _render(exam, answers)


def _render(exam, answers):
    fonts()
    width, height = (257*mm, 364*mm) if exam.get('paper') == 'B4' else (210*mm, 297*mm)
    margin, gap = 12*mm, 9*mm
    column = (width - 2*margin-gap)/2
    body = ParagraphStyle('body', fontName='ExamBody', fontSize=9.5, leading=15,
                          wordWrap='CJK', spaceAfter=5, allowWidows=0, allowOrphans=0)
    small = ParagraphStyle('small', parent=body, fontSize=8, leading=12)
    heading = ParagraphStyle('heading', parent=body, fontName='ExamBold', fontSize=10, leading=15)
    out = BytesIO()
    doc = BaseDocTemplate(out, pagesize=(width,height), leftMargin=margin, rightMargin=margin,
                          topMargin=32*mm, bottomMargin=16*mm, title=exam['title'], author='Exam Studio')
    frames = [Frame(margin,16*mm,width-2*margin,height-48*mm,
                    leftPadding=0,rightPadding=0,topPadding=0,bottomPadding=0,id='page')]

    def page(canvas, document):
        canvas.saveState()
        canvas.setFillColor(colors.black)
        canvas.setStrokeColor(colors.black)
        canvas.setFont('ExamBold', 19)
        title = '정답 및 해설' if answers else exam['title']
        while pdfmetrics.stringWidth(title, 'ExamBold', canvas._fontsize) > width-2*margin:
            canvas.setFont('ExamBold', canvas._fontsize-1)
        canvas.drawCentredString(width/2, height-14*mm, title)
        canvas.setFont('ExamBody', 9)
        canvas.drawString(margin, height-23*mm, '과목: '+exam['subject'])
        canvas.drawRightString(width-margin, height-23*mm,
                               '이름: __________________' if not answers else 'AI 초안 · 원본 근거와 정답을 확인하세요.')
        canvas.setLineWidth(.8)
        canvas.line(margin,height-27*mm,width-margin,height-27*mm)
        canvas.setLineWidth(.5)
        canvas.line(width/2,height-27*mm,width/2,15*mm)
        canvas.setFont('ExamBody', 9)
        canvas.drawCentredString(width/2,8*mm,str(document.page))
        canvas.restoreState()
    doc.addPageTemplates(PageTemplate(id='exam',frames=frames,onPage=page))

    def box(text, label=''):
        content = ([Paragraph(safe(label), heading)] if label else []) + [Paragraph(safe(text), body)]
        table = Table([[content]], colWidths=[column-2], hAlign='CENTER', splitInRow=1)
        table.setStyle(TableStyle([('BOX',(0,0),(-1,-1),.5,colors.black),
                                 ('LEFTPADDING',(0,0),(-1,-1),7),('RIGHTPADDING',(0,0),(-1,-1),7),
                                 ('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),4)]))
        return table
    story = []
    measurement=Canvas(BytesIO())
    for i, question in enumerate(exam['questions'],1):
        group = []
        if answers:
            answer = question['answer']
            if question['kind'] == 'multiple_choice':
                answer = '①②③④⑤'[int(answer)-1] + ' ' + question['choices'][int(answer)-1]
            group.append(Paragraph(f'<b>{i}. 정답</b> {safe(answer)}',body))
            group.append(Paragraph(safe(question['explanation']),body))
            group.append(box(question['evidence']['quote'],'근거'))
            group.append(Spacer(1,3*mm))
            group.append(Paragraph(safe(location(question['evidence'])),small))
        else:
            group.append(Paragraph(f'<b>{i}.</b> {safe(question["stem"])} <nobr>[{question.get("points",2)}점]</nobr>',body))
            if question.get('passage'):
                group += [box(question['passage']),Spacer(1,3*mm)]
            if question.get('statements'):
                group += [box('\n'.join(f'{"ㄱㄴㄷㄹㅁ"[j]}. {text}' for j,text in enumerate(question['statements'])),'〈 보 기 〉'),Spacer(1,3*mm)]
            if question['kind'] == 'multiple_choice':
                group.extend(Paragraph(f'{"①②③④⑤"[j]} {safe(choice)}',body) for j,choice in enumerate(question['choices']))
            else:
                group += [Spacer(1,10*mm),Paragraph('답: __________________________________',body)]
        group.append(Spacer(1,8*mm))
        # Atomic normal questions balance across columns. Oversized questions may flow.
        measured=sum(item.wrapOn(measurement,column,height)[1]+item.getSpaceAfter()+item.getSpaceBefore() for item in group)
        if measured<height-48*mm:
            story.append(KeepInFrame(column,height-48*mm,group,mode='error'))
        else:
            story.extend(group)
    doc.build([BalancedColumns(story,nCols=2,innerPadding=gap,leftPadding=0,rightPadding=0,
                               topPadding=0,bottomPadding=0)])
    return out.getvalue()
