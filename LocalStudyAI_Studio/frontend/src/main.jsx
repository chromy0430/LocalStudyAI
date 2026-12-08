import React, {useState, useEffect, useRef} from 'react';
import {createRoot} from 'react-dom/client';
import {
  BookOpen,
  Plus,
  MessageSquare,
  Library as LibraryIcon,
  Layers,
  FileText,
  Braces,
  FolderOpen,
  Settings2,
  SlidersHorizontal,
  Menu,
  Download,
  PanelRightOpen,
  PanelRightClose,
  Paperclip,
  ArrowUp,
  ArrowUpRight,
  Sun,
  Moon,
  Trash2,
  Lock,
  LogOut,
  X,
  Info,
  Square,
} from 'lucide-react';
import {
  STORAGE_KEY,
  browserStorage,
  initialPreferences,
  readPreferences,
  savePreferences,
  readWorkbench,
  saveWorkbench,
  loadConversations,
  saveConversations,
} from './preferences.js';
import {get, chat} from './api.js';
import {SourcePanel, CodeExample, RichText, sourceLabel} from './Content.jsx';
import Library from './Library.jsx';
import ContextEditor from './ContextEditor.jsx';
import example from './example.json';
import './style.css';
import './app.css';

const Ebooks = React.lazy(() => import('./Ebooks.jsx'));
const Indexing = React.lazy(() => import('./Indexing.jsx'));
const Planning = React.lazy(() => import('./Planning.jsx'));
const Settings = React.lazy(() => import('./Settings.jsx'));

const sample = {
  ...example.sources[0],
  kind_group: 'code',
  text: example.sources[0].code,
};

const exampleChat = {
  id: 'example',
  title: '도구 슬롯 조회 구조 (예시)',
  example: true,
  turns: [
    {
      id: 'example-1',
      question: '슬롯 타입에 맞는 장착 도구는 어떻게 찾고 있어?',
      answer: '',
      sources: [sample],
      error: '',
      example: true,
    },
  ],
};

const nav = [
  ['chat', '자료 질문', MessageSquare],
  ['library', '자료실', LibraryIcon],
  ['embedding', '임베딩', Layers],
  ['planning', '기획서', FileText],
  ['ebooks', '전자책', BookOpen],
  ['experts', '전문가 자료', Braces],
  ['settings', '설정', Settings2],
];

const SEARCH_LABELS = {
  hybrid: '하이브리드',
  semantic: '의미 검색',
  keyword: '키워드',
};

function App() {
  const storage = browserStorage();
  const [initial] = useState(() =>
    initialPreferences(storage, new URL(location.href)),
  );
  const [initialWb] = useState(() => readWorkbench(storage));

  const [authState, setAuthState] = useState({
    checked: false,
    authEnabled: false,
    authenticated: true,
  });
  const [loginToken, setLoginToken] = useState('');
  const [loginBusy, setLoginBusy] = useState(false);
  const [loginError, setLoginError] = useState('');

  const [mode, setMode] = useState(initial.mode);
  const [page, setPage] = useState('chat');
  const [sideOpen, setSideOpen] = useState(false);
  const [sourcesOpen, setSourcesOpen] = useState(() => innerWidth > 980);
  const [settings, setSettings] = useState(false);

  const [conversations, setConversations] = useState(() => {
    const saved = loadConversations(storage);
    return [exampleChat, ...saved];
  });
  const [active, setActive] = useState(() => {
    const saved = loadConversations(storage);
    return saved.length ? saved[saved.length - 1].id : 'example';
  });
  const [activeTurnId, setActiveTurnId] = useState(null);
  const [historyFilter, setHistoryFilter] = useState('');
  const [question, setQuestion] = useState('');
  const [selected, setSelected] = useState(() => {
    const saved = loadConversations(storage);
    if (saved.length) {
      const lastTurn = saved[saved.length - 1].turns.at(-1);
      return lastTurn?.sources?.[0] || null;
    }
    return sample;
  });
  const [sourceFilter, setSourceFilter] = useState('');

  const [config, setConfig] = useState({experts: []});
  const [expert, setExpert] = useState('');
  const [provider, setProvider] = useState(initialWb.provider);
  const [model, setModel] = useState(initialWb.model);
  const [models, setModels] = useState([]);
  const [modelStatus, setModelStatus] = useState('모델 목록을 확인하는 중...');

  const [types, setTypes] = useState(['pdf', 'video', 'code', 'document']);
  const [count, setCount] = useState(initialWb.count);
  const [generate, setGenerate] = useState(initialWb.generate);
  const [review, setReview] = useState(false);
  const [searchMode, setSearchMode] = useState(initialWb.searchMode);
  const [source, setSource] = useState('');
  const [attachment, setAttachment] = useState(null);

  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState('');
  const [toast, setToast] = useState('');
  const [modelRefresh, setModelRefresh] = useState(0);
  const [extraContext, setExtraContext] = useState('');
  const [ebookState, setEbookState] = useState({});

  const input = useRef();
  const fileInput = useRef();
  const controller = useRef();
  const scrollArea = useRef();
  const wantedModel = useRef(initialWb.model);

  const current = conversations.find((c) => c.id === active);
  const turns = current?.turns || [];
  const inspectedTurn =
    turns.find((t) => t.id === activeTurnId) || turns.at(-1) || null;
  const results = inspectedTurn?.sources || [];

  useEffect(() => {
    get('/api/auth/status')
      .then((res) =>
        setAuthState({
          checked: true,
          authEnabled: !!res.auth_enabled,
          authenticated: !!res.authenticated,
        }),
      )
      .catch(() =>
        setAuthState({checked: true, authEnabled: false, authenticated: true}),
      );
  }, []);

  useEffect(() => {
    if (!authState.checked || !authState.authenticated) return;
    get('/api/bootstrap')
      .then((data) => {
        setConfig(data);
        setExpert((cur) => cur || data.experts[0]?.value || '');
      })
      .catch(() =>
        setToast('앱 서버에 연결할 수 없습니다. 실행 상태를 확인해 주세요.'),
      );
  }, [authState.checked, authState.authenticated]);

  useEffect(() => {
    if (!authState.checked || !authState.authenticated) return;
    const abort = new AbortController();
    setModels([]);
    setModelStatus('사용 가능한 모델을 조회하는 중...');
    get(
      `/api/models?provider=${provider}${modelRefresh ? '&refresh=1' : ''}`,
      abort.signal,
    )
      .then((data) => {
        setModels(data.models);
        const preferred = wantedModel.current;
        if (preferred && data.models.includes(preferred)) {
          setModel(preferred);
        } else {
          setModel((cur) => (data.models.includes(cur) ? cur : ''));
        }
        setModelStatus(
          data.error ||
            (data.models.length
              ? `사용 가능 모델 ${data.models.length}개 확인됨`
              : '사용 가능한 모델 없음'),
        );
      })
      .catch((e) => {
        if (e.name !== 'AbortError') {
          setModelStatus('모델 목록을 불러오지 못했습니다.');
        }
      });
    return () => abort.abort();
  }, [provider, modelRefresh, authState.checked, authState.authenticated]);

  useEffect(() => {
    document.documentElement.dataset.mode = mode;
    const metaTheme = document.querySelector('meta[name="theme-color"]');
    if (metaTheme) {
      metaTheme.setAttribute('content', mode === 'dark' ? '#090e1a' : '#f3f5f9');
    }
    savePreferences(storage, {theme: 'studio', mode});
  }, [mode]);

  useEffect(() => {
    wantedModel.current = model;
    saveWorkbench(storage, {provider, model, searchMode, generate, count});
  }, [provider, model, searchMode, generate, count]);

  useEffect(() => {
    saveConversations(storage, conversations);
  }, [conversations]);

  useEffect(() => {
    const sync = (e) => {
      if (e.key === STORAGE_KEY) {
        const pref = readPreferences(storage);
        setMode(pref.mode);
      }
    };
    const escape = (e) => {
      if (e.key === 'Escape' && !e.defaultPrevented) {
        setSideOpen(false);
        setSettings(false);
        if (innerWidth <= 980) setSourcesOpen(false);
      }
    };
    const media = matchMedia('(max-width: 980px)');
    const resize = () => {
      if (media.matches) setSourcesOpen(false);
    };
    window.addEventListener('storage', sync);
    window.addEventListener('keydown', escape);
    media.addEventListener('change', resize);
    return () => {
      window.removeEventListener('storage', sync);
      window.removeEventListener('keydown', escape);
      media.removeEventListener('change', resize);
    };
  }, []);

  useEffect(() => {
    if (!toast) return;
    const id = setTimeout(() => setToast(''), 5000);
    return () => clearTimeout(id);
  }, [toast]);

  async function handleLogin(e) {
    e.preventDefault();
    if (!loginToken.trim() || loginBusy) return;
    setLoginBusy(true);
    setLoginError('');
    try {
      const res = await fetch('/api/auth/login', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({token: loginToken}),
      });
      const result = await res.json();
      if (!res.ok) throw Error(result.error || '로그인에 실패했습니다.');
      setLoginToken('');
      setAuthState({checked: true, authEnabled: true, authenticated: true});
    } catch (err) {
      setLoginError(err.message);
    } finally {
      setLoginBusy(false);
    }
  }

  async function handleLogout() {
    await fetch('/api/auth/logout', {method: 'POST'}).catch(() => {});
    setAuthState({checked: true, authEnabled: true, authenticated: false});
  }

  function navigate(value) {
    setPage(value);
    setSideOpen(false);
    setSettings(false);
  }

  function newChat() {
    navigate('chat');
    setActive(null);
    setActiveTurnId(null);
    setQuestion('');
    setSource('');
    setSelected(null);
    setTimeout(() => input.current?.focus(), 0);
  }

  function selectChat(c) {
    navigate('chat');
    setActive(c.id);
    const lastTurn = c.turns?.at(-1) || null;
    setActiveTurnId(lastTurn?.id || null);
    setSelected(lastTurn?.sources?.[0] || null);
    setSourceFilter('');
  }

  function deleteChat(e, id) {
    e.stopPropagation();
    setConversations((all) => all.filter((c) => c.id !== id));
    if (active === id) {
      setActive('example');
      setActiveTurnId('example-1');
      setSelected(sample);
    }
  }

  function showSource(turnId, s) {
    setActiveTurnId(turnId);
    setSelected(s);
    setSourceFilter('');
    setSourcesOpen(true);
  }

  function updateTurn(chatId, turnId, patch) {
    setConversations((all) =>
      all.map((c) =>
        c.id !== chatId
          ? c
          : {
              ...c,
              updatedAt: Date.now(),
              turns: c.turns.map((t) =>
                t.id === turnId ? {...t, ...patch} : t,
              ),
            },
      ),
    );
  }

  async function submit(event) {
    event.preventDefault();
    const text = question.trim();
    if (!text || busy) return;

    const turnId = crypto.randomUUID();
    const newTurn = {
      id: turnId,
      question: text,
      answer: '',
      sources: [],
      error: '',
      modelLabel: generate && model ? model : '',
    };

    const appendToCurrent = current && !current.example;
    const chatId = appendToCurrent ? current.id : crypto.randomUUID();
    const priorHistory = appendToCurrent
      ? current.turns
          .filter((t) => t.question && t.answer && !t.error)
          .slice(-6)
          .flatMap((t) => [
            {role: 'user', content: t.question},
            {role: 'assistant', content: t.answer},
          ])
      : [];

    if (appendToCurrent) {
      setConversations((all) =>
        all.map((c) =>
          c.id === chatId
            ? {...c, updatedAt: Date.now(), turns: [...c.turns, newTurn]}
            : c,
        ),
      );
    } else {
      const created = {
        id: chatId,
        title: text,
        example: false,
        updatedAt: Date.now(),
        turns: [newTurn],
      };
      setConversations((all) => [...all, created]);
      setActive(chatId);
    }

    setActiveTurnId(turnId);
    setQuestion('');
    setBusy(true);
    setStatus('저장된 인덱스를 검색하고 있습니다...');
    setSelected(null);
    setSourceFilter('');

    controller.current = new AbortController();
    let answer = '';
    try {
      await chat(
        {
          question: text,
          types,
          count,
          provider,
          model,
          expert,
          generate: generate && !!model,
          review,
          source,
          search_mode: searchMode,
          history: priorHistory,
          attachment: [extraContext, attachment?.text || '']
            .filter(Boolean)
            .join('\n\n')
            .slice(0, 16000),
        },
        (ev) => {
          if (ev.type === 'status') setStatus(ev.message);
          if (ev.type === 'sources') {
            updateTurn(chatId, turnId, {sources: ev.sources});
            setSelected(ev.sources[0] || null);
            if (innerWidth > 980) setSourcesOpen(true);
            setStatus(
              generate && model
                ? '모델이 근거 기반 답변을 작성하고 있습니다...'
                : '검색 근거를 정리하고 있습니다...',
            );
          }
          if (ev.type === 'delta') {
            answer += ev.text;
            updateTurn(chatId, turnId, {answer});
          }
          if (ev.type === 'error') {
            updateTurn(chatId, turnId, {error: ev.message});
          }
        },
        controller.current.signal,
      );
    } catch (e) {
      updateTurn(chatId, turnId, {
        error: e.name === 'AbortError' ? '요청을 중지했습니다.' : e.message,
      });
    } finally {
      setBusy(false);
      setStatus('');
    }
  }

  async function attach(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    const text = await file.text();
    e.target.value = '';
    if (file.size > 100000 || text.length > 16000) {
      setToast('100KB 및 16,000자 이하 텍스트를 첨부해 주세요.');
      return;
    }
    setAttachment({name: file.name, text});
    setToast('이번 질문에 참고할 텍스트 파일을 첨부했습니다.');
  }

  function download() {
    if (!current) return;
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(current, null, 2)], {type: 'application/json'}),
    );
    const a = document.createElement('a');
    a.href = url;
    a.download = 'localstudyai-chat.json';
    a.click();
    URL.revokeObjectURL(url);
  }

  if (authState.checked && authState.authEnabled && !authState.authenticated) {
    return (
      <div className="login-gate">
        <form className="login-panel" onSubmit={handleLogin}>
          <div className="brand-wordmark">
            LocalStudyAI <span>Studio</span>
          </div>
          <h1>접속 비밀번호 확인</h1>
          <p className="helper-text">
            개인 자료 보호를 위해 설정된 접속 비밀번호를 입력해 주세요.
          </p>
          <label className="sr-only" htmlFor="studio-auth-token">
            접속 비밀번호
          </label>
          <input
            id="studio-auth-token"
            type="password"
            className="text-input"
            value={loginToken}
            onChange={(e) => setLoginToken(e.target.value)}
            placeholder="접속 비밀번호 입력"
            autoFocus
          />
          {loginError && (
            <p role="alert" className="error-message">
              {loginError}
            </p>
          )}
          <button
            type="submit"
            className="btn-primary btn-full"
            disabled={loginBusy || !loginToken.trim()}
          >
            <Lock size={15} />
            {loginBusy ? '확인 중...' : '작업공간 열기'}
          </button>
        </form>
      </div>
    );
  }

  const showSessionRail = page === 'chat' || sideOpen;
  const visibleHistory = [...conversations]
    .reverse()
    .filter(
      (c) =>
        !historyFilter.trim() ||
        c.title.toLowerCase().includes(historyFilter.trim().toLowerCase()),
    );

  return (
    <div className={`studio-shell ${sideOpen ? 'nav-open' : ''}`}>
      <a className="skip-link" href="#main-content">
        본문으로 바로 이동
      </a>

      {/* Single-Line Compact Desktop Masthead */}
      <header className="masthead">
        <div className="masthead-left">
          <button
            type="button"
            className="icon-btn mobile-menu-btn"
            aria-label="메뉴 열기"
            onClick={() => setSideOpen(true)}
          >
            <Menu size={20} />
          </button>
          <a
            href="#chat"
            className="brand-wordmark"
            onClick={(e) => {
              e.preventDefault();
              navigate('chat');
            }}
          >
            LocalStudyAI <span>Studio</span>
          </a>
        </div>

        <nav className="primary-nav" aria-label="주 메뉴">
          {nav.map(([id, label]) => (
            <button
              key={id}
              type="button"
              className={`nav-link ${page === id ? 'active' : ''}`}
              aria-current={page === id ? 'page' : undefined}
              onClick={() => navigate(id)}
            >
              <span>{label}</span>
            </button>
          ))}
        </nav>

        <div className="masthead-right">
          {page === 'chat' && (
            <button
              type="button"
              className={`quiet-link inspector-toggle ${sourcesOpen ? 'active' : ''}`}
              aria-label={sourcesOpen ? '참고 자료 닫기' : '참고 자료 열기'}
              onClick={() => setSourcesOpen(!sourcesOpen)}
            >
              {sourcesOpen ? (
                <PanelRightClose size={16} />
              ) : (
                <PanelRightOpen size={16} />
              )}
              <span className="tabular">
                <span className="inspector-toggle-text">참고 자료 </span>
                {results.length}
              </span>
            </button>
          )}

          {authState.authEnabled && (
            <button
              type="button"
              className="icon-btn"
              aria-label="로그아웃"
              onClick={handleLogout}
            >
              <LogOut size={16} />
            </button>
          )}

          <div
            className="segmented mode-toggle"
            role="radiogroup"
            aria-label="화면 밝기 모드"
          >
            <label
              className={mode === 'light' ? 'selected' : ''}
              aria-label="밝게"
            >
              <input
                type="radio"
                name="studio-mode"
                value="light"
                checked={mode === 'light'}
                onChange={() => setMode('light')}
              />
              <Sun size={14} />
              <span>밝게</span>
            </label>
            <label
              className={mode === 'dark' ? 'selected' : ''}
              aria-label="어둡게"
            >
              <input
                type="radio"
                name="studio-mode"
                value="dark"
                checked={mode === 'dark'}
                onChange={() => setMode('dark')}
              />
              <Moon size={14} />
              <span>어둡게</span>
            </label>
          </div>
        </div>
      </header>

      <div className="workspace-stage">
        {sideOpen && (
          <button
            type="button"
            className="mobile-scrim"
            aria-label="메뉴 닫기"
            onClick={() => setSideOpen(false)}
          />
        )}

        {showSessionRail && (
          <aside className="session-rail" aria-label="질문 목록 및 탐색">
            <nav className="drawer-nav" aria-label="모바일 메뉴">
              {nav.map(([id, label, Icon]) => (
                <button
                  key={id}
                  type="button"
                  className={page === id ? 'active' : ''}
                  onClick={() => navigate(id)}
                >
                  <Icon size={17} />
                  <span>{label}</span>
                </button>
              ))}
            </nav>

            <div className="rail-new-action">
              <button
                type="button"
                className="btn-primary btn-full"
                onClick={newChat}
              >
                <Plus size={16} />새 질문 시작
              </button>
            </div>

            <div className="rail-heading">
              <span>최근 대화</span>
              <span className="tabular">{conversations.length - 1}</span>
            </div>

            {conversations.length > 3 && (
              <>
                <label className="sr-only" htmlFor="history-filter">
                  저장된 대화 찾기
                </label>
                <input
                  id="history-filter"
                  className="history-filter"
                  placeholder="대화 제목으로 찾기"
                  value={historyFilter}
                  onChange={(e) => setHistoryFilter(e.target.value)}
                />
              </>
            )}

            <div className="history-list">
              {visibleHistory.map((c) => (
                <div className="history-row" key={c.id}>
                  <button
                    type="button"
                    className={`history-item ${active === c.id ? 'current' : ''}`}
                    onClick={() => selectChat(c)}
                  >
                    <MessageSquare size={14} />
                    <span>{c.title}</span>
                  </button>
                  {!c.example && (
                    <button
                      type="button"
                      className="icon-btn history-delete"
                      aria-label={`${c.title} 대화 삭제`}
                      onClick={(e) => deleteChat(e, c.id)}
                    >
                      <Trash2 size={14} />
                    </button>
                  )}
                </div>
              ))}
            </div>

            <div className="rail-footer">
              <button
                type="button"
                className="quiet-link"
                onClick={() => navigate('library')}
              >
                <FolderOpen size={15} />새 로컬 자료 추가하기
              </button>
              <p className="rail-note">
                대화 기록은 이 브라우저에 자동 저장되며, 기존 임베딩 DB는
                보호됩니다.
              </p>
            </div>
          </aside>
        )}

        {page === 'ebooks' ? (
          <main id="main-content" className="tool-page">
            <React.Suspense
              fallback={
                <p className="ebook-empty" style={{padding: '36px 48px'}}>
                  전자책 작업공간을 준비하는 중...
                </p>
              }
            >
              <Ebooks
                state={ebookState}
                setState={setEbookState}
                provider={provider}
                setProvider={setProvider}
                model={model}
                setModel={setModel}
                models={models}
                modelStatus={modelStatus}
              />
            </React.Suspense>
          </main>
        ) : page === 'embedding' ? (
          <main id="main-content" className="tool-page">
            <React.Suspense
              fallback={
                <p className="ebook-empty" style={{padding: '36px 48px'}}>
                  임베딩 관리 화면을 여는 중...
                </p>
              }
            >
              <Indexing onError={setToast} />
            </React.Suspense>
          </main>
        ) : page === 'planning' ? (
          <main id="main-content" className="tool-page">
            <React.Suspense
              fallback={
                <p className="ebook-empty" style={{padding: '36px 48px'}}>
                  기획서 편집기를 여는 중...
                </p>
              }
            >
              <Planning
                provider={provider}
                setProvider={setProvider}
                model={model}
                setModel={setModel}
                models={models}
                modelStatus={modelStatus}
                onError={setToast}
              />
            </React.Suspense>
          </main>
        ) : page === 'settings' ? (
          <main id="main-content" className="tool-page">
            <React.Suspense
              fallback={
                <p className="ebook-empty" style={{padding: '36px 48px'}}>
                  설정 화면을 여는 중...
                </p>
              }
            >
              <Settings
                onModelsInvalidated={() => setModelRefresh((n) => n + 1)}
                onError={setToast}
              />
            </React.Suspense>
          </main>
        ) : page === 'experts' ? (
          <main id="main-content" className="tool-page">
            <ContextEditor
              value={extraContext}
              onChange={setExtraContext}
              onQuestion={() => navigate('chat')}
              onError={setToast}
            />
          </main>
        ) : page === 'library' ? (
          <main id="main-content" className="tool-page">
            <Library
              onGoIndexing={() => navigate('embedding')}
              onQuestion={(file) => {
                navigate('chat');
                setSource(file);
                setQuestion(
                  `${file.split('/').pop()}의 핵심 구조와 역할을 정리해 줘.`,
                );
                setToast('선택한 파일을 검색 대상으로 지정했습니다.');
              }}
            />
          </main>
        ) : (
          <>
            <main id="main-content" className="reading-sheet" ref={scrollArea}>
              <div className="sheet-inner">
                <header className="page-header">
                  <div>
                    <h1>내 자료에서 근거 있는 답 찾기</h1>
                  </div>
                </header>

                {/* Inline Non-Button Workbench Controls */}
                <div className="workbench-bar">
                  <label className="sr-only" htmlFor="expert-mode-select">
                    작업 모드 선택
                  </label>
                  <select
                    id="expert-mode-select"
                    className="select-control"
                    value={expert}
                    onChange={(e) => setExpert(e.target.value)}
                  >
                    {config.experts.length ? (
                      config.experts.map((item) => (
                        <option key={item.value} value={item.value}>
                          {item.label}
                        </option>
                      ))
                    ) : (
                      <option value="">작업 모드 불러오는 중...</option>
                    )}
                  </select>

                  <div
                    className="segmented"
                    role="radiogroup"
                    aria-label="응답 방식"
                  >
                    <label className={!generate ? 'selected' : ''}>
                      <input
                        type="radio"
                        name="answer-mode"
                        checked={!generate}
                        onChange={() => setGenerate(false)}
                      />
                      <span>원문 검색만</span>
                    </label>
                    <label className={generate ? 'selected' : ''}>
                      <input
                        type="radio"
                        name="answer-mode"
                        checked={generate}
                        onChange={() => {
                          setGenerate(true);
                          if (!model) setSettings(true);
                        }}
                      />
                      <span>AI 답변 생성</span>
                    </label>
                  </div>

                  <button
                    type="button"
                    className={`quiet-link ${settings ? 'active' : ''}`}
                    onClick={() => setSettings(!settings)}
                  >
                    <SlidersHorizontal size={15} />
                    검색 및 모델 조건
                  </button>

                  <div className="workbench-meta">
                    <span>
                      {source
                        ? `${source.split('/').pop()} 한정`
                        : `${SEARCH_LABELS[searchMode]} · 상위 ${count}건`}
                    </span>
                    {current && (
                      <button
                        type="button"
                        className="quiet-link"
                        onClick={download}
                      >
                        <Download size={14} />
                        대화 저장
                      </button>
                    )}
                  </div>
                </div>

                {settings && (
                  <section
                    className="conditions-band"
                    aria-label="검색 및 모델 조건"
                  >
                    <div className="conditions-top">
                      <h2>검색 및 모델 조건</h2>
                      <button
                        type="button"
                        className="icon-btn"
                        aria-label="조건 설정 닫기"
                        onClick={() => setSettings(false)}
                      >
                        <X size={17} />
                      </button>
                    </div>

                    <div className="conditions-grid">
                      <div className="field-group">
                        <span className="field-title">모델 제공자</span>
                        <div
                          className="segmented"
                          role="radiogroup"
                          aria-label="모델 제공자"
                        >
                          <label
                            className={provider === 'ollama' ? 'selected' : ''}
                          >
                            <input
                              type="radio"
                              name="provider-choice"
                              checked={provider === 'ollama'}
                              onChange={() => setProvider('ollama')}
                            />
                            <span>로컬 Ollama</span>
                          </label>
                          <label
                            className={provider === 'gemini' ? 'selected' : ''}
                          >
                            <input
                              type="radio"
                              name="provider-choice"
                              checked={provider === 'gemini'}
                              onChange={() => setProvider('gemini')}
                            />
                            <span>Gemini API</span>
                          </label>
                        </div>
                      </div>

                      <div className="field-group">
                        <div className="field-row-inline">
                          <label htmlFor="model-select">답변 모델</label>
                          <button
                            type="button"
                            className="quiet-link"
                            onClick={() => setModelRefresh((n) => n + 1)}
                          >
                            목록 새로고침
                          </button>
                        </div>
                        <select
                          id="model-select"
                          className="field-select"
                          value={model}
                          onChange={(e) => setModel(e.target.value)}
                        >
                          <option value="">
                            {models.length
                              ? '답변 모델을 선택하세요'
                              : '사용 가능한 모델 없음'}
                          </option>
                          {models.map((name) => (
                            <option key={name} value={name}>
                              {name}
                            </option>
                          ))}
                        </select>
                        <p className="helper-text">{modelStatus}</p>
                      </div>

                      <div className="field-group">
                        <span className="field-title">검색 방식</span>
                        <div
                          className="segmented"
                          role="radiogroup"
                          aria-label="검색 방식"
                        >
                          <label
                            className={
                              searchMode === 'hybrid' ? 'selected' : ''
                            }
                          >
                            <input
                              type="radio"
                              name="search-mode-choice"
                              checked={searchMode === 'hybrid'}
                              onChange={() => setSearchMode('hybrid')}
                            />
                            <span>하이브리드</span>
                          </label>
                          <label
                            className={
                              searchMode === 'semantic' ? 'selected' : ''
                            }
                          >
                            <input
                              type="radio"
                              name="search-mode-choice"
                              checked={searchMode === 'semantic'}
                              onChange={() => setSearchMode('semantic')}
                            />
                            <span>의미 검색</span>
                          </label>
                          <label
                            className={
                              searchMode === 'keyword' ? 'selected' : ''
                            }
                          >
                            <input
                              type="radio"
                              name="search-mode-choice"
                              checked={searchMode === 'keyword'}
                              onChange={() => setSearchMode('keyword')}
                            />
                            <span>키워드</span>
                          </label>
                        </div>
                      </div>

                      <div className="field-group">
                        <label htmlFor="target-source-input">
                          특정 파일로 범위 좁히기
                        </label>
                        <input
                          id="target-source-input"
                          className="text-input"
                          value={source}
                          onChange={(e) => setSource(e.target.value)}
                          placeholder="전체 자료 검색 (파일명 입력 시 한정)"
                        />
                      </div>
                    </div>

                    <div className="conditions-options">
                      <div
                        className="type-checks"
                        role="group"
                        aria-label="검색할 자료 유형"
                      >
                        {[
                          ['pdf', 'PDF'],
                          ['video', '영상'],
                          ['code', '소스코드'],
                          ['document', '일반 문서'],
                        ].map(([id, label]) => (
                          <label key={id} className="check-label">
                            <input
                              type="checkbox"
                              checked={types.includes(id)}
                              onChange={() =>
                                setTypes(
                                  types.includes(id)
                                    ? types.filter((t) => t !== id)
                                    : [...types, id],
                                )
                              }
                            />
                            <span>{label}</span>
                          </label>
                        ))}
                      </div>

                      <label className="range-label">
                        <span>검색 개수</span>
                        <input
                          aria-label="검색 결과 개수"
                          type="range"
                          min="3"
                          max="15"
                          value={count}
                          onChange={(e) => setCount(Number(e.target.value))}
                        />
                        <span>{count}개</span>
                      </label>

                      <label className="check-label">
                        <input
                          type="checkbox"
                          checked={review}
                          onChange={(e) => setReview(e.target.checked)}
                        />
                        <span>Xevn 근거 검토 (실험)</span>
                      </label>
                    </div>

                    <p className="helper-text" style={{marginTop: 12}}>
                      {provider === 'gemini'
                        ? 'AI 답변 생성을 켜고 모델을 선택하면 질문, 직전 대화 문맥, 검색 문단, 참고 이미지 최대 2장이 Gemini API로 전송됩니다.'
                        : '선택한 모델과 검색 방식은 이 브라우저에 자동 기억되며, 원문 검색만 모드에서는 모델 호출 없이 바로 결과를 반환합니다.'}
                    </p>
                  </section>
                )}

                {/* Multi-turn Conversation Reading Surface */}
                <div className="conversation-stream">
                  {current ? (
                    turns.map((turn, idx) => {
                      const isLatest = idx === turns.length - 1;
                      return (
                        <section className="turn-pair" key={turn.id}>
                          <div className="user-turn">
                            <p>{turn.question}</p>
                          </div>

                          <article className="assistant-turn">
                            <header className="turn-attribution">
                              <strong>LocalStudyAI</strong>
                              <span>
                                {turn.example
                                  ? '화면 안내용 예시 답변'
                                  : turn.modelLabel
                                    ? `${turn.modelLabel} 답변 및 원문 근거`
                                    : '로컬 인덱스 원문 검색 결과'}
                              </span>
                            </header>

                            {turn.example ? (
                              <CodeExample
                                source={sample}
                                onSource={() => showSource(turn.id, sample)}
                              />
                            ) : (
                              <>
                                {turn.answer && (
                                  <RichText
                                    text={turn.answer}
                                    onCitation={(i) =>
                                      turn.sources?.[i] &&
                                      showSource(turn.id, turn.sources[i])
                                    }
                                  />
                                )}

                                {turn.sources?.length > 0 && (
                                  <div className="evidence-list">
                                    {turn.sources.map((s, i) => (
                                      <button
                                        key={`${turn.id}-${s.source_id}`}
                                        type="button"
                                        className="evidence-row"
                                        onClick={() => showSource(turn.id, s)}
                                      >
                                        <span className="evidence-index">
                                          {i + 1}
                                        </span>
                                        <div className="evidence-meta">
                                          <strong>{s.filename}</strong>
                                          <span>{sourceLabel(s)}</span>
                                        </div>
                                        <ArrowUpRight size={15} />
                                      </button>
                                    ))}
                                  </div>
                                )}

                                {turn.error && (
                                  <p role="alert" className="error-message">
                                    {turn.error}
                                  </p>
                                )}

                                {busy && isLatest && (
                                  <p role="status" className="request-status">
                                    {status}
                                  </p>
                                )}
                              </>
                            )}

                            {isLatest && (
                              <footer className="turn-footer">
                                <span>
                                  {turn.example
                                    ? '예시 화면입니다. 아래 입력창에 질문을 입력하면 새 대화 스레드가 시작됩니다.'
                                    : '같은 창에서 바로 후속 질문을 입력해 대화를 이어갈 수 있습니다.'}
                                </span>
                              </footer>
                            )}
                          </article>
                        </section>
                      );
                    })
                  ) : (
                    <section className="empty-sheet">
                      <h2>궁금한 구현 방식이나 문서 내용을 바로 질문하세요</h2>
                      <p>
                        보유한 PDF, 강의 영상, C# 및 셰이더 코드에서 관련 구간을
                        찾아 출처와 함께 보여줍니다.
                      </p>
                      <button
                        type="button"
                        className="quiet-link"
                        onClick={() => selectChat(exampleChat)}
                      >
                        도구 슬롯 조회 코드 예시 다시 보기
                        <ArrowUpRight size={15} />
                      </button>
                    </section>
                  )}
                </div>

                {/* Anchored Composer */}
                <div className="composer-dock">
                  {(extraContext || source || attachment) && (
                    <div className="context-strip">
                      {extraContext && (
                        <div className="context-item">
                          <FileText size={14} />
                          <button
                            type="button"
                            className="quiet-link"
                            style={{padding: 0}}
                            onClick={() => navigate('experts')}
                          >
                            전문가 원문 {extraContext.length.toLocaleString()}자
                            포함
                          </button>
                        </div>
                      )}
                      {source && (
                        <div className="context-item">
                          <FolderOpen size={14} />
                          <span>{source.split('/').pop()} 파일만 검색</span>
                          <button
                            type="button"
                            aria-label="검색 대상 파일 해제"
                            onClick={() => setSource('')}
                          >
                            <X size={14} />
                          </button>
                        </div>
                      )}
                      {attachment && (
                        <div className="context-item">
                          <Paperclip size={14} />
                          <span>{attachment.name} 첨부됨</span>
                          <button
                            type="button"
                            aria-label="첨부 파일 제거"
                            onClick={() => setAttachment(null)}
                          >
                            <X size={14} />
                          </button>
                        </div>
                      )}
                    </div>
                  )}

                  <form className="composer-form" onSubmit={submit}>
                    <label className="sr-only" htmlFor="question">
                      자료에 질문하기
                    </label>
                    <textarea
                      id="question"
                      ref={input}
                      value={question}
                      onChange={(e) => setQuestion(e.target.value)}
                      placeholder={
                        current && !current.example
                          ? '이어서 후속 질문을 입력하거나 새 주제를 물어보세요...'
                          : '찾고 싶은 함수, 강의 내용, 문서 주제를 입력하세요...'
                      }
                      rows={2}
                      maxLength={8000}
                      onKeyDown={(e) => {
                        if (
                          e.key === 'Enter' &&
                          !e.shiftKey &&
                          !e.nativeEvent.isComposing
                        ) {
                          e.preventDefault();
                          submit(e);
                        }
                      }}
                    />

                    <div className="composer-actions">
                      <div className="composer-left">
                        <button
                          type="button"
                          className="quiet-link"
                          onClick={() => fileInput.current.click()}
                        >
                          <Paperclip size={15} />
                          텍스트 첨부
                        </button>
                        <input
                          ref={fileInput}
                          hidden
                          type="file"
                          accept=".txt,.md,.cs,.csv,.json"
                          onChange={attach}
                        />
                        <span className="composer-footnote" style={{margin: 0}}>
                          {generate && model
                            ? `AI 답변 (${model})`
                            : generate && !model
                              ? 'AI 답변을 쓰려면 조건에서 모델을 선택하세요'
                              : `${SEARCH_LABELS[searchMode]} 원문 검색`}
                        </span>
                      </div>

                      {busy ? (
                        <button
                          type="button"
                          className="btn-secondary"
                          onClick={() => controller.current?.abort()}
                        >
                          <Square size={14} />
                          요청 중지
                        </button>
                      ) : (
                        <button
                          type="submit"
                          className="btn-primary"
                          disabled={!question.trim() || !expert}
                        >
                          질문 보내기
                          <ArrowUp size={16} />
                        </button>
                      )}
                    </div>
                  </form>
                </div>
              </div>
            </main>

            {sourcesOpen && (
              <SourcePanel
                sources={results}
                selected={selected}
                onSelect={setSelected}
                onClose={() => setSourcesOpen(false)}
                filter={sourceFilter}
                setFilter={setSourceFilter}
                attachment={attachment}
              />
            )}
          </>
        )}
      </div>

      {toast && (
        <div className="toast" role="status">
          <Info size={16} />
          <span>{toast}</span>
          <button
            type="button"
            className="icon-btn"
            aria-label="알림 닫기"
            onClick={() => setToast('')}
          >
            <X size={15} />
          </button>
        </div>
      )}
    </div>
  );
}

createRoot(document.getElementById('root')).render(<App />);
