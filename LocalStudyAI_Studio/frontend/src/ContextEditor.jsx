import React, {useRef} from 'react';
import {Paperclip, MessageSquare} from 'lucide-react';

export default function ContextEditor({value, onChange, onQuestion, onError}) {
  const fileInput = useRef();

  async function attach(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    const text = await file.text();
    e.target.value = '';
    if (file.size > 100000 || text.length > 16000) {
      onError('100KB 및 16,000자 이하 텍스트 파일을 선택해 주세요.');
      return;
    }
    onChange(`[첨부: ${file.name}]\n${text}`.slice(0, 16000));
  }

  return (
    <section className="context-editor">
      <header className="page-header">
        <div>
          <h1>질문에 참고 원문 덧붙이기</h1>
          <p>
            임베딩하지 않은 임시 코드 조각, 데이터 표, 기획 메모를 현재 대화의
            배경 지식으로 함께 전달합니다.
          </p>
        </div>
      </header>

      <label className="context-editor-label" htmlFor="expert-context">
        함께 전달할 원문 텍스트
      </label>
      <textarea
        id="expert-context"
        className="context-textarea"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        maxLength={16000}
        placeholder="C# 스크립트, 밸런스 테이블, 회의 메모 등 질문할 때 참고할 원문을 붙여넣으세요."
      />

      <div className="context-editor-bar">
        <span>
          {value.length.toLocaleString()} / 16,000자 · 현재 브라우저 세션 동안
          유지
        </span>
        <button
          type="button"
          className="quiet-link"
          onClick={() => fileInput.current.click()}
        >
          <Paperclip size={15} />
          텍스트 파일 불러오기
        </button>
        <input
          ref={fileInput}
          hidden
          type="file"
          accept=".txt,.md,.cs,.csv,.json"
          onChange={attach}
        />
      </div>

      <p className="helper-text">
        입력한 내용은 기존 임베딩 DB에 저장되지 않습니다. Gemini API 답변 생성을
        켜면 질문과 함께 전송됩니다.
      </p>

      <div className="context-editor-submit">
        <button type="button" className="btn-primary" onClick={onQuestion}>
          <MessageSquare size={16} />이 원문과 함께 질문하기
        </button>
      </div>
    </section>
  );
}
