import React, {useEffect, useRef, useState} from 'react';
import {Plus, Save, Sparkles, Download, Upload, FileText} from 'lucide-react';
import {get} from './api.js';

export default function Planning({
  provider,
  setProvider,
  model,
  setModel,
  models,
  modelStatus,
  onError,
}) {
  const [docs, setDocs] = useState([]);
  const [doc, setDoc] = useState(null);
  const [activeSecId, setActiveSecId] = useState('');
  const [outlineOpen, setOutlineOpen] = useState(false);
  const [outlineText, setOutlineText] = useState('');
  const [busy, setBusy] = useState('');
  const [notice, setNotice] = useState('');
  const [dirty, setDirty] = useState(false);
  const importInput = useRef();

  async function refreshList() {
    const res = await get('/api/planning');
    setDocs(res.documents || []);
    return res.documents || [];
  }

  async function openDoc(id) {
    if (!id) return;
    setBusy('기획서를 불러오는 중...');
    setNotice('');
    try {
      const loaded = await get(`/api/planning/${id}`);
      setDoc(loaded);
      setActiveSecId(loaded.sections?.[0]?.id || '');
      setOutlineText((loaded.sections || []).map((s) => s.title).join('\n'));
      setDirty(false);
    } catch (e) {
      onError?.(e.message);
    } finally {
      setBusy('');
    }
  }

  useEffect(() => {
    refreshList()
      .then((list) => {
        if (list.length) openDoc(list[0].id);
      })
      .catch((e) => onError?.(e.message));
  }, []);

  async function createDoc(importJson = '') {
    setBusy(importJson ? 'JSON 기획서를 가져오는 중...' : '새 기획서를 만드는 중...');
    setNotice('');
    try {
      const res = await fetch('/api/planning', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(importJson ? {import_json: importJson} : {}),
      });
      const created = await res.json();
      if (!res.ok) throw Error(created.error || '기획서를 생성하지 못했습니다.');
      await refreshList();
      setDoc(created);
      setActiveSecId(created.sections?.[0]?.id || '');
      setOutlineText((created.sections || []).map((s) => s.title).join('\n'));
      setDirty(false);
      setNotice('새 기획서를 생성해 저장했습니다.');
    } catch (e) {
      onError?.(e.message);
    } finally {
      setBusy('');
    }
  }

  async function saveDoc() {
    if (!doc) return;
    setBusy('리비전을 저장하는 중...');
    setNotice('');
    try {
      const res = await fetch(`/api/planning/${doc.id}/save`, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(doc),
      });
      const saved = await res.json();
      if (!res.ok) throw Error(saved.error || '저장에 실패했습니다.');
      setDoc(saved);
      setDirty(false);
      await refreshList();
      setNotice('새 불변 리비전으로 저장했습니다.');
    } catch (e) {
      onError?.(e.message);
    } finally {
      setBusy('');
    }
  }

  async function applyOutline() {
    if (!doc) return;
    setBusy('목차를 갱신하는 중...');
    setNotice('');
    try {
      if (dirty) await saveDoc();
      const res = await fetch(`/api/planning/${doc.id}/outline`, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({outline: outlineText}),
      });
      const updated = await res.json();
      if (!res.ok) throw Error(updated.error || '목차 적용에 실패했습니다.');
      setDoc(updated);
      setActiveSecId(updated.sections?.[0]?.id || '');
      setOutlineOpen(false);
      setDirty(false);
      setNotice('목차를 반영하고 이전 절 내용은 보관했습니다.');
    } catch (e) {
      onError?.(e.message);
    } finally {
      setBusy('');
    }
  }

  async function runGenerate(mode) {
    if (!doc) return;
    if (!model) {
      onError?.('초안 작성이나 검토에 사용할 모델을 먼저 선택해 주세요.');
      return;
    }
    setBusy(mode === 'review' ? '전체 기획서를 검토하는 중...' : '선택한 절 초안을 작성하는 중...');
    setNotice('');
    try {
      if (dirty) {
        const sRes = await fetch(`/api/planning/${doc.id}/save`, {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify(doc),
        });
        if (!sRes.ok) throw Error('저장 중 오류가 발생했습니다.');
      }
      const res = await fetch(`/api/planning/${doc.id}/generate`, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
          mode,
          section_id: activeSecId,
          provider,
          model,
        }),
      });
      const updated = await res.json();
      if (!res.ok) throw Error(updated.error || 'AI 생성에 실패했습니다.');
      setDoc(updated);
      setDirty(false);
      setNotice(
        mode === 'review'
          ? '전체 검토 의견을 생성해 저장했습니다.'
          : '선택한 절의 [AI 제안] 초안을 반영했습니다.',
      );
    } catch (e) {
      onError?.(e.message);
    } finally {
      setBusy('');
    }
  }

  function patchDoc(patch) {
    setDoc((prev) => (prev ? {...prev, ...patch} : prev));
    setDirty(true);
  }

  function patchSectionBody(body) {
    setDoc((prev) =>
      prev
        ? {
            ...prev,
            sections: prev.sections.map((s) =>
              s.id === activeSecId ? {...s, body} : s,
            ),
          }
        : prev,
    );
    setDirty(true);
  }

  const activeSection = doc?.sections?.find((s) => s.id === activeSecId) || null;

  return (
    <section className="native-tool-page">
      <header className="page-header">
        <div>
          <h1>근거 기반 게임 기획서 작성</h1>
          <p>
            확정된 사양과 AI 제안을 분리해 기록하고, 한국어 조판 PDF와 Markdown으로
            내보냅니다.
          </p>
        </div>
        <div className="tool-header-actions">
          <button
            type="button"
            className="btn-secondary"
            disabled={!!busy}
            onClick={() => importInput.current?.click()}
          >
            <Upload size={15} />
            JSON 가져오기
          </button>
          <input
            ref={importInput}
            hidden
            type="file"
            accept=".json"
            onChange={async (e) => {
              const f = e.target.files?.[0];
              e.target.value = '';
              if (f) await createDoc(await f.text());
            }}
          />
          <button
            type="button"
            className="btn-primary"
            disabled={!!busy}
            onClick={() => createDoc('')}
          >
            <Plus size={16} />새 기획서
          </button>
        </div>
      </header>

      <div className="planning-bar">
        <label htmlFor="planning-doc-select">저장된 기획서</label>
        <select
          id="planning-doc-select"
          value={doc?.id || ''}
          disabled={!!busy}
          onChange={(e) => openDoc(e.target.value)}
        >
          <option value="">
            {docs.length ? '문서를 선택하세요' : '저장된 기획서 없음'}
          </option>
          {docs.map((item) => (
            <option key={item.id} value={item.id}>
              {item.title} (v{item.version})
            </option>
          ))}
        </select>

        {doc && (
          <div className="planning-exports">
            <a
              className="quiet-link"
              href={`/api/planning/${doc.id}/export?format=pdf`}
            >
              <Download size={14} />
              PDF
            </a>
            <a
              className="quiet-link"
              href={`/api/planning/${doc.id}/export?format=markdown`}
            >
              <Download size={14} />
              Markdown
            </a>
            <a
              className="quiet-link"
              href={`/api/planning/${doc.id}/export?format=json`}
            >
              <Download size={14} />
              JSON
            </a>
          </div>
        )}
      </div>

      {busy && (
        <p className="request-status" role="status">
          {busy}
        </p>
      )}
      {notice && (
        <p className="inline-notice-bar" role="status">
          {notice}
        </p>
      )}

      {!doc ? (
        <div className="empty-sheet">
          <h2>저장된 기획서를 선택하거나 새 기획서를 시작하세요</h2>
          <p>
            8개 기본 GDD 절 구조와 불변 리비전 백업이 자동으로 준비됩니다.
          </p>
        </div>
      ) : (
        <>
          <div className="planning-meta-grid">
            <label>
              문서 제목
              <input
                className="text-input"
                value={doc.title}
                onChange={(e) => patchDoc({title: e.target.value})}
              />
            </label>
            <label>
              버전
              <input
                className="text-input"
                value={doc.version}
                onChange={(e) => patchDoc({version: e.target.value})}
              />
            </label>
            <label>
              장르
              <input
                className="text-input"
                value={doc.genre}
                placeholder="예: 3D 액션 RPG"
                onChange={(e) => patchDoc({genre: e.target.value})}
              />
            </label>
            <label>
              플랫폼
              <input
                className="text-input"
                value={doc.platform}
                placeholder="예: PC / Steam"
                onChange={(e) => patchDoc({platform: e.target.value})}
              />
            </label>
          </div>

          <div className="planning-brief-grid">
            <label>
              핵심 아이디어
              <textarea
                className="text-input"
                rows={3}
                value={doc.idea}
                placeholder="게임의 핵심 재미와 방향을 간단히 적어 주세요."
                onChange={(e) => patchDoc({idea: e.target.value})}
              />
            </label>
            <label>
              확정 사항 ([확정] 유지 대상)
              <textarea
                className="text-input"
                rows={3}
                value={doc.confirmed}
                placeholder="변경하면 안 되는 핵심 제약이나 확정 스펙을 적어 주세요."
                onChange={(e) => patchDoc({confirmed: e.target.value})}
              />
            </label>
          </div>

          <div className="planning-ai-bar">
            <select
              aria-label="제공자"
              className="select-control"
              value={provider}
              onChange={(e) => setProvider(e.target.value)}
            >
              <option value="ollama">로컬 Ollama</option>
              <option value="gemini">Gemini API</option>
            </select>
            <select
              aria-label="작성 모델"
              className="select-control"
              value={model}
              onChange={(e) => setModel(e.target.value)}
            >
              <option value="">
                {models.length ? '작성 모델 선택' : '사용 가능 모델 없음'}
              </option>
              {models.map((m) => (
                <option key={m} value={m}>
                  {m}
                </option>
              ))}
            </select>
            <span className="helper-text">{modelStatus}</span>
            <div className="planning-ai-actions">
              <button
                type="button"
                className="quiet-link"
                disabled={!!busy}
                onClick={() => setOutlineOpen((v) => !v)}
              >
                <FileText size={14} />
                목차 편집
              </button>
              <button
                type="button"
                className="btn-secondary"
                disabled={!!busy || !model}
                onClick={() => runGenerate('review')}
              >
                전체 검토
              </button>
              <button
                type="button"
                className="btn-primary"
                disabled={!!busy || !dirty}
                onClick={saveDoc}
              >
                <Save size={15} />
                리비전 저장
              </button>
            </div>
          </div>

          {outlineOpen && (
            <section className="conditions-band" style={{marginBottom: 20}}>
              <label className="field-group">
                <span>목차 (한 줄에 한 절 제목, 최대 32개)</span>
                <textarea
                  className="context-textarea"
                  style={{minHeight: 160}}
                  value={outlineText}
                  onChange={(e) => setOutlineText(e.target.value)}
                />
              </label>
              <div style={{marginTop: 12, display: 'flex', gap: 10}}>
                <button
                  type="button"
                  className="btn-primary"
                  disabled={!!busy}
                  onClick={applyOutline}
                >
                  목차 적용하기
                </button>
                <button
                  type="button"
                  className="quiet-link"
                  onClick={() => setOutlineOpen(false)}
                >
                  취소
                </button>
              </div>
            </section>
          )}

          <div className="planning-workspace">
            <aside className="planning-sections" aria-label="기획서 목차">
              {doc.sections.map((sec, idx) => (
                <button
                  key={sec.id}
                  type="button"
                  className={`history-item ${activeSecId === sec.id ? 'current' : ''}`}
                  onClick={() => setActiveSecId(sec.id)}
                >
                  <span className="tabular">{idx + 1}.</span>
                  <span>{sec.title}</span>
                </button>
              ))}
            </aside>

            <div className="planning-editor">
              {activeSection && (
                <>
                  <div className="planning-editor-head">
                    <h2>{activeSection.title}</h2>
                    <button
                      type="button"
                      className="btn-secondary"
                      disabled={!!busy || !model}
                      onClick={() => runGenerate('section')}
                    >
                      <Sparkles size={15} />이 절 AI 초안 작성
                    </button>
                  </div>
                  <textarea
                    className="context-textarea"
                    value={activeSection.body}
                    onChange={(e) => patchSectionBody(e.target.value)}
                    placeholder="이 절의 본문을 Markdown으로 작성하거나 '이 절 AI 초안 작성'을 눌러 시작하세요."
                  />
                </>
              )}

              {doc.review && (
                <section className="planning-review">
                  <h3>전체 일관성 검토 결과</h3>
                  <pre className="document-excerpt">{doc.review}</pre>
                </section>
              )}
            </div>
          </div>
        </>
      )}
    </section>
  );
}
