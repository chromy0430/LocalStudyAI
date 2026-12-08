export default function({parentElement,data}) {
  const doc=parentElement.ownerDocument, win=doc.defaultView;
  const storageKey='localstudyai.appearance.v1';
  const select=parentElement.querySelector('#lsa-theme');
  const mode=parentElement.querySelector('#lsa-mode');
  const status=parentElement.querySelector('#lsa-status');
  const valid=value=>({theme:Object.hasOwn(data.themes,value?.theme)?value.theme:(Object.hasOwn(data.themes,'studio')?'studio':'y2k'),mode:value?.mode==='dark'?'dark':'light'});
  const read=()=>{try{return valid(JSON.parse(win.localStorage.getItem(storageKey)));}catch{return valid(null);}};
  let current=read();
  const query=new URLSearchParams(win.location.search);
  if(Object.hasOwn(data.themes,query.get('theme')))current=valid({theme:query.get('theme'),mode:query.get('mode')});
  select.replaceChildren(...Object.entries(data.themes).map(([id,t])=>new Option(t.name,id)));
  let style=doc.getElementById('lsa-appearance-style');
  if(!style){style=doc.createElement('style');style.id='lsa-appearance-style';doc.head.append(style);}
  style.textContent=data.css;
  const apply=(value,persist=false)=>{
    current=valid(value);
    const theme=data.themes[current.theme],effective=theme.darkOnly?'dark':current.mode;
    const root=doc.documentElement;
    // Only public CSS custom properties and our own attributes; no Streamlit state.
    for(const [key,val] of Object.entries(theme.tokens)) root.style.setProperty(key,val);
    root.style.setProperty('--lsa-font',data.fonts[current.theme]);
    root.style.setProperty('color-scheme',effective);
    root.style.setProperty('--lsa-scheme',effective);
    root.dataset.lsaTheme=current.theme;root.dataset.lsaMode=effective;
    select.value=current.theme;mode.value=effective;mode.disabled=theme.darkOnly;
    mode.title=theme.darkOnly?'Gothic은 어두운 화면 전용입니다.':'';
    let saved=true;
    if(persist){try{win.localStorage.setItem(storageKey,JSON.stringify(current));}catch{saved=false;}}
    status.textContent=!saved?'이 브라우저에서 저장할 수 없습니다. 현재 화면에만 적용됩니다.':theme.darkOnly?'Gothic · 어두운 화면 전용':'이 브라우저에 자동 저장 · 선택 즉시 적용';
  };
  const changed=()=>apply({theme:select.value,mode:mode.disabled?current.mode:mode.value},true);
  select.addEventListener('change',changed);mode.addEventListener('change',changed);
  const sync=e=>{if(e.key===storageKey)apply(read());};
  win.addEventListener('storage',sync);
  const receive=e=>{
    if(e.origin!=='http://127.0.0.1:8501'||e.source!==win.parent||e.data?.type!=='localstudyai:appearance')return;
    apply(e.data.value);
  };
  win.addEventListener('message',receive);
  apply(current);
  if(win.parent!==win)win.parent.postMessage({type:'localstudyai:appearance-ready'},'http://127.0.0.1:8501');
  return()=>{select.removeEventListener('change',changed);mode.removeEventListener('change',changed);win.removeEventListener('storage',sync);win.removeEventListener('message',receive);};
}
