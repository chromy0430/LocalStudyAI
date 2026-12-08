import React, {useEffect, useState} from 'react';
import {KeyRound, Trash2, RefreshCw, ShieldCheck} from 'lucide-react';
import {get} from './api.js';

export default function Settings({onModelsInvalidated, onError}) {
  const [info, setInfo] = useState(null);
  const [apiKey, setApiKey] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');

  async function refresh() {
    try {
      setInfo(await get('/api/settings'));
    } catch (e) {
      onError?.(e.message);
    }
  }

  useEffect(() => {
    refresh();
  }, []);

  async function saveKey(e) {
    e.preventDefault();
    if (!apiKey.trim() || busy) return;
    setBusy(true);
    setNotice('');
    try {
      const res = await fetch('/api/settings/gemini-key', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({api_key: apiKey.trim()}),
      });
      const result = await res.json();
      if (!res.ok) throw Error(result.error || 'API 키를 저장하지 못했습니다.');
      setApiKey('');
      onModelsInvalidated?.();
      await refresh();
      setNotice('Gemini API 키를 Windows 보안 저장소에 안전하게 저장했습니다.');
    } catch (e) {
      onError?.(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function removeKey() {
    setBusy(true);
    setNotice('');
    try {
      const res = await fetch('/api/settings/gemini-key', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({api_key: ''}),
      });
      const result = await res.json();
      if (!res.ok) throw Error(result.error || 'API 키 삭제에 실패했습니다.');
      onModelsInvalidated?.();
      await refresh();
      setNotice('Windows 보안 저장소의 Gemini API 키를 삭제했습니다.');
    } catch (e) {
      onError?.(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function clearCache() {
    setBusy(true);
    setNotice('');
    try {
      const res = await fetch('/api/settings/clear-cache', {method: 'POST'});
      const result = await res.json();
      if (!res.ok) throw Error(result.error || '캐시를 비우지 못했습니다.');
      onModelsInvalidated?.();
      setNotice('검색 인덱스 및 모델 목록 메모리 캐시를 비웠습니다.');
    } catch (e) {
      onError?.(e.message);
    } finally {
      setBusy(false);
    }
  }

  const keySourceLabel =
    info?.gemini_source === 'env'
      ? '환경 변수 (GEMINI_API_KEY)에서 사용 중'
      : info?.gemini_source === 'vault'
        ? 'Windows 자격 증명 관리자에 암호화 저장됨'
        : '등록되지 않음';

  return (
    <section className="native-tool-page">
      <header className="page-header">
        <div>
          <h1>작업공간 설정 및 보안 관리</h1>
          <p>
            API 키 보관, 검색 캐시 초기화, 로컬 경로 및 원격 보호 모드를 한곳에서
            관리합니다.
          </p>
        </div>
      </header>

      {notice && (
        <p className="inline-notice-bar" role="status">
          {notice}
        </p>
      )}

      <div className="settings-sections">
        <section className="settings-section">
          <h2>Gemini API 키 관리</h2>
          <p className="helper-text">
            현재 상태: <strong>{keySourceLabel}</strong>. 키는 일반 JSON 설정에
            기록되지 않으며 Windows 자격 증명 관리자에만 저장됩니다.
          </p>

          {info?.gemini_error && (
            <p role="alert" className="error-message">
              {info.gemini_error}
            </p>
          )}

          <form className="settings-key-form" onSubmit={saveKey}>
            <label className="sr-only" htmlFor="gemini-key-input">
              새 Gemini API 키
            </label>
            <input
              id="gemini-key-input"
              type="password"
              className="text-input"
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
              placeholder="새 Gemini API 키를 입력하세요"
            />
            <button
              type="submit"
              className="btn-primary"
              disabled={busy || !apiKey.trim()}
            >
              <KeyRound size={15} />키 저장
            </button>
            {info?.gemini_source === 'vault' && (
              <button
                type="button"
                className="btn-secondary"
                disabled={busy}
                onClick={removeKey}
              >
                <Trash2 size={15} />
                저장된 키 삭제
              </button>
            )}
          </form>
        </section>

        <section className="settings-section">
          <h2>검색 인덱스 및 원격 경량 모드</h2>
          <dl className="settings-dl">
            <div>
              <dt>작업공간 루트</dt>
              <dd>{info?.root || '-'}</dd>
            </div>
            <div>
              <dt>기존 인덱스 (읽기 전용)</dt>
              <dd>{info?.index_dir || '-'}</dd>
            </div>
            <div>
              <dt>Studio 증분 인덱스</dt>
              <dd>{info?.studio_dir || '-'}</dd>
            </div>
            <div>
              <dt>원격 비밀번호 보호</dt>
              <dd>
                {info?.auth_enabled
                  ? '활성화됨 (LOCALSTUDY_AUTH_TOKEN)'
                  : '비활성화 (로컬 루프백 전용)'}
              </dd>
            </div>
            <div>
              <dt>경량 번들 모드</dt>
              <dd>
                {info?.portable_mode
                  ? '활성화됨 (LOCALSTUDY_PORTABLE_DIR)'
                  : '표준 로컬 인덱스 사용'}
              </dd>
            </div>
          </dl>

          <div className="settings-cache-actions">
            <button
              type="button"
              className="btn-secondary"
              disabled={busy}
              onClick={clearCache}
            >
              <RefreshCw size={15} />
              검색 및 모델 메모리 캐시 비우기
            </button>
          </div>
          <p className="helper-text" style={{marginTop: 10}}>
            <ShieldCheck size={14} style={{verticalAlign: 'text-bottom'}} />{' '}
            외부 배포용 경량 번들이 필요하면 터미널에서{' '}
            <code>python export_portable_index.py --out 경로</code>를 실행해
            float16 압축 인덱스를 생성할 수 있습니다.
          </p>
        </section>

        <section className="settings-section">
          <h2>등록된 작업 모드 ({info?.experts?.length || 0}개)</h2>
          <div className="experts-directory">
            {(info?.experts || []).map((ex) => (
              <div className="expert-row" key={ex.name}>
                <strong>{ex.name}</strong>
                <span>{ex.description}</span>
              </div>
            ))}
          </div>
        </section>
      </div>
    </section>
  );
}
