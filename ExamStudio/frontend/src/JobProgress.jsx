import React,{useEffect,useState} from 'react';

function duration(ms){
  const seconds=Math.max(0,Math.floor(ms/1000));
  return seconds<60 ? seconds+'초' : Math.floor(seconds/60)+'분 '+seconds%60+'초';
}

export default function JobProgress({job,waiting,source,lastContact}){
  const [now,setNow]=useState(Date.now);
  useEffect(()=>{
    const timer=setInterval(()=>setNow(Date.now()),1000);
    return ()=>clearInterval(timer);
  },[]);
  const queued=job.state==='queued';
  const title=queued?'작업 대기 중':job.kind==='exam'?'시험지 생성 중':job.kind==='embed'?'임베딩 중':'학습 자료 처리 중';
  const created=Date.parse(job.created);
  return <div className="job-progress"><span className="spinner"/><div>
    <strong>{title}{source&&' · '+source.title}</strong>
    <p role="status">{job.message}</p>
    <small>{Number.isFinite(created)&&'요청 후 '+duration(now-created)}
      {lastContact>0&&now-lastContact>9000&&' · 마지막 상태 수신 '+duration(now-lastContact)+' 전'}</small>
  </div>{waiting>0&&<span>대기 {waiting}개</span>}</div>;
}

