import React,{useState,useEffect} from 'react';
import {Theme} from '@astryxdesign/core/theme';
import {Button} from '@astryxdesign/core/Button';
import {Plus,BookOpen,FileText,Check,Sun,Moon,Settings2,X,ArrowRight,RefreshCw} from 'lucide-react';
import {themes} from './themes';
import {api,states,kinds} from './api';
import ImportPanel from './ImportPanel';
import SourceDetail from './SourceDetail';
import {ExamForm,ExamResult} from './ExamPanel';

function preference(){try{return JSON.parse(localStorage.getItem('exam-studio:appearance'))||{};}catch{return {};}}
export default function App(){
  const [pref]=useState(preference),[theme,setTheme]=useState(themes[pref.theme]?pref.theme:'neutral'),[mode,setMode]=useState(pref.mode==='dark'?'dark':'light');
  const [workspace,setWorkspace]=useState({sources:[],exams:[],jobs:[]}),[tab,setTab]=useState('sources'),[active,setActive]=useState(''),[selected,setSelected]=useState([]);
  const [model,setModel]=useState(''),[modelList,setModelList]=useState([]),[modelError,setModelError]=useState(''),[error,setError]=useState(''),[settings,setSettings]=useState(false);
  const [exam,setExam]=useState(null),[pending,setPending]=useState(''),[loading,setLoading]=useState(true),[libraryOpen,setLibraryOpen]=useState(false);
  async function refresh(){const data=await api('/workspace');setWorkspace(data);setLoading(false);return data;}
  async function loadModels(){setModelError('');try{const data=await api('/models');const list=data.models.filter(x=>x.capabilities.includes('completion'));setModelList(list);setModel(current=>list.some(x=>x.name===current)?current:(list.find(x=>x.name.includes('instruct')&&x.capabilities.includes('vision'))?.name||list.find(x=>x.capabilities.includes('vision'))?.name||list[0]?.name||''));if(!list.length)setModelError('사용 가능한 생성 모델이 없습니다. Ollama에 이미지 인식 모델을 설치하세요.');}catch(e){setModelError(e.message);}}
  useEffect(()=>{refresh().catch(e=>{setError(e.message);setLoading(false);});loadModels();const timer=setInterval(()=>refresh().catch(()=>{}),2500);return()=>clearInterval(timer);},[]);
  useEffect(()=>{try{localStorage.setItem('exam-studio:appearance',JSON.stringify({theme,mode}));}catch{}},[theme,mode]);
  useEffect(()=>{if(!pending)return;const job=workspace.jobs.find(x=>x.target===pending);if(job?.state==='done'){openExam(pending);setPending('');}else if(job?.state==='error'){setError(job.message);setPending('');}},[workspace.jobs,pending]);
  async function openExam(id){try{const result=await api('/exams/'+id);setExam(result);setTab('results');}catch(e){setError(e.message);}}
  const source=workspace.sources.find(x=>x.id===active);
  const usable=selected.filter(id=>workspace.sources.some(x=>x.id===id&&x.status==='ready'));
  const jobs=workspace.jobs.filter(x=>['queued','running'].includes(x.state));
  const activeJob=jobs[0];
  const lastError=workspace.jobs.find(x=>x.state==='error'&&x.target===active);
  function select(id){setSelected(old=>old.includes(id)?old.filter(x=>x!==id):[...old,id]);}
  const added=async id=>{await refresh();setActive(id);setTab('sources');};
  return <Theme theme={themes[theme]} mode={mode}><div className="exam-app"><a href="#workspace" className="skip-link">작업 공간으로 이동</a>
    <header className="app-header"><a className="brand" href="/" aria-label="Exam Studio 홈"><BookOpen size={24} strokeWidth={1.7}/><strong>Exam Studio</strong></a><span className="app-purpose">내 자료로 만드는 나만의 시험지</span><div className="appearance"><label className="theme-picker">테마<select aria-label="테마" value={theme} onChange={e=>setTheme(e.target.value)}>{Object.keys(themes).map(x=><option key={x} value={x}>{x[0].toUpperCase()+x.slice(1)}</option>)}</select></label><button className="icon-button" aria-label={mode==='light'?'다크 모드':'라이트 모드'} onClick={()=>setMode(mode==='light'?'dark':'light')}>{mode==='light'?<Moon size={19}/>:<Sun size={19}/>}</button><button className="icon-button" aria-label="모델 설정" aria-expanded={settings} onClick={()=>setSettings(!settings)}><Settings2 size={19}/></button></div></header>
    {settings&&<section className="model-settings"><label>출제 · 그림 설명 모델<select value={model} onChange={e=>setModel(e.target.value)}>{!modelList.length&&<option value="">사용 가능한 모델 없음</option>}{modelList.map(x=><option key={x.name} value={x.name}>{x.name}{x.capabilities.includes('vision')?' · 이미지 지원':''}</option>)}</select></label><p>사진의 글자는 전용 한국어 OCR로 읽습니다. 선택한 Ollama 모델은 문제 생성과 AI 그림 설명에 사용합니다.</p><button className="text-link" onClick={loadModels}><RefreshCw size={16}/>목록 새로고침</button></section>}
    {modelError&&<div className="connection-notice" role="status">{modelError}<button onClick={loadModels}>다시 확인</button></div>}
    <div className="app-layout"><aside className={`library ${libraryOpen?'expanded':''}`}><div className="library-top"><h2>나의 학습 자료</h2><span>{workspace.sources.length}</span><button className="library-toggle text-link" aria-expanded={libraryOpen} onClick={()=>setLibraryOpen(!libraryOpen)}>{libraryOpen?'접기':'자료 · 시험지 펼치기'}</button></div><Button label="자료 추가" icon={<Plus size={17}/>} variant="secondary" onClick={()=>{setActive('');setTab('sources');}}/>
      <p className="library-hint">체크한 자료에서 문제를 만듭니다.</p><div className="source-list">{loading?<p>자료를 불러오는 중…</p>:workspace.sources.length?workspace.sources.map(item=><div key={item.id} className={`source-row ${active===item.id&&tab==='sources'?'active':''}`}><input type="checkbox" aria-label={`${item.title} 출제 자료 선택`} disabled={item.status!=='ready'} checked={usable.includes(item.id)} onChange={()=>select(item.id)}/><button onClick={()=>{setActive(item.id);setTab('sources');}}><strong>{item.title}</strong><span><span className={item.status==='ready'?'ready-dot':'state-dot'}/>{kinds[item.kind]} · {states[item.status]}</span></button></div>):<p className="library-empty">아직 자료가 없습니다.<br/>첫 학습 자료를 추가해 보세요.</p>}</div>
      <div className="selection-summary"><span>{usable.length}개 자료 선택</span><button className="text-link" onClick={()=>setTab('create')} disabled={!usable.length}>출제하기<ArrowRight size={15}/></button></div>
      <div className="saved-exams"><h2>만든 시험지</h2>{workspace.exams.length?workspace.exams.map(x=><button key={x.id} className={exam?.id===x.id&&tab==='results'?'active':''} onClick={()=>openExam(x.id)}><FileText size={16}/><span>{x.title}</span></button>):<p>완성한 시험지가 여기에 보관됩니다.</p>}</div>
      <div className="library-footer"><Check size={14}/><span>이 앱의 자료와 임베딩은<br/>독립 저장소에 보관합니다.</span></div></aside>
      <main id="workspace"><nav className="steps" aria-label="시험지 제작 단계">{[['sources','자료 준비'],['create','출제 설정'],['results','시험지 확인']].map(([id,label],i)=><button key={id} aria-current={tab===id?'step':undefined} disabled={id==='results'&&!exam} onClick={()=>setTab(id)}><span>{i+1}</span>{label}</button>)}</nav>
        {error&&<div className="error-banner" role="alert"><span>{error}</span><button className="icon-button" aria-label="오류 닫기" onClick={()=>setError('')}><X size={17}/></button></div>}
        {activeJob&&<div className="job-progress" role="status"><span className="spinner"/><div><strong>{activeJob.kind==='exam'?'시험지를 만들고 있습니다':'학습 자료를 처리하고 있습니다'}</strong><p>{activeJob.message}</p></div>{jobs.length>1&&<span>대기 {jobs.length-1}개</span>}</div>}
        {lastError&&source?.status==='error'&&<p className="inline-error">{lastError.message}</p>}
        <div className="work-surface">{tab==='sources'?(source?<SourceDetail key={source.id} source={source} model={model} onError={setError} onRefresh={refresh}/>:<ImportPanel onAdded={added} onError={setError}/>):tab==='create'?<ExamForm selected={usable} model={model} busy={!!pending} onError={setError} onStarted={job=>{setPending(job.target);refresh();}}/>:exam?<ExamResult key={exam.id} exam={exam} onSaved={setExam} onError={setError}/>:null}</div>
      </main></div></div></Theme>;
}
