import React,{useEffect,useState} from 'react';
import {Button} from '@astryxdesign/core/Button';
import {ExternalLink,RefreshCw,Check,Save} from 'lucide-react';
import {api,send,position,kinds,states} from './api';

function Segment({row,onError,onSaved}){
  const [text,setText]=useState(row.text),[busy,setBusy]=useState(false);
  useEffect(()=>setText(row.text),[row.id,row.text]);
  async function save(){setBusy(true);try{await send('/segments/'+row.id,{text},'PATCH');await onSaved();}catch(e){onError(e.message);}finally{setBusy(false);}}
  return <article className="segment"><div className="segment-heading"><strong>{position(row.locator)}{row.locator.region&&` · ${row.locator.region}`}</strong><span>{row.locator.vlm_refined?'한국어 정밀 OCR (AI 글자 교정)':row.locator.mode==='korean_ocr'?'한국어 고해상도 OCR':row.locator.mode==='sampled_frame'?'대표 화면':row.locator.mode==='speech'?'음성 인식':'학습 문단'}</span></div>
    {!!row.locator.uncertain_lines?.length&&<p className="ocr-warning">인식이 불확실한 부분이 있습니다. 원본과 비교해 수정하세요: {row.locator.uncertain_lines.join(' / ')}</p>}
    {row.image_url&&<a href={row.image_url} target="_blank" rel="noreferrer"><img className="source-image" src={row.image_url} alt={`${position(row.locator)} 원본 자료`}/></a>}
    <label className="sr-only" htmlFor={'segment-'+row.id}>인식한 내용 수정</label><textarea id={'segment-'+row.id} value={text} onChange={e=>setText(e.target.value)} maxLength={2000} rows={7}/>
    <div className="segment-actions"><span>{text.length.toLocaleString()}자</span><Button size="sm" variant="secondary" label={busy?'저장 중…':'수정 저장'} icon={<Save size={15}/>} onClick={save} isDisabled={busy||text===row.text}/></div></article>;
}
export default function SourceDetail({source,queued,model,onError,onRefresh}){
  const [detail,setDetail]=useState(null),[busy,setBusy]=useState(false),[visual,setVisual]=useState(true),[method,setMethod]=useState('ocr'),[rotation,setRotation]=useState('auto');
  async function load(){const data=await api('/sources/'+source.id);setDetail(data);}
  useEffect(()=>{let alive=true;setDetail(null);api('/sources/'+source.id).then(x=>{if(alive)setDetail(x);}).catch(e=>onError(e.message));return()=>{alive=false;};},[source.id,source.status]);
  async function process(embedOnly=false){setBusy(true);try{await send(`/sources/${source.id}/process`,{model,visual,method,rotation,embed_only:embedOnly});await onRefresh();}catch(e){onError(e.message);}finally{setBusy(false);}}
  const processing=source.status==='processing'||busy||queued;
  return <section className="source-detail"><div className="detail-title"><div><span className="meta">{kinds[source.kind]} · {states[source.status]}</span><h2>{source.title}</h2></div><a className="text-link" target="_blank" rel="noreferrer" href={source.url||`/api/sources/${source.id}/original`}>원본 열기<ExternalLink size={15}/></a></div>
    {['image','pdf'].includes(source.kind)&&<div className="recognition-options"><label>인식 방식<select value={method} onChange={e=>setMethod(e.target.value)} disabled={processing}><option value="ocr">한국어 정밀 인식 (고해상도 분할 OCR + AI 글자 교정)</option><option value="ocr_fast">한국어 빠른 인식 (고해상도 분할 OCR 전용)</option><option value="vision">도표 및 그림 설명 (AI 시각 요약)</option></select></label>{method!=='vision'&&<label>사진 방향<select value={rotation} onChange={e=>setRotation(e.target.value)} disabled={processing}><option value="auto">글자 방향 자동 확인</option><option value="0">원본 방향 유지</option><option value="90">시계 방향 90도</option><option value="180">180도</option><option value="270">시계 방향 270도</option></select></label>}</div>}
    <div className="source-actions"><Button label={processing?'처리 중…':detail?.segments.length?'원본 다시 분석':['image','pdf'].includes(source.kind)?'원문 읽기':'내용 추출 · 임베딩'} onClick={()=>process(false)} icon={<RefreshCw size={16}/>} isDisabled={processing}/>{!!detail?.segments.length&&<Button variant={source.status==='review'?'primary':'secondary'} label={source.status==='review'?'내용 확인 완료 · 임베딩':'다시 임베딩'} onClick={()=>process(true)} isDisabled={processing}/>}
    {source.kind==='pdf'&&method==='vision'&&<label className="checkbox-label"><input type="checkbox" checked={visual} onChange={e=>setVisual(e.target.checked)}/>도표·그림도 설명</label>}</div>
    <p className="help">{source.kind==='video'?'60분 이하 영상의 음성과 대표 화면을 분석합니다. 모든 프레임을 분석하지는 않습니다.':source.kind==='youtube'?'자막을 학습 자료로 사용합니다. 화면 속 판서·그림은 포함되지 않습니다.':'사진·스캔은 원문을 먼저 읽고, 검토한 내용만 임베딩합니다. 손글씨·수식·선택 표시는 특히 확인하세요. OCR은 인쇄된 글자 중심이며, 그림의 의미는 AI 그림 설명 모드에서 별도로 확인할 수 있습니다.'}</p>
    {source.message&&<p className={source.status==='error'?'inline-error':'source-note'}>{source.status==='ready'&&<Check size={16}/>} {source.message}</p>}
    {!detail?<p role="status">자료를 여는 중입니다…</p>:detail.segments.length?<div className="segments">{detail.segments.map(row=><Segment key={row.id} row={row} onError={onError} onSaved={async()=>{await load();await onRefresh();}}/>)}</div>:processing?<p className="help">처리가 끝나면 이곳에서 인식한 문단을 확인할 수 있습니다.</p>:<div className="empty-state"><FilePlaceholder/><h3>자료가 안전하게 보관되었습니다.</h3><p>{['image','pdf'].includes(source.kind)?'‘원문 읽기’를 누르면 학습에 사용할 내용을 읽습니다.':'‘내용 추출 · 임베딩’을 누르면 학습에 사용할 내용을 읽습니다.'}</p></div>}
  </section>;
}
function FilePlaceholder(){return <div className="paper-symbol" aria-hidden="true"><span/><span/><span/></div>;}
