import React,{useEffect,useState} from 'react';
import {ExternalLink} from 'lucide-react';

export default function PdfPreview({base}){
  const [page,setPage]=useState(1),[pages,setPages]=useState(1),[image,setImage]=useState(''),[error,setError]=useState('');
  useEffect(()=>{
    const controller=new AbortController();let objectUrl='';
    setImage('');setError('');
    fetch(`${base}&preview=1&page=${page}`,{signal:controller.signal}).then(async response=>{
      if(!response.ok){const result=await response.json();throw new Error(result.error||'미리보기를 만들지 못했습니다.');}
      const blob=await response.blob();if(controller.signal.aborted)return;
      objectUrl=URL.createObjectURL(blob);setImage(objectUrl);setPages(Number(response.headers.get('X-Page-Count'))||1);
    }).catch(e=>{if(e.name!=='AbortError')setError(e.message);});
    return()=>{controller.abort();if(objectUrl)URL.revokeObjectURL(objectUrl);};
  },[base,page]);
  return <div className="pdf-preview"><div className="preview-pagination"><button disabled={page<=1} onClick={()=>setPage(page-1)}>이전 쪽</button><span>{page} / {pages}쪽</span><button disabled={page>=pages} onClick={()=>setPage(page+1)}>다음 쪽</button></div>
    {error?<p role="alert" className="inline-error">{error}</p>:image?<img src={image} alt={`시험지 ${page}쪽 인쇄 미리보기`}/>:<p role="status">시험지 미리보기를 만드는 중입니다…</p>}
    <a className="text-link" href={base} target="_blank" rel="noreferrer">PDF를 별도 창에서 열기<ExternalLink size={15}/></a></div>;
}
