import React,{useRef,useState} from 'react';
import {Button} from '@astryxdesign/core/Button';
import {Upload,FileText,Image,Video,Link as LinkIcon,NotebookPen,ArrowRight} from 'lucide-react';
import {api,send} from './api';

export default function ImportPanel({onAdded,onError}){
  const [mode,setMode]=useState('file'),[title,setTitle]=useState(''),[text,setText]=useState(''),[url,setUrl]=useState('');
  const [busy,setBusy]=useState(false),[drag,setDrag]=useState(false);const file=useRef();
  async function upload(files){
    if(busy||!files?.length)return;
    setBusy(true);
    try{
      for(const item of Array.from(files)){
        if(item.size>100*1024*1024)throw new Error(`${item.name}: 파일은 100MB 이하로 나눠 주세요.`);
        const result=await api('/upload',{method:'POST',headers:{'X-Filename':encodeURIComponent(item.name)},body:item});
        await onAdded(result.source_id);
      }
    }catch(e){onError(e.message);}finally{setBusy(false);if(file.current)file.current.value='';}
  }
  async function submit(e){
    e.preventDefault();setBusy(true);
    try{const result=await send('/sources',{title,text:mode==='note'?text:'',url:mode==='youtube'?url:''});
      setText('');setUrl('');setTitle('');await onAdded(result.source_id);
    }catch(e){onError(e.message);}finally{setBusy(false);}
  }
  return <section className="import-panel" aria-labelledby="import-title">
    <div className="section-heading"><h2 id="import-title">어떤 자료로 공부할까요?</h2><p>강의 자료부터 직접 정리한 노트까지, 출제에 사용할 자료를 모으세요.</p></div>
    <div className="input-tabs" role="group" aria-label="자료 추가 방식">{[['file','파일 업로드',Upload],['youtube','유튜브 링크',LinkIcon],['note','직접 작성',NotebookPen]].map(([id,label,Icon])=><button key={id} onClick={()=>setMode(id)} aria-pressed={mode===id}><Icon size={17}/>{label}</button>)}</div>
    {mode==='file'?<>
      <button className={`dropzone ${drag?'dragging':''}`} disabled={busy} onClick={()=>file.current.click()} onDragOver={e=>{e.preventDefault();setDrag(true);}} onDragLeave={()=>setDrag(false)} onDrop={e=>{e.preventDefault();setDrag(false);upload(e.dataTransfer.files);}}>
        <Upload size={32} strokeWidth={1.4}/><strong>{busy?'자료를 보관하는 중입니다…':'파일을 놓거나 눌러서 선택하세요'}</strong><span>PDF · 사진 · 영상 · 텍스트 / 파일당 최대 100MB</span>
      </button><input ref={file} hidden type="file" multiple accept=".pdf,.png,.jpg,.jpeg,.webp,.mp4,.mov,.mkv,.webm,.txt,.md" onChange={e=>upload(e.target.files)}/>
      <div className="format-notes"><p><FileText size={18}/><span><strong>PDF와 문서</strong>페이지와 문단을 출처로 보존합니다.</span></p><p><Image size={18}/><span><strong>사진과 도표</strong>인식된 내용을 확인하고 수정할 수 있습니다.</span></p><p><Video size={18}/><span><strong>영상 파일</strong>음성과 대표 화면 최대 12개를 분석합니다.</span></p></div>
    </>:<form onSubmit={submit} className="import-form">
      <label>자료 제목<input required maxLength={180} value={title} onChange={e=>setTitle(e.target.value)} placeholder="예: 통합과학 2단원 정리"/></label>
      {mode==='youtube'?<><label>유튜브 영상 링크<input required type="url" value={url} onChange={e=>setUrl(e.target.value)} placeholder="https://www.youtube.com/watch?v=…"/></label><p className="help">공개 영상의 자막을 가져옵니다. 영상 화면은 포함되지 않으며, 자막을 가져올 수 없으면 대본을 직접 작성할 수 있습니다.</p></>:<label>학습 내용<textarea required rows={10} maxLength={300000} value={text} onChange={e=>setText(e.target.value)} placeholder="공부한 내용이나 영상 대본을 붙여 넣으세요."/></label>}
      <Button type="submit" label={busy?'추가하는 중…':'자료 추가'} icon={<ArrowRight size={17}/>} isDisabled={busy}/>
    </form>}
    <div className="workflow-note"><strong>내 자료에서 시작하는 시험지</strong><p>자료를 추가하고 분석한 뒤, 인식된 내용을 확인하세요. 출제할 자료와 범위를 골라 나만의 시험지를 만들 수 있습니다.</p></div>
  </section>;
}
