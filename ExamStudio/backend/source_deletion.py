"""Remove ExamStudio source records and the private files owned by their import IDs."""
from pathlib import Path
import json
from . import store


class SourceConflict(ValueError):
    pass


def referenced_files(con, selected):
    # The predicate is chosen internally; source IDs remain bound parameters.
    membership = 'IN' if selected else 'NOT IN'
    where = membership + ' (SELECT id FROM removing)'
    paths = {r[0] for r in con.execute('SELECT path FROM sources WHERE id '+where)}
    paths.update(r[0] for r in con.execute('SELECT DISTINCT image FROM segments WHERE source_id '+where))
    for row in con.execute('SELECT snapshot FROM source_revisions WHERE source_id '+where):
        paths.update(segment.get('image','') for segment in json.loads(row[0]))
    return {Path(p).as_posix() for p in paths if p}


def managed_path(relative):
    path = Path(relative)
    if (len(path.parts) != 2 or path.parts[0] not in ('uploads','previews')
            or path.name in ('.','..') or ':' in relative):
        return None
    full = store.DATA / path
    if full.parent.resolve() != full.parent:
        return None
    return full


def clean_pending_files():
    with store.db() as con:
        con.execute('BEGIN IMMEDIATE')
        pending = [r[0] for r in con.execute('SELECT path FROM pending_source_cleanup')]
        remaining = 0
        for relative in pending:
            path = managed_path(relative)
            if path is None:
                remaining += 1
                continue
            try:
                path.unlink(missing_ok=True)
            except OSError:
                remaining += 1
                continue
            con.execute('DELETE FROM pending_source_cleanup WHERE path=?', (relative,))
        return remaining


def remove(source_ids, *, entire_library=False):
    if not isinstance(source_ids, list) or not all(isinstance(key, str) for key in source_ids):
        raise ValueError('삭제할 자료 목록을 확인하세요.')
    ids = set(source_ids)
    with store.db() as con:
        con.execute('BEGIN IMMEDIATE')
        if entire_library:
            current = {r[0] for r in con.execute('SELECT id FROM sources')}
            if ids != current:
                raise SourceConflict('자료 목록이 변경되었습니다. 최신 목록을 확인한 뒤 다시 삭제하세요.')
        elif len(ids) != 1 or not con.execute('SELECT 1 FROM sources WHERE id=?', (source_ids[0],)).fetchone():
            raise KeyError('이미 삭제된 자료입니다.')
        con.execute('CREATE TEMP TABLE removing (id TEXT PRIMARY KEY)')
        con.executemany('INSERT INTO removing VALUES (?)', [(key,) for key in ids])
        busy = con.execute("""
            SELECT 1 FROM jobs WHERE state IN ('queued','running') AND (
              target IN (SELECT id FROM removing) OR id IN (
                SELECT job_id FROM exam_job_sources WHERE source_id IN (SELECT id FROM removing)))
            LIMIT 1""").fetchone()
        if busy:
            raise SourceConflict('선택한 자료로 진행 중인 OCR·임베딩·출제 작업이 있습니다. 완료 후 삭제하세요.')
        candidates = referenced_files(con, True)
        # Failed/repeated OCR may create previews before any segment references them.
        previews = store.DATA / 'previews'
        if previews.resolve() == previews:
            candidates.update('previews/'+p.name for p in previews.iterdir()
                              if p.stem.split('-',1)[0] in ids)
        if candidates:
            candidates -= referenced_files(con, False)
            con.executemany('INSERT OR IGNORE INTO pending_source_cleanup VALUES (?)',
                            [(p,) for p in candidates if managed_path(p) is not None])
        con.execute('DELETE FROM segments WHERE source_id IN (SELECT id FROM removing)')
        con.execute('DELETE FROM source_revisions WHERE source_id IN (SELECT id FROM removing)')
        con.execute('DELETE FROM exam_job_sources WHERE source_id IN (SELECT id FROM removing)')
        con.execute("DELETE FROM jobs WHERE kind IN ('import','embed') AND target IN (SELECT id FROM removing)")
        con.execute('DELETE FROM sources WHERE id IN (SELECT id FROM removing)')
    return {'deleted': len(ids), 'cleanup_pending': clean_pending_files()}

