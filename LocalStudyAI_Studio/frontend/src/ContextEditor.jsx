import React,{useRef} from 'react';
import {FileText,Paperclip,MessageSquare} from 'lucide-react';
import {Button} from '@astryxdesign/core/Button';
export default function ContextEditor({value,onChange,onQuestion,onError}){
  const fileInput=useRef();
  async function attach(e){const file=e.target.files?.[0];if(!file)return;const text=await file.text();e.target.value='';if(file.size>100000||text.length>16000){onError('100KB·16,000자 이하 텍스트를 선택해 주세요.');return;}onChange(`[첨부: ${file.name}]\n${text}`.slice(0,16000));}
  return <section className="context-editor"><div className="page-heading"><div><h1>전문가 자료</h1><p>코드·표·메모를 질문과 함께 전달하세요.</p></div><FileText size={25} strokeWidth={1.5}/></div><label htmlFor="expert-context">질문에 추가할 원문</label><textarea id="expert-context" value={value} onChange={e=>onChange(e.target.value)} maxLength={16000} placeholder="C# 코드, 게임 데이터, 기획서 일부 등을 붙여넣으세요."/><div className="context-editor-footer"><span>{value.length.toLocaleString()} / 16,000자 · 현재 작업공간에서 유지</span><Button label="텍스트 불러오기" variant="secondary" icon={<Paperclip size={15}/>} onClick={()=>fileInput.current.click()}/><input ref={fileInput} hidden type="file" accept=".txt,.md,.cs,.csv,.json" onChange={attach}/></div><p className="field-help">이 자료는 이번 작업공간의 질문에 추가되며 자동으로 임베딩되지 않습니다. Gemini 답변 생성을 선택하면 질문과 함께 전송됩니다.</p><Button label="자료를 가지고 질문하기" variant="primary" icon={<MessageSquare size={16}/>} onClick={onQuestion}/></section>;
}
