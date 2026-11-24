"""Human corrections preserve immutable evidence snapshots."""
import json
from . import store,exams


def revise(exam_id,data):
    exam=store.read_exam(exam_id)
    index=data.get('index')
    if type(index) is not int or not 0<=index<len(exam['questions']):
        raise ValueError('수정할 문항을 선택하세요.')
    old=exam['questions'][index]
    fields=('stem','passage','statements','choices','answer','explanation')
    candidate={**old,**{key:data[key] for key in fields if key in data}}
    evidence=old['evidence']
    row={'id':evidence['segment_id'],'source_id':evidence['source_id'],'title':evidence['title'],
         'locator':evidence['locator'],'text':evidence['text'],'url':evidence['url']}
    checked=exams.validate_questions({'questions':[candidate]},[row],1,old['kind'])[0]
    checked['edited']=True
    exam['questions'][index]=checked
    exam['updated']=store.now()
    exam['review_status']='AI 초안 · 일부 문항을 수정했습니다. 최종 정답을 검토하세요.'
    with store.db() as con:
        con.execute('UPDATE exams SET payload=? WHERE id=?',(json.dumps(exam,ensure_ascii=False),exam_id))
    return exam
