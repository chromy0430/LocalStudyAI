import React, {useEffect, useState} from 'react';
import {Play, Square, RefreshCw} from 'lucide-react';
import {get} from './api.js';

const DESCRIPTIONS = {
  pdf: 'PDF 본문 텍스트와 페이지 이미지',
  video: '영상 프레임, 음성 파형, Whisper 자막',
  code: 'C#, C++, Python, Shader 소스코드',
  text: 'TXT, Markdown, CSV, JSON 일반 문서',
};

export default function Indexing({onError}) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [busyAction, setBusyAction] = useState(false);

  async function refresh() {
    try {
      const next = await get('/api/indexing');
      setData(next);
    } catch (e) {
      onError?.(e.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    refresh();
  }, []);

  const isRunning = data?.job?.status === 'running';

  useEffect(() => {
    if (!isRunning) return;
    const id = setInterval(refresh, 2500);
    return () => clearInterval(id);
  }, [isRunning]);

  async function start(category) {
    setBusyAction(true);
    try {
      const res = await fetch('/api/indexing/start', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({category}),
      });
      const result = await res.json();
      if (!res.ok) throw Error(result.error || '임베딩 작업을 시작하지 못했습니다.');
      await refresh();
    } catch (e) {
      onError?.(e.message);
    } finally {
      setBusyAction(false);
    }
  }

  async function cancel() {
    setBusyAction(true);
    try {
      const res = await fetch('/api/indexing/cancel', {method: 'POST'});
      const result = await res.json();
      if (!res.ok) throw Error(result.error || '작업 중지에 실패했습니다.');
      await refresh();
    } catch (e) {
      onError?.(e.message);
    } finally {
      setBusyAction(false);
    }
  }

  const progress = data?.progress || {};
  const total = Number(progress.total || 0);
  const done = Number(progress.completed || 0);
  const pct = total > 0 ? Math.min(100, Math.round((done / total) * 100)) : 0;

  return (
    <section className="native-tool-page">
      <header className="page-header">
        <div>
          <h1>유형별 증분 임베딩 관리</h1>
          <p>
            새로 넣었거나 바뀐 파일만 선택해 임베딩하며, 기존 인덱스와 완료된
            체크포인트는 안전하게 유지합니다.
          </p>
        </div>
        <div className="tool-header-actions">
          <button
            type="button"
            className="btn-secondary"
            disabled={loading || busyAction}
            onClick={refresh}
          >
            <RefreshCw size={15} />
            상태 새로고침
          </button>
          {isRunning ? (
            <button
              type="button"
              className="btn-secondary"
              disabled={busyAction}
              onClick={cancel}
            >
              <Square size={14} />
              작업 중지
            </button>
          ) : (
            <button
              type="button"
              className="btn-primary"
              disabled={loading || busyAction}
              onClick={() => start('all')}
            >
              <Play size={15} />
              전체 종류 증분 임베딩
            </button>
          )}
        </div>
      </header>

      <div className="indexing-list">
        {(data?.categories || []).map((cat) => (
          <div className="indexing-row" key={cat.id}>
            <div className="indexing-info">
              <strong>{cat.label}</strong>
              <span>{DESCRIPTIONS[cat.id] || ''}</span>
            </div>
            <div className="indexing-stats tabular">
              <span>발견 {cat.found.toLocaleString()}</span>
              <span>등록 {cat.completed.toLocaleString()}</span>
              <span>확인 필요 {cat.waiting.toLocaleString()}</span>
            </div>
            <button
              type="button"
              className="btn-secondary"
              disabled={isRunning || busyAction}
              onClick={() => start(cat.id)}
            >
              <Play size={14} />
              {cat.label}만 실행
            </button>
          </div>
        ))}
      </div>

      <section className="indexing-status-section" aria-label="실행 상태 및 로그">
        <div className="indexing-status-head">
          <h2>실행 상태 및 로그</h2>
          <span className="tabular">
            상태: {data?.job?.status || 'idle'}
            {progress.stage ? ` · 단계: ${progress.stage}` : ''}
          </span>
        </div>

        {total > 0 && (
          <div className="progress-wrap">
            <div className="progress-track">
              <div className="progress-fill" style={{width: `${pct}%`}} />
            </div>
            <span className="tabular">
              {done} / {total} ({pct}%)
            </span>
          </div>
        )}

        {progress.file && (
          <p className="helper-text">현재 파일: {progress.file}</p>
        )}
        {progress.error && (
          <p role="alert" className="error-message">
            {progress.error}
          </p>
        )}

        <pre className="log-viewer" tabIndex={0}>
          {data?.log || '아직 기록된 실행 로그가 없습니다.'}
        </pre>

        <p className="helper-text">
          기존 인덱스 재사용 {data?.summary?.legacy ?? 0}개 · Studio 증분 등록{' '}
          {data?.summary?.studio ?? 0}개 · 실패 {data?.summary?.failed ?? 0}개
          (저장 위치: {data?.studio_dir || ''})
        </p>
      </section>
    </section>
  );
}
