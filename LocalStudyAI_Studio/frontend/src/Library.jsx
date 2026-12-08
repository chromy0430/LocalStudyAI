import React, {useEffect, useRef, useState} from 'react';
import {
  FileText,
  FolderOpen,
  ArrowLeft,
  ArrowRight,
  Plus,
  Upload,
  Check,
  X,
} from 'lucide-react';
import {get} from './api.js';

export default function Library({onGoIndexing, onQuestion}) {
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(1);
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadNote, setUploadNote] = useState('');
  const [uploadErr, setUploadErr] = useState('');
  const [drag, setDrag] = useState(false);
  const fileInput = useRef();

  useEffect(() => {
    const abort = new AbortController();
    setLoading(true);
    setError('');
    const timer = setTimeout(
      () =>
        get(
          `/api/library?query=${encodeURIComponent(query)}&page=${page}`,
          abort.signal,
        )
          .then(setData)
          .catch((e) => {
            if (e.name !== 'AbortError') setError(e.message);
          })
          .finally(() => setLoading(false)),
      180,
    );
    return () => {
      clearTimeout(timer);
      abort.abort();
    };
  }, [query, page]);

  async function handleFiles(fileList) {
    const items = Array.from(fileList || []);
    if (!items.length || uploading) return;
    setUploading(true);
    setUploadErr('');
    setUploadNote('');
    try {
      const form = new FormData();
      items.forEach((f) => form.append('files', f));
      const res = await fetch('/api/library/upload', {
        method: 'POST',
        body: form,
      });
      const result = await res.json();
      if (!res.ok) throw Error(result.error || '파일 업로드에 실패했습니다.');
      setUploadNote(
        `${result.count}개 파일을 저장했습니다. 임베딩 탭에서 증분 임베딩을 실행하면 검색에 반영됩니다.`,
      );
    } catch (e) {
      setUploadErr(e.message);
    } finally {
      setUploading(false);
      if (fileInput.current) fileInput.current.value = '';
    }
  }

  return (
    <section className="library-page">
      <header className="page-header">
        <div>
          <h1>임베딩된 자료 바로 탐색하기</h1>
          <p>
            로컬 인덱스에 등록된 PDF, 영상, 소스코드, 문서를 찾아 원하는 파일에
            곧바로 질문하세요.
          </p>
        </div>
        <button
          type="button"
          className="btn-primary"
          onClick={() => setUploadOpen((v) => !v)}
        >
          {uploadOpen ? <X size={16} /> : <Plus size={16} />}
          {uploadOpen ? '업로드 닫기' : '새 자료 추가'}
        </button>
      </header>

      {uploadOpen && (
        <section className="inline-upload-panel" aria-label="새 자료 등록">
          <button
            type="button"
            className={`upload-dropzone ${drag ? 'dragging' : ''}`}
            disabled={uploading}
            onClick={() => fileInput.current?.click()}
            onDragOver={(e) => {
              e.preventDefault();
              setDrag(true);
            }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDrag(false);
              handleFiles(e.dataTransfer.files);
            }}
          >
            <Upload size={22} />
            <strong>
              {uploading
                ? '파일을 저장하고 있습니다...'
                : '추가할 PDF, 영상, 코드, 문서 파일을 끌어다 놓거나 클릭해 선택하세요'}
            </strong>
            <span>
              PDF, MP4/MKV/MOV/WEBM, TXT/MD/CSV/JSON, CS/CPP/PY/SHADER 지원
            </span>
          </button>
          <input
            ref={fileInput}
            hidden
            multiple
            type="file"
            accept=".pdf,.mp4,.mkv,.mov,.m4v,.webm,.txt,.md,.rst,.csv,.json,.yaml,.yml,.xml,.cs,.cpp,.c,.cc,.cxx,.h,.hpp,.hh,.hxx,.py,.js,.jsx,.ts,.tsx,.shader,.hlsl,.cginc,.compute,.glsl"
            onChange={(e) => handleFiles(e.target.files)}
          />
          {uploadErr && (
            <p role="alert" className="error-message">
              {uploadErr}
            </p>
          )}
          {uploadNote && (
            <div className="inline-notice-bar" role="status">
              <span>
                <Check size={15} />
                {uploadNote}
              </span>
              {onGoIndexing && (
                <button
                  type="button"
                  className="quiet-link"
                  onClick={onGoIndexing}
                >
                  임베딩 탭으로 이동
                  <ArrowRight size={14} />
                </button>
              )}
            </div>
          )}
        </section>
      )}

      <div className="library-toolbar">
        <div className="library-search-field">
          <label htmlFor="library-query">파일명 또는 경로 검색</label>
          <input
            id="library-query"
            className="text-input"
            placeholder="예: Shader, PlayerController, 기획서.pdf"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setPage(1);
            }}
          />
        </div>
        <span className="library-count">
          {loading
            ? '자료 목록을 불러오는 중...'
            : data
              ? `총 ${data.total.toLocaleString()}개 자료 · ${data.page} / ${data.pages}페이지`
              : ''}
        </span>
      </div>

      {error ? (
        <p role="alert" className="error-message">
          {error}
        </p>
      ) : (
        <div className="library-list" aria-busy={loading}>
          {data?.files.map((file) => (
            <button
              key={file}
              type="button"
              className="library-file"
              onClick={() => onQuestion(file)}
            >
              <FileText size={18} />
              <div className="library-file-info">
                <strong>{file.split('/').pop()}</strong>
                <span>
                  <FolderOpen size={13} />
                  {file}
                </span>
              </div>
              <span className="library-file-action">
                <span>이 파일에 질문</span>
                <ArrowRight size={15} />
              </span>
            </button>
          ))}
          {data?.total === 0 && (
            <p className="ebook-empty">검색 조건과 일치하는 자료가 없습니다.</p>
          )}
        </div>
      )}

      <footer className="library-pagination">
        <button
          type="button"
          className="quiet-link"
          disabled={loading || page === 1}
          onClick={() => setPage(page - 1)}
        >
          <ArrowLeft size={15} />
          이전 페이지
        </button>
        <span>
          {data?.page || 1} / {data?.pages || 1}
        </span>
        <button
          type="button"
          className="quiet-link"
          disabled={loading || !data || page >= data.pages}
          onClick={() => setPage(page + 1)}
        >
          다음 페이지
          <ArrowRight size={15} />
        </button>
      </footer>
    </section>
  );
}
