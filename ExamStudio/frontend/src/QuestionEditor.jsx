import React,{useState} from 'react';
import {Button} from '@astryxdesign/core/Button';
import {send} from './api';

export default function QuestionEditor({question,index,examId,onSaved,onClose,onError}){
  const [draft,setDraft]=useState({...question}),[busy,setBusy]=useState(false);
  const change=(key,value)=>setDraft({...draft,[key]:value});
  async function save(e){e.preventDefault();setBusy(true);try{
    const result=await send('/exams/'+examId,{index,...draft,statements:draft.statements.filter(x=>x.trim())},'PATCH');onSaved(result);onClose();
  }catch(e){onError(e.message);}finally{setBusy(false);}}
  return <form className="question-editor" onSubmit={save}>
    <h3>{index+1}번 문항 수정</h3><label>문제<textarea value={draft.stem} onChange={e=>change('stem',e.target.value)} maxLength={600} required rows={2}/></label>
    <label>지문<textarea value={draft.passage} onChange={e=>change('passage',e.target.value)} maxLength={1600} rows={3}/></label>
    <label>보기 <span className="optional">한 줄에 하나씩 입력</span><textarea value={draft.statements.join('\n')} onChange={e=>change('statements',e.target.value.split('\n'))} rows={3}/></label>
    {draft.kind==='multiple_choice'&&<div className="choice-editor">{draft.choices.map((x,i)=><label key={i}>선택지 {'①②③④⑤'[i]}<input value={x} onChange={e=>change('choices',draft.choices.map((c,j)=>i===j?e.target.value:c))} maxLength={350} required/></label>)}</div>}
    <label>{draft.kind==='multiple_choice'?'정답 번호 (1~5)':'정답'}<input value={draft.answer} onChange={e=>change('answer',e.target.value)} maxLength={400} required/></label>
    <label>해설<textarea value={draft.explanation} onChange={e=>change('explanation',e.target.value)} maxLength={1400} required rows={4}/></label>
    <p className="help">원본 근거는 유지됩니다. 저장하면 시험지와 정답·해설 PDF에도 수정한 내용이 반영됩니다.</p>
    <div className="source-actions"><Button type="submit" label={busy?'저장 중…':'문항 저장'} isDisabled={busy}/><Button variant="secondary" label="취소" onClick={onClose} isDisabled={busy}/></div>
  </form>;
}
