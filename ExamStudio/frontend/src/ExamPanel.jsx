import React,{useState} from 'react';
import {Button} from '@astryxdesign/core/Button';
import {ArrowRight,Download,ExternalLink,FileCheck2} from 'lucide-react';
import {send,position} from './api';
import QuestionEditor from './QuestionEditor';
import PdfPreview from './PdfPreview';

export function ExamForm({selected,model,onStarted,onError,busy}){
  const [form,setForm]=useState({title:'나의 모의고사',subject:'통합과학',count:5,kind:'multiple_choice',difficulty:'보통',topic:'',paper:'A4'}),[sending,setSending]=useState(false);
  const change=(key,value)=>setForm({...form,[key]:value});
  async function submit(e){e.preventDefault();setSending(true);try{const job=await send('/exams',{...form,model,source_ids:selected});onStarted(job);}catch(e){onError(e.message);}finally{setSending(false);}}
  return <section className="exam-form"><div className="section-heading"><h2>어떤 시험지를 만들까요?</h2><p>자료실에서 선택한 자료 {selected.length}개를 출제 범위로 사용합니다.</p></div>
    <form onSubmit={submit}><div className="form-grid"><label>시험지 제목<input value={form.title} maxLength={70} required onChange={e=>change('title',e.target.value)}/></label><label>과목<input value={form.subject} maxLength={35} required onChange={e=>change('subject',e.target.value)}/></label>
    <label>문항 수<input type="number" min={1} max={20} value={form.count} onChange={e=>change('count',Number(e.target.value))}/></label><label>문항 유형<select value={form.kind} onChange={e=>change('kind',e.target.value)}><option value="multiple_choice">5지선다형</option><option value="short_answer">단답형</option><option value="mixed">객관식 + 단답형</option></select></label>
    <label>요청 난이도<select value={form.difficulty} onChange={e=>change('difficulty',e.target.value)}>{['쉬움','보통','어려움'].map(x=><option key={x}>{x}</option>)}</select></label><label>용지<select value={form.paper} onChange={e=>change('paper',e.target.value)}><option>A4</option><option>B4</option></select></label></div>
    <label>집중해서 출제할 내용 <span className="optional">선택</span><textarea rows={3} maxLength={300} value={form.topic} onChange={e=>change('topic',e.target.value)} placeholder="예: 전자 배치 규칙, 전자기 유도와 에너지 전환"/></label>
    <div className="print-spec"><FileCheck2 size={25} strokeWidth={1.5}/><div><strong>흑백 2단 시험지</strong><p>과목명 · 문항 번호 · 지문과 보기 상자 · 별도 정답·해설지</p></div></div>
    <p className="help">문항마다 원본 근거를 함께 저장합니다. 생성된 정답과 해설은 검토가 필요한 AI 초안입니다. 난이도는 출제 요청 조건이며 실제 측정값이 아닙니다.</p>
    <Button type="submit" label={busy||sending?'시험지를 만드는 중…':'시험지 만들기'} icon={<ArrowRight size={17}/>} isDisabled={busy||sending||!selected.length||!model}/>
    {!selected.length&&<p className="help">왼쪽 자료실에서 ‘출제 가능’ 자료를 선택하세요.</p>}</form></section>;
}

export function ExamResult({exam,sources,onSaved,onError}){
  const [answers,setAnswers]=useState(false),[preview,setPreview]=useState(false),[editing,setEditing]=useState(null);
  const base=`/api/exams/${exam.id}/pdf?rev=${encodeURIComponent(exam.updated||exam.created)}`;
  return <section className="exam-result"><div className="detail-title"><div><span className="meta">{exam.subject} · {exam.questions.length}문항 · {exam.paper}</span><h2>{exam.title}</h2></div></div>
    <div className="export-actions"><a className="download-button" href={base} target="_blank" rel="noreferrer"><Download size={16}/>시험지 PDF</a><a className="download-button secondary" href={base+'&answers=1'} target="_blank" rel="noreferrer"><Download size={16}/>정답·해설 PDF</a><button className="text-link" onClick={()=>setPreview(!preview)}>{preview?'문항 목록 보기':'인쇄 미리보기'}</button></div>
    <p className="help">{exam.review_status} · 각 문항의 근거를 펼쳐 원본 위치를 확인하세요.</p>
    {preview?<PdfPreview base={base}/>:<><label className="checkbox-label answer-toggle"><input type="checkbox" checked={answers} onChange={e=>setAnswers(e.target.checked)}/>정답과 해설 표시</label><div className="questions">{exam.questions.map((q,i)=><article className="question" key={i}><h3><span>{i+1}.</span>{q.stem}<small>[{q.points}점]</small></h3>{q.passage&&<div className="question-box">{q.passage}</div>}{q.statements.length>0&&<fieldset className="question-box"><legend>〈 보 기 〉</legend>{q.statements.map((x,j)=><p key={j}>{'ㄱㄴㄷㄹㅁ'[j]}. {x}</p>)}</fieldset>}{q.kind==='multiple_choice'?<ol className="choices">{q.choices.map((x,j)=><li key={j}><span>{'①②③④⑤'[j]}</span>{x}</li>)}</ol>:<div className="answer-line">답: __________________________________</div>}
    {answers&&<div className="answer-explanation"><strong>정답 {q.kind==='multiple_choice'?'①②③④⑤'[Number(q.answer)-1]:q.answer}</strong><p>{q.explanation}</p></div>}
    <details className="evidence"><summary>출제 근거 · {q.evidence.title} · {position(q.evidence.locator)}</summary><blockquote>{q.evidence.quote}</blockquote>{(q.evidence.url||sources.some(s=>s.id===q.evidence.source_id))?<a className="text-link" target="_blank" rel="noreferrer" href={q.evidence.url?`${q.evidence.url}&t=${Math.floor(q.evidence.locator.start||0)}`:`/api/sources/${q.evidence.source_id}/original#page=${q.evidence.locator.page||1}`}>원본 확인<ExternalLink size={14}/></a>:<span className="help">원본 자료가 삭제되었습니다.</span>}</details>
    {editing===i?<QuestionEditor question={q} index={i} examId={exam.id} onSaved={onSaved} onClose={()=>setEditing(null)} onError={onError}/>:<button className="text-link edit-question" onClick={()=>setEditing(i)}>문항 · 정답 수정{q.edited?' (수정됨)':''}</button>}</article>)}</div></>}
  </section>;
}
