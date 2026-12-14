import React, {useEffect, useState} from 'react';
import {Download, Sparkles} from 'lucide-react';
import {get} from './api.js';

const endpoint = '/api/office/pptx';

export default function OfficePpt() {
  const [topic, setTopic] = useState('');
  const [source, setSource] = useState('');
  const [models, setModels] = useState([]);
  const [model, setModel] = useState('');
  const [modelError, setModelError] = useState('');
  const [busy, setBusy] = useState('');
  const [feedback, setFeedback] = useState(null);

  useEffect(() => {
    const controller = new AbortController();
    get('/api/office/local-models', controller.signal, '모델을 불러오지 못했어요.')
      .then((body) => {
        const choices = body.models || [];
        setModels(choices);
        setModel(
          choices.includes('qwen3-vl:4b-instruct')
            ? 'qwen3-vl:4b-instruct'
            : choices[0] || '',
        );
        if (!choices.length) setModelError('Ollama에 설치된 로컬 모델이 없어요.');
      })
      .catch((err) => {
        if (err.name !== 'AbortError') setModelError(err.message);
      });
    return () => controller.abort();
  }, []);

  async function download(mode) {
    setBusy(mode);
    setFeedback(null);
    try {
      const data = mode === 'sample' ? {mode} : {mode, topic, source, model};
      const res = await fetch(endpoint, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(data),
      });
      if (!res.ok) {
        const problem = await res.json().catch(() => ({}));
        throw new Error(problem.error || 'PPTX를 만드는 중 문제가 생겼어요.');
      }
      if (!res.headers.get('content-type')?.includes('presentationml.presentation')) {
        throw new Error(
          'PPTX 응답이 아니에요. Studio가 최신 버전으로 실행 중인지 확인해 주세요.',
        );
      }
      const url = URL.createObjectURL(await res.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download =
        mode === 'sample'
          ? 'LocalStudyAI-PPTX-sample.pptx'
          : 'LocalStudyAI-presentation.pptx';
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 15000);
      setFeedback({text: 'PPTX 5장 다운로드를 시작했어요.'});
    } catch (err) {
      setFeedback({error: true, text: err.message});
    } finally {
      setBusy('');
    }
  }

  return (
    <section className="native-tool-page" aria-labelledby="office-ppt-title">
      <header className="page-header">
        <div>
          <h1 id="office-ppt-title">발표자료 만들기</h1>
          <p>
            주제와 근거를 넣으면 로컬 모델이 초안을 작성하고, 기본 디자인의 편집
            가능한 PPTX 5장으로 저장해요.
          </p>
        </div>
      </header>

      <div className="settings-section">
        <form
          className="office-form"
          onSubmit={(event) => {
            event.preventDefault();
            if (!busy) download('local');
          }}
        >
          <div className="field-group">
            <label htmlFor="office-topic-input">발표 주제</label>
            <input
              id="office-topic-input"
              className="text-input"
              value={topic}
              onChange={(e) => setTopic(e.target.value)}
              required
              maxLength={160}
              placeholder="예: 신입 작업자 교육 계획"
            />
          </div>

          <div className="field-group">
            <label htmlFor="office-source-input">근거 메모 또는 문서 발췌문</label>
            <textarea
              id="office-source-input"
              className="text-input office-textarea"
              value={source}
              onChange={(e) => setSource(e.target.value)}
              required
              maxLength={2200}
              rows={7}
              placeholder="발표에 사용할 실제 근거를 붙여 넣으세요."
            />
          </div>

          <div className="field-group">
            <label htmlFor="office-model-select">로컬 Ollama 모델</label>
            <select
              id="office-model-select"
              className="field-select"
              value={model}
              onChange={(e) => setModel(e.target.value)}
              disabled={!models.length}
            >
              {models.length ? (
                models.map((name) => <option key={name}>{name}</option>)
              ) : (
                <option value="">로컬 모델 없음</option>
              )}
            </select>
            {modelError && (
              <p className="helper-text" role="status">
                {modelError} 앱을 다시 열거나 예제를 내려받아 보세요.
              </p>
            )}
          </div>

          <div className="office-actions">
            <button
              type="submit"
              className="btn-primary"
              disabled={
                Boolean(busy) || !model || !topic.trim() || !source.trim()
              }
            >
              <Sparkles size={15} />
              {busy === 'local' ? '로컬 모델로 만드는 중…' : 'PPTX 5장 만들기'}
            </button>
            <button
              type="button"
              className="btn-secondary"
              disabled={Boolean(busy)}
              onClick={() => download('sample')}
            >
              <Download size={15} />
              {busy === 'sample' ? '예제 만드는 중…' : '예제 PPTX 받기'}
            </button>
          </div>

          {feedback && (
            <p
              className={
                feedback.error ? 'error-message' : 'inline-notice-bar'
              }
              role={feedback.error ? 'alert' : 'status'}
            >
              {feedback.text}
            </p>
          )}

          <p className="helper-text">
            외부 API는 사용하지 않아요. 초안의 수치와 사실은 사용하기 전에 확인해
            주세요.
          </p>
        </form>
      </div>
    </section>
  );
}
