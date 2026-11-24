"""Keep sentences and question boundaries intact instead of slicing every N characters."""
import re


def split_text(text,limit=1100):
    text=text.replace('\r\n','\n').strip()
    if not text:return []
    pieces=[]
    for paragraph in re.split(r'\n\s*\n',text):
        if len(paragraph)<=limit:
            pieces.append(paragraph)
            continue
        sentences=re.split(r'(?<=[.!?。])\s+|\n',paragraph)
        for sentence in sentences:
            while len(sentence)>limit:
                cut=sentence.rfind(' ',0,limit)
                if cut<limit//2:cut=limit
                pieces.append(sentence[:cut]);sentence=sentence[cut:].lstrip()
            if sentence:pieces.append(sentence)
    result=[];current=''
    for piece in pieces:
        boundary=bool(re.match(r'^\s*(?:\[\d{1,3}(?:\s*[-~–]\s*\d{1,3})?\]|\d{1,3}[.)])',piece))
        if current and (len(current)+len(piece)+2>limit or boundary):
            result.append(current);current=''
        current=(current+'\n\n'+piece).strip()
    if current:result.append(current)
    return result
