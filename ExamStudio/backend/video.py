import io
import math
import numpy as np
from PIL import Image
from . import models, store


def audio_samples(path):
    """Decode explicitly; avoids PyAV-version-specific metadata_errors keyword in Whisper."""
    import av
    values=[]
    with av.open(str(path)) as container:
        resampler=av.AudioResampler(format='s16',layout='mono',rate=16000)
        for frame in container.decode(audio=0):
            for converted in resampler.resample(frame):
                values.append(converted.to_ndarray().reshape(-1))
        for converted in resampler.resample(None):
            values.append(converted.to_ndarray().reshape(-1))
    if not values:
        raise ValueError('영상의 오디오 트랙을 읽지 못했습니다.')
    return np.concatenate(values).astype(np.float32)/32768.0


def extract_video(path, source_id, model, progress):
    import av
    import cv2
    from .extract import picture, chunks, VISION_SYSTEM
    models.require_model(model, vision=True)
    cap = cv2.VideoCapture(str(path))
    try:
        fps, frames = cap.get(cv2.CAP_PROP_FPS), cap.get(cv2.CAP_PROP_FRAME_COUNT)
        duration = frames / fps if fps > 0 else 0
        if not math.isfinite(duration) or not 0 < duration <= 3600:
            raise ValueError('영상은 재생 가능한 60분 이하 파일을 사용하세요.')
        rows = []
        with av.open(str(path)) as container:
            has_audio = bool(container.streams.audio)
        if has_audio:
            from faster_whisper import WhisperModel
            progress('영상 음성을 받아쓰는 중입니다. 첫 실행에는 음성 모델을 내려받습니다.')
            whisper = WhisperModel('small', device='cpu', compute_type='int8',
                                   download_root=str(store.DATA / 'models'))
            segments, info = whisper.transcribe(audio_samples(path), beam_size=3, vad_filter=True)
            for seg in segments:
                rows.extend(chunks(seg.text, {'start': seg.start, 'end': seg.end, 'mode': 'speech'}))
            del whisper
        # A documented sample, never claim analysis of every frame.
        count = min(12, max(1, math.ceil(duration / 30)))
        for i in range(count):
            second = min(duration - .05, (i + .5) * duration / count)
            progress(f'영상 화면 {i+1}/{count}개를 분석하는 중입니다. ({int(second)}초)')
            cap.set(cv2.CAP_PROP_POS_MSEC, second * 1000)
            ok, frame = cap.read()
            if not ok:
                raise ValueError('영상 화면을 읽지 못했습니다. MP4 형식으로 변환해 다시 추가하세요.')
            image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            buffer = io.BytesIO()
            image.save(buffer, 'JPEG')
            data, relative = picture(buffer.getvalue(), f'{source_id}-frame-{i}')
            text = models.complete(model, VISION_SYSTEM, '영상의 이 화면에 나타난 학습 내용을 기록하라.', data)
            rows.extend(chunks(text, {'start': second, 'end': second, 'mode': 'sampled_frame'}, relative))
        return rows
    finally:
        cap.release()
