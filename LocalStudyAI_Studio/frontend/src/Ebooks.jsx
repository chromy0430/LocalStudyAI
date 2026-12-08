import React, {useEffect} from 'react';
import {
  Search,
  FileText,
  Check,
  Download,
  Plus,
  RefreshCw,
  Save,
  PenLine,
  LayoutTemplate,
  X,
} from 'lucide-react';
import {get} from './api.js';
import './ebooks.css';

const empty = {title: '', subtitle: '', author: '', editor: '', publisher: ''};
const fields = [
  ['title', '전자책 제목', 100],
  ['subtitle', '부제', 160],
  ['author', '저자 표기', 100],
  ['editor', '편집자 표기', 100],
  ['publisher', '발행처 표기', 100],
];
const pick = (book) =>
  Object.fromEntries(fields.map(([key]) => [key, book?.[key] || '']));

async function post(path, data = {}) {
  const response = await fetch(path, {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(data),
  });
  const result = await response.json();
  if (!response.ok) throw Error(result.error || '전자책 작업에 실패했습니다.');
  return result;
}

export function parsePages(text) {
  const result = new Set();
  for (const piece of text
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean)) {
    const match = /^(\d+)(?:\s*-\s*(\d+))?$/.exec(piece);
    if (!match) throw Error('PDF 쪽수는 1,3-5 형식으로 입력하세요.');
    const first = Number(match[1]);
    const last = Number(match[2] || match[1]);
    if (first < 1 || last < first || last - first > 120) {
      throw Error('PDF 쪽수 범위를 확인하세요.');
    }
    for (let i = first; i <= last; i++) result.add(i);
  }
  return [...result].sort((a, b) => a - b);
}

export default function Ebooks({
  state,
  setState,
  provider,
  setProvider,
  model,
  setModel,
  models,
  modelStatus,
}) {
  const {
    keyword = '',
    results = null,
    selections = {},
    projects = [],
    project = null,
    metadata = empty,
    chapters = [],
    chapterIndex = 0,
    tab = 'sources',
    busy = '',
    error = '',
    notice = '',
    instructions = '',
    chapterCount = 4,
    previewVersion = 0,
    engine = null,
  } = state;

  const patch = (values) => setState((previous) => ({...previous, ...values}));
  const chosen = chapters[chapterIndex];
  const id = project?.book_id;
  const coverChanged =
    !!id && JSON.stringify(pick(metadata)) !== JSON.stringify(pick(project.book));
  const manuscriptChanged =
    !!id && JSON.stringify(chapters) !== JSON.stringify(project.chapters);
  const dirty = coverChanged || manuscriptChanged;
  const newTitle = state.newTitle || '';
  const blankSearch = {keyword: '', results: null, selections: {}, newTitle: ''};

  function mayLeaveBook() {
    return (
      !dirty ||
      window.confirm('저장하지 않은 원고 또는 표지 변경 사항을 버리고 이동할까요?')
    );
  }

  function newBook() {
    if (mayLeaveBook()) {
      patch({
        ...blankSearch,
        project: null,
        metadata: empty,
        chapters: [],
        chapterIndex: 0,
        tab: 'sources',
        instructions: '',
        chapterCount: 4,
        notice: '',
        error: '',
        exportResult: null,
      });
    }
  }

  async function refresh() {
    const data = await get('/api/ebooks');
    patch({projects: data.projects, engine: data.engine});
  }

  useEffect(() => {
    refresh().catch((e) => patch({error: e.message}));
  }, []);

  async function perform(label, work) {
    patch({busy: label, error: '', notice: ''});
    try {
      await work();
    } catch (e) {
      patch({error: e.message});
    } finally {
      patch({busy: ''});
    }
  }

  function adopt(value) {
    patch({
      project: value,
      metadata: pick(value.book),
      chapters: value.chapters,
      chapterIndex: 0,
      notice: '',
      previewVersion: Date.now(),
    });
  }

  async function open(value) {
    if (!value) {
      newBook();
      return;
    }
    if (!mayLeaveBook()) return;
    await perform('전자책을 여는 중...', async () => {
      adopt(await get(`/api/ebooks/${value}`));
      patch({
        ...blankSearch,
        tab: 'cover',
        exportResult: null,
        instructions: '',
        chapterCount: 4,
      });
    });
  }

  async function search(offset = 0) {
    await perform('임베딩 자료를 검색하는 중...', async () => {
      const data = await get(
        `/api/ebooks/find?keyword=${encodeURIComponent(keyword)}&offset=${offset}`,
      );
      patch({results: data});
    });
  }

  function toggle(row) {
    const next = {...selections};
    if (next[row.file]) {
      delete next[row.file];
    } else {
      if (Object.keys(next).length >= 12) {
        patch({error: '자료는 최대 12개까지 선택할 수 있습니다.'});
        return;
      }
      next[row.file] = {
        file: row.file,
        pagesText: row.pages.slice(0, 12).join(','),
        pdf: row.file.toLowerCase().endsWith('.pdf'),
      };
    }
    patch({selections: next});
  }

  async function create() {
    if (!mayLeaveBook()) return;
    await perform('선택한 원문과 출처를 연결하는 중...', async () => {
      const value = await post('/api/ebooks', {
        keyword,
        metadata: {
          ...empty,
          title: newTitle.trim() || `${keyword.trim()} 전자책`,
        },
        selections: Object.values(selections).map((s) => ({
          file: s.file,
          ...(s.pdf ? {pages: parsePages(s.pagesText)} : {}),
        })),
      });
      adopt(value);
      patch({
        ...blankSearch,
        tab: 'manuscript',
        exportResult: null,
        instructions: '',
        chapterCount: 4,
        notice:
          '출처 연결을 마쳤습니다. 원문 모음 초안이나 AI 집필로 원고를 시작하세요.',
      });
      await refresh();
    });
  }

  async function save() {
    if (!id) throw Error('전자책을 먼저 만들거나 열어 주세요.');
    if (coverChanged) {
      const value = await post(`/api/ebooks/${id}/metadata`, metadata);
      patch({project: value, metadata: pick(value.book)});
    }
    if (manuscriptChanged) {
      const value = await post(`/api/ebooks/${id}/chapters`, {chapters});
      patch({project: value, chapters: value.chapters});
    }
  }

  async function generate(method) {
    await perform(
      method === 'ai'
        ? '선택한 자료를 바탕으로 원고를 집필하는 중...'
        : '원문 모음 초안을 구성하는 중...',
      async () => {
        await save();
        adopt(
          await post(`/api/ebooks/${id}/generate`, {
            method,
            provider,
            model,
            count: chapterCount,
            instructions,
          }),
        );
        patch({
          notice: '원고를 생성했습니다. 내용을 다듬은 뒤 PDF로 조판하세요.',
        });
      },
    );
  }

  function editChapter(key, value) {
    const next = chapters.map((ch, i) =>
      i === chapterIndex
        ? {
            ...ch,
            [key]: value,
            ...(key === 'title'
              ? {body: ch.body.replace(/^# .*?(\r?\n|$)/, `# ${value}\n`)}
              : {}),
          }
        : ch,
    );
    patch({chapters: next});
  }

  async function exportPdf() {
    await perform('원고 저장 및 PDF 조판·검사를 진행하는 중...', async () => {
      await save();
      const result = await post(`/api/ebooks/${id}/export`);
      patch({exportResult: result});
      if (!result.quality_pass) {
        patch({
          error:
            'PDF 품질 검사에서 수정할 항목이 발견되었습니다. 검사 결과를 확인해 주세요.',
        });
        return;
      }
      patch({
        project: await get(`/api/ebooks/${id}`),
        previewVersion: Date.now(),
        notice: 'PDF 조판을 완료했습니다. 표지와 다운로드 본문을 확인하세요.',
      });
      await refresh();
    });
  }

  return (
    <section className="ebook-workspace">
      <header className="page-header">
        <div>
          <h1>검증된 출처로 전자책 엮기</h1>
          <p>
            임베딩된 자료에서 주제를 골라 출처가 명시된 원고와 출판용 PDF로
            완성합니다.
          </p>
        </div>
      </header>

      <div className="ebook-project-bar">
        <label htmlFor="ebook-project">저장된 전자책</label>
        <select
          id="ebook-project"
          disabled={!!busy}
          value={id || ''}
          onChange={(e) => open(e.target.value)}
        >
          <option value="">새 전자책을 만들거나 저장된 책을 선택하세요</option>
          {projects.map((p) => (
            <option key={p.book_id} value={p.book_id}>
              {p.title} ({p.chapters}장)
            </option>
          ))}
        </select>
        <button
          type="button"
          className="quiet-link"
          disabled={!!busy}
          onClick={() => perform('목록을 새로고침하는 중...', refresh)}
        >
          <RefreshCw size={15} />
          새로고침
        </button>
        <button
          type="button"
          className="quiet-link"
          disabled={!!busy}
          onClick={newBook}
        >
          <Plus size={15} />새 책 시작
        </button>
      </div>

      <nav className="ebook-tabs" aria-label="전자책 제작 단계">
        {[
          ['sources', '1. 출처 선택', Search],
          ['manuscript', '2. 원고 집필', PenLine],
          ['cover', '3. 표지 및 PDF', LayoutTemplate],
        ].map(([key, label, Icon]) => (
          <button
            key={key}
            type="button"
            className={tab === key ? 'active' : ''}
            aria-current={tab === key ? 'step' : undefined}
            onClick={() => patch({tab: key})}
          >
            <Icon size={15} />
            {label}
          </button>
        ))}
      </nav>

      {busy && (
        <p className="ebook-status" role="status">
          {busy}
        </p>
      )}
      {error && (
        <p className="error-message" role="alert">
          {error}
        </p>
      )}
      {notice && (
        <p className="ebook-notice" role="status">
          <Check size={15} />
          {notice}
        </p>
      )}

      {tab === 'sources' && (
        <>
          <form
            className="ebook-search"
            onSubmit={(e) => {
              e.preventDefault();
              search();
            }}
          >
            <label htmlFor="ebook-keyword">주제 키워드로 출처 찾기</label>
            <div className="ebook-search-row">
              <input
                id="ebook-keyword"
                maxLength={200}
                disabled={!!busy}
                value={keyword}
                onChange={(e) =>
                  patch({
                    keyword: e.target.value,
                    results: null,
                    selections: {},
                  })
                }
                placeholder="예: 셰이더, 낚시 시스템, 전투 AI"
              />
              <button
                type="submit"
                className="btn-primary"
                disabled={!!busy || !keyword.trim()}
              >
                <Search size={15} />
                자료 검색
              </button>
            </div>
            <p>
              기존 임베딩 인덱스의 파일명과 본문만 조회하며 원본 파일은 변경하지
              않습니다.
            </p>
          </form>

          <div className="ebook-source-layout">
            <div>
              <h2>
                검색된 자료
                {results && (
                  <span>{results.total_files.toLocaleString()}개</span>
                )}
              </h2>

              {results?.sources.map((row) => (
                <div
                  className={`ebook-source ${selections[row.file] ? 'selected' : ''}`}
                  key={row.file}
                >
                  <label>
                    <input
                      type="checkbox"
                      disabled={!!busy}
                      checked={!!selections[row.file]}
                      onChange={() => toggle(row)}
                    />
                    <span>
                      <strong>{row.file.split('/').pop()}</strong>
                      <small>{row.file}</small>
                      <em>
                        일치 구간 {row.matched_records}개
                        {row.pages.length
                          ? ` · PDF ${row.pages.length}쪽 포함`
                          : ''}
                      </em>
                    </span>
                  </label>

                  {selections[row.file]?.pdf && (
                    <label className="ebook-pages">
                      포함할 PDF 쪽수
                      <input
                        value={selections[row.file].pagesText}
                        disabled={!!busy}
                        onChange={(e) =>
                          patch({
                            selections: {
                              ...selections,
                              [row.file]: {
                                ...selections[row.file],
                                pagesText: e.target.value,
                              },
                            },
                          })
                        }
                      />
                      <small>쉼표 또는 하이픈 범위로 입력 (예: 1,3-5)</small>
                    </label>
                  )}
                </div>
              ))}

              {results?.sources.length === 0 && (
                <p className="ebook-empty">
                  일치하는 자료가 없습니다. 다른 주제어로 검색해 보세요.
                </p>
              )}
              {!results && (
                <p className="ebook-empty">
                  주제 키워드를 검색하면 책에 묶을 수 있는 자료 목록이
                  표시됩니다.
                </p>
              )}

              {results && (
                <div className="ebook-result-pages">
                  <button
                    type="button"
                    className="quiet-link"
                    disabled={!!busy || results.offset === 0}
                    onClick={() => search(Math.max(0, results.offset - 10))}
                  >
                    이전 목록
                  </button>
                  <span>
                    {results.sources.length
                      ? `${results.offset + 1}~${results.offset + results.sources.length}`
                      : '0'}
                  </span>
                  <button
                    type="button"
                    className="quiet-link"
                    disabled={!!busy || results.next_offset === null}
                    onClick={() => search(results.next_offset)}
                  >
                    다음 목록
                  </button>
                </div>
              )}
            </div>

            <aside className="ebook-selection">
              <h2>
                선택한 출처 <span>{Object.keys(selections).length}개</span>
              </h2>
              {Object.values(selections).map((s) => (
                <div className="ebook-selection-item" key={s.file}>
                  <FileText size={14} />
                  <span>{s.file.split('/').pop()}</span>
                  <button
                    type="button"
                    aria-label={`${s.file.split('/').pop()} 선택 해제`}
                    onClick={() => {
                      const next = {...selections};
                      delete next[s.file];
                      patch({selections: next});
                    }}
                    disabled={!!busy}
                  >
                    <X size={14} />
                  </button>
                </div>
              ))}

              <label htmlFor="ebook-new-title">새 전자책 제목</label>
              <input
                id="ebook-new-title"
                maxLength={100}
                disabled={!!busy}
                value={newTitle}
                onChange={(e) => patch({newTitle: e.target.value})}
                placeholder={
                  keyword.trim()
                    ? `${keyword.trim()} 전자책`
                    : '제목을 입력하세요'
                }
              />
              <p className="helper-text">
                최대 12개 자료, PDF 합계 120쪽까지 연결할 수 있습니다.
              </p>
              <button
                type="button"
                className="btn-primary btn-full"
                disabled={
                  !!busy ||
                  !Object.keys(selections).length ||
                  !keyword.trim() ||
                  engine?.available === false
                }
                onClick={create}
              >
                선택한 출처로 전자책 생성
              </button>
            </aside>
          </div>
        </>
      )}

      {tab === 'manuscript' &&
        (id ? (
          <>
            <div className="ebook-drafting">
              <div className="ebook-drafting-header">
                <div>
                  <h2>초안 구성하기</h2>
                  <p>
                    연결된 출처 {project.sources.sources.length}개만 근거로
                    사용합니다.
                  </p>
                </div>
                <button
                  type="button"
                  className="quiet-link"
                  disabled={!!busy}
                  onClick={() => generate('excerpt')}
                >
                  원문 발췌 초안 먼저 채우기
                </button>
              </div>

              <div className="ebook-models">
                <label>
                  모델 제공자
                  <select
                    value={provider}
                    onChange={(e) => setProvider(e.target.value)}
                  >
                    <option value="ollama">로컬 Ollama</option>
                    <option value="gemini">Gemini API</option>
                  </select>
                </label>

                <label>
                  집필 모델
                  <select
                    value={model}
                    onChange={(e) => setModel(e.target.value)}
                  >
                    <option value="">집필 모델을 선택하세요</option>
                    {models.map((n) => (
                      <option key={n} value={n}>
                        {n}
                      </option>
                    ))}
                  </select>
                  <span className="helper-text">{modelStatus}</span>
                </label>

                <label>
                  장 수
                  <input
                    aria-label="전자책 장 수"
                    type="number"
                    min={1}
                    max={8}
                    value={chapterCount}
                    onChange={(e) =>
                      patch({chapterCount: Number(e.target.value)})
                    }
                  />
                </label>
              </div>

              <label htmlFor="ebook-request">집필 방향 지시</label>
              <textarea
                id="ebook-request"
                maxLength={3000}
                value={instructions}
                onChange={(e) => patch({instructions: e.target.value})}
                placeholder="예: 입문자도 따라올 수 있도록 핵심 구조와 코드 흐름 위주로 정리해 주세요."
              />

              <div className="ebook-ai-action">
                <p>
                  {provider === 'gemini'
                    ? '선택한 원문 발췌와 집필 지시문이 Gemini API로 전송됩니다.'
                    : '로컬 Ollama 모델이 선택한 원문 발췌만 바탕으로 집필합니다.'}
                </p>
                <button
                  type="button"
                  className="btn-primary"
                  disabled={!!busy || !model}
                  onClick={() => generate('ai')}
                >
                  선택 출처로 AI 집필
                </button>
              </div>
            </div>

            {chapters.length > 0 && (
              <div className="ebook-editor">
                <div className="ebook-editor-top">
                  <label>
                    편집할 장 선택
                    <select
                      value={String(chapterIndex)}
                      onChange={(e) =>
                        patch({chapterIndex: Number(e.target.value)})
                      }
                    >
                      {chapters.map((ch, i) => (
                        <option key={i} value={String(i)}>
                          {i + 1}. {ch.title}
                        </option>
                      ))}
                    </select>
                  </label>

                  <button
                    type="button"
                    className="btn-secondary"
                    disabled={!!busy || !dirty}
                    onClick={() =>
                      perform('원고를 저장하는 중...', async () => {
                        await save();
                        patch({notice: '원고와 표지 정보를 저장했습니다.'});
                      })
                    }
                  >
                    <Save size={15} />
                    변경 사항 저장
                  </button>
                </div>

                <label>
                  장 제목
                  <input
                    maxLength={80}
                    value={chosen?.title || ''}
                    disabled={!!busy}
                    onChange={(e) => editChapter('title', e.target.value)}
                  />
                </label>

                <label>
                  장 요약
                  <textarea
                    maxLength={180}
                    value={chosen?.summary || ''}
                    disabled={!!busy}
                    onChange={(e) => editChapter('summary', e.target.value)}
                  />
                </label>

                <label>
                  본문 원고 (Markdown)
                  <textarea
                    className="ebook-body"
                    value={chosen?.body || ''}
                    disabled={!!busy}
                    maxLength={30000}
                    onChange={(e) => editChapter('body', e.target.value)}
                  />
                </label>

                <p className="helper-text">
                  각 장은 # 제목으로 시작하며 [S1, PDF 3쪽] 또는 [S2, 10~20행]
                  형식으로 출처를 인용해야 합니다.
                </p>

                <div className="ebook-evidence">
                  <h3>연결된 출처 기호</h3>
                  {project.sources.sources.map((s) => (
                    <p key={s.source_id}>
                      <strong>{s.source_id}</strong>
                      {s.file}
                      {s.pages.length ? ` · PDF ${s.pages.join(', ')}쪽` : ''}
                    </p>
                  ))}
                </div>
              </div>
            )}
          </>
        ) : (
          <p className="ebook-empty">
            먼저 출처를 선택해 새 전자책을 만들거나 저장된 전자책을 열어 주세요.
          </p>
        ))}

      {tab === 'cover' &&
        (id ? (
          <div className="ebook-publishing">
            <div className="ebook-credits">
              <h2>표지 및 판권 정보</h2>
              <p>
                입력한 항목만 표지와 판권면에 인쇄하며 비워 둔 칸은 생략합니다.
              </p>

              {fields.map(([key, label, max]) => (
                <label key={key} htmlFor={`ebook-${key}`}>
                  <span>
                    {label}
                    {key !== 'title' && <span>(선택)</span>}
                  </span>
                  <input
                    id={`ebook-${key}`}
                    maxLength={max}
                    disabled={!!busy}
                    value={metadata[key]}
                    onChange={(e) =>
                      patch({metadata: {...metadata, [key]: e.target.value}})
                    }
                    placeholder={
                      key === 'title'
                        ? '전자책 제목을 입력하세요'
                        : key === 'author'
                          ? '예: 홍길동 지음'
                          : '비워 두면 표기하지 않습니다'
                    }
                  />
                </label>
              ))}

              <div className="ebook-credit-actions">
                <button
                  type="button"
                  className="btn-primary"
                  disabled={!!busy || !chapters.length}
                  onClick={exportPdf}
                >
                  PDF 조판 및 내보내기
                </button>
                <button
                  type="button"
                  className="quiet-link"
                  disabled={!!busy || !coverChanged}
                  onClick={() =>
                    perform('표지 정보를 저장하는 중...', async () => {
                      const value = await post(
                        `/api/ebooks/${id}/metadata`,
                        metadata,
                      );
                      patch({
                        project: value,
                        metadata: pick(value.book),
                        notice:
                          '표지 정보를 저장했습니다. PDF를 다시 조판하면 반영됩니다.',
                      });
                    })
                  }
                >
                  <Save size={15} />
                  표지 정보만 저장
                </button>
              </div>

              {chapters.length === 0 && (
                <p className="helper-text">
                  2단계 원고 집필에서 본문을 먼저 작성한 뒤 PDF를 조판할 수
                  있습니다.
                </p>
              )}

              <div className="ebook-downloads">
                {project.pdf_ready && !dirty && (
                  <a
                    className="preview-link"
                    href={`/api/ebooks/${id}/download`}
                  >
                    <Download size={15} />
                    완성된 PDF 다운로드
                  </a>
                )}
                {chapters.length > 0 && (
                  <a
                    className="quiet-link"
                    href={`/api/ebooks/${id}/download?format=markdown`}
                  >
                    <Download size={14} />
                    원고 Markdown 다운로드
                  </a>
                )}
                {state.exportResult?.quality_pass === false && (
                  <a
                    className="quiet-link"
                    href={`/api/ebooks/${id}/download?format=report`}
                  >
                    품질 검사 리포트 보기
                  </a>
                )}
              </div>
            </div>

            <div className="ebook-cover-area">
              <h2>
                {project.pdf_ready && !dirty
                  ? '생성된 PDF 첫 페이지'
                  : '표지 구성 미리보기'}
              </h2>
              {project.pdf_ready && !dirty ? (
                <img
                  className="ebook-rendered-cover"
                  alt="생성된 전자책 PDF 첫 페이지"
                  src={`/api/ebooks/${id}/cover?v=${previewVersion}`}
                />
              ) : (
                <div className="ebook-cover-mock" aria-label="표지 미리보기">
                  <div>
                    <small>{metadata.publisher.trim() || 'LocalStudyAI'}</small>
                    <h3>{metadata.title || '전자책 제목'}</h3>
                  </div>
                  <section>
                    {metadata.subtitle.trim() && (
                      <strong>{metadata.subtitle}</strong>
                    )}
                    {metadata.author.trim() && <p>{metadata.author}</p>}
                    {metadata.editor.trim() && <p>{metadata.editor}</p>}
                    {metadata.publisher.trim() && (
                      <small>{metadata.publisher}</small>
                    )}
                  </section>
                </div>
              )}
              <p className="helper-text" style={{marginTop: 10}}>
                {dirty
                  ? '수정한 표지나 원고는 PDF 조판을 다시 실행하면 반영됩니다.'
                  : '내보낸 PDF 본문과 인용 표기도 함께 확인해 주세요.'}
              </p>
            </div>
          </div>
        ) : (
          <p className="ebook-empty">
            전자책을 먼저 선택하거나 새로 생성하면 표지와 PDF 출력을 설정할 수
            있습니다.
          </p>
        ))}
    </section>
  );
}
