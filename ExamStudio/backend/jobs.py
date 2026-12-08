import logging
from time import monotonic
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore
from . import store

POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix='exam-worker')
SLOTS = BoundedSemaphore(8)


def update(job_id, state, message):
    with store.db() as con:
        con.execute('UPDATE jobs SET state=?,message=? WHERE id=?', (state, message, job_id))


def start(kind, target, operation, *, source_ids=()):
    if not SLOTS.acquire(blocking=False):
        raise ValueError('처리 대기열이 가득 찼습니다. 진행 중인 작업이 끝난 뒤 다시 시도하세요.')
    job_id = store.uid()
    try:
        with store.db() as con:
            con.execute('BEGIN IMMEDIATE')
            inputs = source_ids if kind == 'exam' else (target,)
            for source_id in inputs:
                if not con.execute('SELECT 1 FROM sources WHERE id=?', (source_id,)).fetchone():
                    raise ValueError('삭제된 자료입니다. 자료 목록을 새로 확인하세요.')
            if kind == 'exam':
                con.executemany('INSERT INTO exam_job_sources VALUES (?,?)',
                                [(job_id, source_id) for source_id in inputs])
            if con.execute("SELECT 1 FROM jobs WHERE target=? AND state IN ('queued','running')", (target,)).fetchone():
                raise ValueError('이 자료는 이미 처리 중입니다.')
            con.execute('INSERT INTO jobs VALUES (?,?,?,?,?,?)',
                        (job_id, kind, target, 'queued', '처리를 기다리는 중입니다.', store.now()))
    except Exception:
        SLOTS.release()
        raise

    def run():
        started = monotonic()
        logger = logging.getLogger('uvicorn.error')
        def report(text):
            update(job_id, 'running', text)
            logger.info('[%s %s +%.1f초] %s', kind, job_id[:8], monotonic()-started, text)

        try:
            report('작업을 시작합니다.')
            operation(report)
            update(job_id, 'done', '완료되었습니다.')
            logger.info('[%s %s +%.1f초] 완료', kind, job_id[:8], monotonic()-started)
        except Exception as exc:
            message = str(exc) if isinstance(exc, (ValueError, RuntimeError)) else '처리 중 오류가 발생했습니다. 자료 형식과 모델을 확인한 뒤 다시 시도하세요.'
            logger.exception('[%s %s] 작업 실패', kind, job_id[:8])
            update(job_id, 'error', message)
            if kind in ('import', 'embed'):
                store.status(target, 'error', message)
        finally:
            SLOTS.release()
    POOL.submit(run)
    return {'job_id': job_id, 'target': target}
