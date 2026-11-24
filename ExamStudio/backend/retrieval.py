"""Blend semantic ranking with exact terms, useful for names, symbols and Korean text."""
import math
import re
from collections import Counter


def terms(text):
    words=re.findall(r'[\w가-힣]+',text.lower())
    # Character bigrams keep Korean particles from hiding the important root.
    return words+[word[i:i+2] for word in words if re.search('[가-힣]',word) for i in range(len(word)-1)]


def rank(rows,query):
    if not rows:return []
    tokens=[Counter(terms(r['text'])) for r in rows]
    wanted=set(terms(query));average=sum(sum(x.values()) for x in tokens)/len(tokens) or 1
    frequencies={term:sum(term in x for x in tokens) for term in wanted}
    lexical=[]
    for i,bag in enumerate(tokens):
        score=0
        length=sum(bag.values())
        for term in wanted:
            tf=bag[term]
            if tf:
                idf=math.log(1+(len(tokens)-frequencies[term]+.5)/(frequencies[term]+.5))
                score+=idf*tf*2.2/(tf+1.2*(.25+.75*length/average))
        lexical.append((score,i))
    semantic=sorted(range(len(rows)),key=lambda i:rows[i]['score'],reverse=True)
    fused={i:1/(60+n) for n,i in enumerate(semantic,1)}
    for n,(score,i) in enumerate(sorted(lexical,reverse=True),1):
        if score>0:fused[i]+=1/(60+n)
    return [rows[i] for i in sorted(fused,key=fused.get,reverse=True)]
