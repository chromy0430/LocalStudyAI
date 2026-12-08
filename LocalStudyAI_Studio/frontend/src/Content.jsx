import React, {useEffect, useState} from 'react';
import {
  Clipboard,
  Check,
  Braces,
  ArrowUpRight,
  FileText,
  FolderOpen,
  Play,
  Image as ImageIcon,
  X,
} from 'lucide-react';

export function Code({source}) {
  const text = source.code || source.text || '';
  const tokens = (line) =>
    line
      .split(
        /("[^"]*"|\b(?:public|private|protected|void|return|if|else|foreach|in|null|bool|float|int|new|true|false|this)\b)/g,
      )
      .map((part, i) => (
        <span
          key={i}
          className={
            /^"/.test(part)
              ? 'code-string'
              : /^(public|private|protected|void|return|if|else|foreach|in|null|bool|float|int|new|true|false|this)$/.test(
                    part,
                  )
                ? 'code-keyword'
                : undefined
          }
        >
          {part}
        </span>
      ));

  return (
    <pre className="code-block" tabIndex={0} aria-label={`${source.filename} 원문`}>
      <code>
        {text.split('\n').map((line, i) => (
          <span className="code-line" key={i}>
            <span className="line-number" aria-hidden="true">
              {Number(source.line_start || 1) + i}
            </span>
            <span>{tokens(line)}</span>
          </span>
        ))}
      </code>
    </pre>
  );
}

function Inline({text, onCitation}) {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`|\[자료\s*\d+\])/g).map((segment, i) =>
    segment.startsWith('**') ? (
      <strong key={i}>{segment.slice(2, -2)}</strong>
    ) : segment.startsWith('`') ? (
      <code key={i}>{segment.slice(1, -1)}</code>
    ) : /^\[자료/.test(segment) ? (
      <button
        key={i}
        type="button"
        className="inline-citation"
        onClick={() => onCitation?.(Number(segment.match(/\d+/)[0]) - 1)}
      >
        {segment}
      </button>
    ) : (
      segment
    ),
  );
}

export function RichText({text, onCitation}) {
  return (
    <div className="prose-body">
      {text.split(/(```[^]*?```)/g).map((part, i) =>
        part.startsWith('```') ? (
          <div className="code-panel" key={i}>
            <Code
              source={{
                code: part.replace(/^```[^\n]*\n?/, '').replace(/```$/, ''),
                filename: '답변 코드',
                line_start: 1,
              }}
            />
          </div>
        ) : (
          <div key={i}>
            {part.split('\n').map((line, j) =>
              !line.trim() ? null : line.startsWith('### ') ? (
                <h3 key={j}>
                  <Inline text={line.slice(4)} onCitation={onCitation} />
                </h3>
              ) : line.startsWith('## ') ? (
                <h2 key={j}>
                  <Inline text={line.slice(3)} onCitation={onCitation} />
                </h2>
              ) : (
                <p
                  key={j}
                  className={/^[-*] /.test(line) ? 'markdown-bullet' : undefined}
                >
                  <Inline
                    text={line.replace(/^[-*] /, '• ')}
                    onCitation={onCitation}
                  />
                </p>
              ),
            )}
          </div>
        ),
      )}
    </div>
  );
}

export function sourceLabel(s) {
  if (s.kind_group === 'pdf') return `PDF ${s.page || '?'}쪽`;
  if (s.kind_group === 'video') {
    return `${Math.floor(s.start || 0)}~${Math.floor(s.end || 0)}초`;
  }
  return `${s.line_start || '?'}~${s.line_end || '?'}행`;
}

const KIND_NAME = {
  code: '코드',
  pdf: 'PDF',
  video: '영상',
  document: '문서',
};

export function SourcePanel({
  sources,
  selected,
  onSelect,
  onClose,
  filter,
  setFilter,
  attachment,
}) {
  const [tab, setTab] = useState('search');
  const [playingVideo, setPlayingVideo] = useState(false);
  const [thumbError, setThumbError] = useState(false);
  const visible = sources.filter(
    (s) => !filter || s.file.toLowerCase().includes(filter.toLowerCase()),
  );

  useEffect(() => {
    setPlayingVideo(false);
    setThumbError(false);
  }, [selected?.source_id, selected?.file, selected?.start]);

  const videoStart = Math.max(0, Number(selected?.start || 0));
  const videoEnd = Math.max(videoStart, Number(selected?.end || videoStart));
  const frameUrl = selected?.file
    ? `/api/video-frame?file=${encodeURIComponent(selected.file)}&start=${videoStart}&end=${videoEnd}`
    : '';
  const streamUrl = selected?.file
    ? `/api/video?file=${encodeURIComponent(selected.file)}`
    : '';

  return (
    <aside className="source-inspector" aria-label="참고 자료">
      <header className="inspector-header">
        <h2>
          참고 자료 <span>{sources.length}건</span>
        </h2>
        <button
          type="button"
          className="icon-btn"
          aria-label="참고 자료 닫기"
          onClick={onClose}
        >
          <X size={18} />
        </button>
      </header>

      <div className="inspector-tabs" role="tablist" aria-label="자료 구분">
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'search'}
          className={tab === 'search' ? 'active' : ''}
          onClick={() => setTab('search')}
        >
          검색 근거 <span>{sources.length}</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'attached'}
          className={tab === 'attached' ? 'active' : ''}
          onClick={() => setTab('attached')}
        >
          첨부 원문 <span>{attachment ? 1 : 0}</span>
        </button>
      </div>

      <div className="inspector-body">
        {tab === 'attached' ? (
          <p className="inspector-empty">
            {attachment
              ? `${attachment.name} 파일이 이번 질문의 참고 원문으로 연결되어 있습니다.`
              : '현재 질문에 첨부한 텍스트 파일이 없습니다.'}
          </p>
        ) : (
          <>
            <label className="sr-only" htmlFor="source-filter">
              출처 파일명으로 좁히기
            </label>
            <input
              id="source-filter"
              className="inspector-filter"
              placeholder="출처 파일명으로 좁히기"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            />

            {visible.length > 0 ? (
              <div className="source-list">
                {visible.map((s, i) => (
                  <button
                    key={s.source_id}
                    type="button"
                    className={`source-row ${selected?.source_id === s.source_id ? 'active' : ''}`}
                    onClick={() => onSelect(s)}
                  >
                    <div className="source-row-meta">
                      <span>
                        #{i + 1} · {KIND_NAME[s.kind_group] || '자료'} ·{' '}
                        {sourceLabel(s)}
                      </span>
                      {selected?.source_id === s.source_id && <Check size={14} />}
                    </div>
                    <strong>{s.filename}</strong>
                    {s.title && <p>{s.title}</p>}
                  </button>
                ))}
              </div>
            ) : (
              <p className="inspector-empty">
                질문을 보내면 일치하는 코드, 문서, 영상 구간 근거가 여기에
                표시됩니다.
              </p>
            )}

            {visible.length > 0 && selected && (
              <section className="source-detail" aria-label="선택한 원문 발췌">
                <div className="source-detail-meta">
                  <span>원문 발췌</span>
                  <span>
                    {selected.language ||
                      KIND_NAME[selected.kind_group] ||
                      selected.kind_group}
                  </span>
                </div>
                <h3>
                  {selected.function
                    ? `${selected.function}()`
                    : selected.filename}
                </h3>

                {selected.kind_group === 'video' && selected.file && (
                  <div className="video-stage">
                    <div className="video-stage-bar">
                      <span>구간 {sourceLabel(selected)}</span>
                      <button
                        type="button"
                        className="quiet-link"
                        onClick={() => setPlayingVideo((v) => !v)}
                      >
                        {playingVideo ? (
                          <>
                            <ImageIcon size={14} />
                            대표 프레임 보기
                          </>
                        ) : (
                          <>
                            <Play size={14} />
                            해당 구간 재생
                          </>
                        )}
                      </button>
                    </div>
                    {playingVideo ? (
                      <video
                        key={`${selected.file}-${videoStart}`}
                        className="video-player"
                        controls
                        autoPlay
                        preload="metadata"
                        src={`${streamUrl}#t=${Math.floor(videoStart)}`}
                        onLoadedMetadata={(e) => {
                          if (videoStart > 0) {
                            e.currentTarget.currentTime = videoStart;
                          }
                        }}
                      />
                    ) : !thumbError ? (
                      <img
                        className="video-thumb"
                        src={frameUrl}
                        alt={`${selected.filename} ${sourceLabel(selected)} 화면`}
                        onError={() => setThumbError(true)}
                      />
                    ) : (
                      <p className="helper-text">
                        대표 프레임을 추출하지 못했습니다. 재생 버튼으로 원본을
                        확인할 수 있습니다.
                      </p>
                    )}
                  </div>
                )}

                {selected.kind_group === 'code' ? (
                  <Code source={selected} />
                ) : (
                  <pre className="document-excerpt">
                    {selected.text || selected.code}
                  </pre>
                )}

                {selected.kind_group === 'pdf' && (
                  <a
                    className="preview-link"
                    href={`/api/preview?file=${encodeURIComponent(selected.file)}&page=${selected.page}`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    <FileText size={14} />
                    PDF 해당 페이지 열기
                    <ArrowUpRight size={14} />
                  </a>
                )}

                <div className="source-path">
                  <FolderOpen size={14} />
                  <span>{selected.file}</span>
                </div>
              </section>
            )}
          </>
        )}
      </div>

      <footer className="inspector-footer">
        기존 로컬 인덱스를 읽기 전용으로 조회합니다
      </footer>
    </aside>
  );
}

export function CodeExample({source, onSource}) {
  const [copied, setCopied] = React.useState(false);

  return (
    <div className="prose-body">
      <p>
        전달받은 슬롯 종류(<code>slotType</code>)를 기준으로, 등록된 도구 목록에서
        일치하는 항목을 찾아 반환합니다.
      </p>
      <p>
        <code>FindEquippedTool()</code>는 보관 중인 도구 배열을 순서대로 확인해{' '}
        <code>SlotType</code>이 일치하는 첫 번째 <code>ToolItem</code>을
        돌려주며, 대응 항목이 없으면 <code>null</code>을 반환합니다.
      </p>

      <div className="code-panel">
        <div className="code-header">
          <span>
            <Braces size={15} />
            {source.filename}
          </span>
          <button
            type="button"
            className="quiet-link"
            onClick={async () => {
              try {
                await navigator.clipboard.writeText(source.code);
                setCopied(true);
              } catch {
                setCopied(false);
              }
            }}
          >
            {copied ? <Check size={14} /> : <Clipboard size={14} />}
            {copied ? '복사 완료' : '코드 복사'}
          </button>
        </div>
        <Code source={source} />
      </div>

      <p>
        요청마다 새 인스턴스를 생성하지 않고,{' '}
        <strong>미리 등록된 도구 풀에서 대응 객체를 즉시 조회</strong>하는
        방식입니다.
      </p>

      <div className="evidence-list">
        <button type="button" className="evidence-row" onClick={onSource}>
          <span className="evidence-index">1</span>
          <div className="evidence-meta">
            <strong>{source.filename}</strong>
            <span>{sourceLabel(source)}</span>
          </div>
          <ArrowUpRight size={15} />
        </button>
      </div>
    </div>
  );
}
