import React,{useState,useEffect,useRef} from 'react';
import {Theme} from '@astryxdesign/core/theme';
import {Button} from '@astryxdesign/core/Button';
import {Plus,BookOpen,FileText,Check,Sun,Moon,Settings2,X,ArrowRight,RefreshCw,Trash2} from 'lucide-react';
import {themes} from './themes';
import {api,send,states,kinds} from './api';
import ImportPanel from './ImportPanel';
import JobProgress from './JobProgress';
import SourceDetail from './SourceDetail';
import {ExamForm,ExamResult} from './ExamPanel';

function preference(){try{return JSON.parse(localStorage.getItem('exam-studio:appearance'))||{};}catch{return {};}}
export default function App(){
  const [pref]=useState(preference),[theme,setTheme]=useState(themes[pref.theme]?pref.theme:'neutral'),[mode,setMode]=useState(pref.mode==='dark'?'dark':'light');
  const [workspace,setWorkspace]=useState({sources:[],exams:[],jobs:[]}),[tab,setTab]=useState('sources'),[active,setActive]=useState(''),[selected,setSelected]=useState([]);
  const [model,setModel]=useState(''),[modelList,setModelList]=useState([]),[modelError,setModelError]=useState(''),[error,setError]=useState(''),[settings,setSettings]=useState(false);
  const [geminiKey,setGeminiKey]=useState(''),[geminiConfigured,setGeminiConfigured]=useState(false),[keyBusy,setKeyBusy]=useState(false);
  const [exam,setExam]=useState(null),[pending,setPending]=useState(''),[loading,setLoading]=useState(true),[libraryOpen,setLibraryOpen]=useState(false);
  const [deleting,setDeleting]=useState(false),[notice,setNotice]=useState('');
  const sequence=useRef(0);
  const [lastContact,setLastContact]=useState(0);
  const [connectionLost,setConnectionLost]=useState(false);
  async function refresh(){
    const request=++sequence.current;
    const data=await api('/workspace',{signal:AbortSignal.timeout(15000)});
    if(request===sequence.current){setWorkspace(data);setLoading(false);setLastContact(Date.now());setConnectionLost(false);}
    return data;
  }
  async function removeSources(item){
    const ids=item?[item.id]:workspace.sources.map(s=>s.id);
    if(!ids.length||deleting)return;
    const label=item?'“'+item.title+'” 자료':'학습 자료 전체 '+ids.length+'개';
    if(!window.confirm(label+'를 삭제할까요?\nExamStudio에 저장된 사본, OCR 결과, 임베딩이 삭제됩니다. 만든 시험지와 그 안의 인용문은 보관됩니다.'))return;
    setDeleting(true);setError('');setNotice('');
    try{
      const result=item?await api('/sources/'+item.id,{method:'DELETE'}):await send('/sources',{source_ids:ids},'DELETE');
      const removed=new Set(ids);
      ++sequence.current;
      setWorkspace(old=>({...old,sources:old.sources.filter(s=>!removed.has(s.id))}));
      setSelected(old=>old.filter(id=>!removed.has(id)));
      setActive(old=>removed.has(old)?'':old);
      setNotice('학습 자료 '+result.deleted+'개를 삭제했습니다.'+(result.cleanup_pending?' 사용 중인 파일은 앱을 다시 열면 정리됩니다.':''));
    }catch(e){setError(e.message);}
    finally{try{await refresh();}catch(e){setError(e.message);}setDeleting(false);}
  }
  async function loadModels(){setModelError('');try{const data=await api('/models');setGeminiConfigured(!!data.gemini_configured);const list=data.models.filter(x=>x.capabilities.includes('completion'));setModelList(list);setModel(current=>list.some(x=>x.name===current)?current:(list.find(x=>x.name.startsWith('gemini:')&&x.name.includes('flash'))?.name||list.find(x=>x.name.includes('instruct')&&x.capabilities.includes('vision'))?.name||list.find(x=>x.capabilities.includes('vision'))?.name||list[0]?.name||''));if(!list.length)setModelError('사용 가능한 생성 모델이 없습니다. Ollama 또는 Gemini API 키를 확인하세요.');}catch(e){setModelError(e.message);}}
  async function updateGeminiKey(clear=false){setKeyBusy(true);try{await send('/gemini-key',{api_key:clear?'':geminiKey.trim()});setGeminiKey('');await loadModels();}catch(e){setError(e.message);}finally{setKeyBusy(false);}}
  useEffect(()=>{
    let closed=false, timer;
    async function poll(){
      try{await refresh();}
      catch{if(!closed){setConnectionLost(true);setLoading(false);}}
      finally{if(!closed)timer=setTimeout(poll,2500);}
    }
    poll();loadModels();
    return ()=>{closed=true;clearTimeout(timer);};
  },[]);
  useEffect(()=>{try{localStorage.setItem('exam-studio:appearance',JSON.stringify({theme,mode}));}catch{}},[theme,mode]);
  useEffect(()=>{if(!pending)return;const job=workspace.jobs.find(x=>x.target===pending);if(job?.state==='done'){openExam(pending);setPending('');}else if(job?.state==='error'){setError(job.message);setPending('');}},[workspace.jobs,pending]);
  async function openExam(id){try{const result=await api('/exams/'+id);setExam(result);setTab('results');}catch(e){setError(e.message);}}
  const source=workspace.sources.find(x=>x.id===active);
  const usable=selected.filter(id=>workspace.sources.some(x=>x.id===id&&x.status==='ready'));
  const jobs=workspace.jobs.filter(x=>['queued','running'].includes(x.state));
  const activeJob=jobs.find(job=>job.state==='running')||jobs[jobs.length-1];
  const lastError=workspace.jobs.find(x=>x.state==='error'&&x.target===active);
  function select(id){setSelected(old=>old.includes(id)?old.filter(x=>x!==id):[...old,id]);}
  const added=async id=>{await refresh();setActive(id);setTab('sources');};
  return <Theme theme={themes[theme]} mode={mode}><div className="exam-app"><a href="#workspace" className="skip-link">작업 공간으로 이동</a>
    <header className="app-header"><a className="brand" href="/" aria-label="Exam Studio 홈"><BookOpen size={24} strokeWidth={1.7}/><strong>Exam Studio</strong></a><span className="app-purpose">내 자료로 만드는 나만의 시험지</span><div className="appearance"><label className="theme-picker">테마<select aria-label="테마" value={theme} onChange={e=>setTheme(e.target.value)}>{Object.keys(themes).map(x=><option key={x} value={x}>{x[0].toUpperCase()+x.slice(1)}</option>)}</select></label><button className="icon-button" aria-label={mode==='light'?'다크 모드':'라이트 모드'} onClick={()=>setMode(mode==='light'?'dark':'light')}>{mode==='light'?<Moon size={19}/>:<Sun size={19}/>}</button><button className="icon-button" aria-label="모델 설정" aria-expanded={settings} onClick={()=>setSettings(!settings)}><Settings2 size={19}/></button></div></header>
    {settings&&<section className="model-settings"><label>출제 및 한글 정밀 교정 모델<select value={model} onChange={e=>setModel(e.target.value)}>{!modelList.length&&<option value="">사용 가능한 모델 없음</option>}{modelList.map(x=><option key={x.name} value={x.name}>{x.name.startsWith('gemini:')?`Gemini · ${x.name.slice(7)}`:x.name}{x.capabilities.includes('vision')?' (이미지 지원)':''}</option>)}</select></label><label className="gemini-key-field">Gemini API 키 {geminiConfigured?'(저장됨 · 선택)':'(선택)'}<div className="gemini-key-row"><input type="password" value={geminiKey} onChange={e=>setGeminiKey(e.target.value)} placeholder={geminiConfigured?'새 키로 변경 시 입력':'비워 두면 로컬 Ollama만 사용'}/><button type="button" className="text-link" disabled={keyBusy||!geminiKey.trim()} onClick={()=>updateGeminiKey(false)}>키 저장</button>{geminiConfigured&&<button type="button" className="text-link" disabled={keyBusy} onClick={()=>updateGeminiKey(true)}>삭제</button>}</div></label><p>고해상도 분할 OCR로 모든 줄 위치를 잡은 뒤, 불확실한 한글 구간만 선택한 비전 모델로 정밀 교정합니다.</p><button className="text-link" onClick={loadModels}><RefreshCw size={16}/>목록 새로고침</button></section>}
    {modelError&&<div className="connection-notice" role="status">{modelError}<button onClick={loadModels}>다시 확인</button></div>}
    <div className="app-layout"><aside className={`library ${libraryOpen?'expanded':''}`}><div className="library-top"><h2>나의 학습 자료</h2><span>{workspace.sources.length}</span><button className="library-toggle text-link" aria-expanded={libraryOpen} onClick={()=>setLibraryOpen(!libraryOpen)}>{libraryOpen?'접기':'자료 · 시험지 펼치기'}</button></div><Button label="자료 추가" icon={<Plus size={17}/>} variant="secondary" onClick={()=>{setActive('');setTab('sources');}}/>
      <div className="library-hint source-controls"><span>체크한 자료에서 문제를 만듭니다.</span>{workspace.can_delete_sources&&workspace.sources.length>0&&<button type="button" className="text-link" disabled={deleting} onClick={()=>removeSources(null)}>전체 삭제</button>}</div><div className="source-list">{loading?<p>자료를 불러오는 중…</p>:workspace.sources.length?workspace.sources.map(item=><div key={item.id} className={`source-row ${active===item.id&&tab==='sources'?'active':''}`}><input type="checkbox" aria-label={`${item.title} 출제 자료 선택`} disabled={item.status!=='ready'} checked={usable.includes(item.id)} onChange={()=>select(item.id)}/><button onClick={()=>{setActive(item.id);setTab('sources');}}><strong>{item.title}</strong><span><span className={item.status==='ready'?'ready-dot':'state-dot'}/>{kinds[item.kind]} · {states[item.status]}</span></button>{workspace.can_delete_sources&&<button type="button" className="remove-source" title="자료 삭제" aria-label={item.title+' 삭제'} disabled={deleting} onClick={()=>removeSources(item)}><Trash2 size={16}/></button>}</div>):<p className="library-empty">아직 자료가 없습니다.<br/>첫 학습 자료를 추가해 보세요.</p>}</div>
      <div className="selection-summary"><span>{usable.length}개 자료 선택</span><button className="text-link" onClick={()=>setTab('create')} disabled={!usable.length}>출제하기<ArrowRight size={15}/></button></div>
      <div className="saved-exams"><h2>만든 시험지</h2>{workspace.exams.length?workspace.exams.map(x=><button key={x.id} className={exam?.id===x.id&&tab==='results'?'active':''} onClick={()=>openExam(x.id)}><FileText size={16}/><span>{x.title}</span></button>):<p>완성한 시험지가 여기에 보관됩니다.</p>}</div>
      <div className="library-footer"><Check size={14}/><span>이 앱의 자료와 임베딩은<br/>독립 저장소에 보관합니다.</span></div></aside>
      <main id="workspace"><nav className="steps" aria-label="시험지 제작 단계">{[['sources','자료 준비'],['create','출제 설정'],['results','시험지 확인']].map(([id,label],i)=><button key={id} aria-current={tab===id?'step':undefined} disabled={id==='results'&&!exam} onClick={()=>setTab(id)}><span>{i+1}</span>{label}</button>)}</nav>
        {notice&&<p className="help" role="status">{notice}</p>}
        {error&&<div className="error-banner" role="alert"><span>{error}</span><button className="icon-button" aria-label="오류 닫기" onClick={()=>setError('')}><X size={17}/></button></div>}
        {connectionLost&&<p className="inline-error" role="status">서버 응답을 기다리고 있습니다. 연결되면 작업 상태를 다시 표시합니다.</p>}
        {activeJob&&<JobProgress job={activeJob} waiting={jobs.length-1}
          source={workspace.sources.find(s=>s.id===activeJob.target)} lastContact={lastContact}/>}
        {lastError&&source?.status==='error'&&<p className="inline-error">{lastError.message}</p>}
        <div className="work-surface">{tab==='sources'?(source?<SourceDetail key={source.id} source={source} queued={jobs.some(j=>j.target===source.id)} model={model} onError={setError} onRefresh={refresh}/>:<ImportPanel onAdded={added} onError={setError}/>):tab==='create'?<ExamForm selected={usable} model={model} busy={!!pending} onError={setError} onStarted={job=>{setPending(job.target);refresh();}}/>:exam?<ExamResult key={exam.id} exam={exam} sources={workspace.sources} onSaved={setExam} onError={setError}/>:null}</div>
      </main></div></div></Theme>;
}
