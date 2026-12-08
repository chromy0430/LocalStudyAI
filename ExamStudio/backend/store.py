import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime, timezone

APP = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get('EXAM_STUDIO_DATA', APP / 'data')).resolve()


def uid():
    return uuid.uuid4().hex


def now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def db():
    DATA.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATA / 'exam-studio.sqlite3', timeout=20)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA foreign_keys=ON')
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def init():
    for name in ('uploads', 'previews', 'models'):
        (DATA / name).mkdir(parents=True, exist_ok=True)
    with db() as con:
        con.executescript('''
        CREATE TABLE IF NOT EXISTS sources (
          id TEXT PRIMARY KEY, title TEXT NOT NULL, kind TEXT NOT NULL,
          path TEXT NOT NULL DEFAULT '', url TEXT NOT NULL DEFAULT '',
          status TEXT NOT NULL, message TEXT NOT NULL DEFAULT '', created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS segments (
          id TEXT PRIMARY KEY, source_id TEXT NOT NULL REFERENCES sources(id),
          position INTEGER NOT NULL, text TEXT NOT NULL, locator TEXT NOT NULL,
          image TEXT NOT NULL DEFAULT '', vector TEXT, embedding_model TEXT);
        CREATE TABLE IF NOT EXISTS source_revisions (id TEXT PRIMARY KEY,source_id TEXT NOT NULL,created TEXT NOT NULL,snapshot TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS pending_source_cleanup (path TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS exam_job_sources (job_id TEXT NOT NULL,source_id TEXT NOT NULL,PRIMARY KEY(job_id,source_id));
        CREATE TABLE IF NOT EXISTS exams (
          id TEXT PRIMARY KEY, title TEXT NOT NULL, payload TEXT NOT NULL, created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS jobs (
          id TEXT PRIMARY KEY, kind TEXT NOT NULL, target TEXT NOT NULL,
          state TEXT NOT NULL, message TEXT NOT NULL, created TEXT NOT NULL);
        ''')
        con.execute("UPDATE jobs SET state='error', message='앱이 종료되어 작업이 중단되었습니다. 다시 실행하세요.' WHERE state IN ('queued','running')")
        con.execute("UPDATE sources SET status='error', message='앱이 종료되어 처리가 중단되었습니다. 다시 처리하세요.' WHERE status='processing'")

    from .source_deletion import clean_pending_files
    clean_pending_files()


def source(source_id):
    with db() as con:
        row = con.execute('SELECT * FROM sources WHERE id=?', (source_id,)).fetchone()
    if row is None:
        raise ValueError('자료를 찾을 수 없습니다.')
    return dict(row)


def segments(source_ids):
    if not source_ids:
        return []
    with db() as con:
        rows = con.execute('SELECT segments.*, sources.title, sources.kind, sources.url FROM segments '
                           'JOIN sources ON sources.id=source_id WHERE source_id IN (' +
                           ','.join('?' for _ in source_ids) + ') ORDER BY source_id,position', source_ids).fetchall()
    return [{**dict(r), 'locator': json.loads(r['locator'])} for r in rows]


def public_segment(row):
    return {k: v for k, v in row.items() if k not in ('vector', 'embedding_model', 'image')} | {
        'has_image': bool(row.get('image')),
        'image_url': f"/api/segments/{row['id']}/image" if row.get('image') else None}


def list_all():
    from .models import EMBED_PROFILE
    with db() as con:
        sources = [dict(r) for r in con.execute('SELECT sources.*, COUNT(segments.id) AS segment_count, '
                   'SUM(CASE WHEN segments.id IS NOT NULL AND (embedding_model IS NULL OR embedding_model NOT LIKE ?) '
                   'THEN 1 ELSE 0 END) AS stale_count FROM sources LEFT JOIN segments ON source_id=sources.id '
                   'GROUP BY sources.id ORDER BY created DESC',('%|'+EMBED_PROFILE,))]
        exams = [dict(r) for r in con.execute('SELECT id,title,created FROM exams ORDER BY created DESC')]
        jobs = [dict(r) for r in con.execute("SELECT * FROM jobs ORDER BY (state IN ('queued','running')) DESC, created DESC LIMIT 20")]
    for item in sources:
        stale=item.pop('stale_count')
        if item['status']=='ready' and (stale or not item['segment_count']):
            item.update(status='outdated',message='개선된 검색 방식으로 다시 임베딩하세요. 기존 결과는 보존됩니다.')
    return {'sources': sources, 'exams': exams, 'jobs': jobs}


def status(source_id, state, message=''):
    with db() as con:
        con.execute('UPDATE sources SET status=?,message=? WHERE id=?', (state, message, source_id))


def save_segments(source_id, rows):
    with db() as con:
        previous=[dict(r) for r in con.execute('SELECT * FROM segments WHERE source_id=?',(source_id,))]
        if previous:
            con.execute('INSERT INTO source_revisions VALUES (?,?,?,?)',
                        (uid(),source_id,now(),json.dumps(previous,ensure_ascii=False)))
        con.execute('DELETE FROM segments WHERE source_id=?', (source_id,))
        for i, row in enumerate(rows):
            con.execute('INSERT INTO segments VALUES (?,?,?,?,?,?,?,?)',
                        (row.get('id') or uid(), source_id, i, row['text'], json.dumps(row['locator']),
                         row.get('image', ''), None, None))


def read_exam(exam_id):
    with db() as con:
        row = con.execute('SELECT payload FROM exams WHERE id=?', (exam_id,)).fetchone()
    if not row:
        raise ValueError('시험지를 찾을 수 없습니다.')
    return json.loads(row['payload'])


def save_exam(exam):
    with db() as con:
        con.execute('INSERT INTO exams VALUES (?,?,?,?)',
                    (exam['id'], exam['title'], json.dumps(exam, ensure_ascii=False), now()))


def asset(relative):
    path = (DATA / relative).resolve()
    if not path.is_relative_to(DATA) or not path.is_file():
        raise ValueError('원본 파일을 찾을 수 없습니다.')
    return path
