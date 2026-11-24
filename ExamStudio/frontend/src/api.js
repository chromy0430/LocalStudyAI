export async function api(path, options={}) {
  const response=await fetch('/api'+path,options);
  const result=await response.json();
  if(!response.ok)throw new Error(result.error||'요청을 완료하지 못했습니다.');
  return result;
}
export const send=(path,data,method='POST')=>api(path,{method,headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
export function position(locator={}) {
  if(locator.page)return `${locator.page}쪽`;
  if(locator.start!==undefined){const s=Math.floor(locator.start);return `${Math.floor(s/60)}:${String(s%60).padStart(2,'0')}`;}
  return '직접 작성한 노트';
}
export const states={new:'처리 전',processing:'분석 중',review:'원문 검토 필요',ready:'출제 가능',error:'확인 필요',edited:'재임베딩 필요',outdated:'재임베딩 필요'};
export const kinds={pdf:'PDF',image:'이미지',video:'영상',youtube:'유튜브',text:'노트'};
