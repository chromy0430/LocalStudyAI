"""Local Korean OCR. Preserve geometry and uncertainty, never generate missing text."""
import io
import os
import re
from functools import lru_cache
from threading import RLock
import cv2
import numpy as np
from PIL import Image
from . import store
from .text_units import split_text

LOCK = RLock()
LOW_SCORE = 0.84
MIN_TOKEN_SCORE = 0.36


@lru_cache(maxsize=1)
def engine():
    os.environ['PADDLE_PDX_CACHE_HOME'] = str(store.DATA / 'models/paddleocr')
    os.environ.setdefault('PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK', 'True')
    from paddleocr import PaddleOCR
    threads = min(8, max(4, os.cpu_count() or 4))
    return PaddleOCR(
        use_doc_orientation_classify=True,
        use_doc_unwarping=False,
        use_textline_orientation=False,
        device='cpu',
        enable_mkldnn=False,
        cpu_threads=threads,
        text_detection_model_name='PP-OCRv5_server_det',
        text_recognition_model_name='korean_PP-OCRv5_mobile_rec',
        text_det_limit_side_len=2200,
        text_det_limit_type='max',
        text_rec_score_thresh=0.30,
    )


def enhance_for_ocr(bgr):
    """Lift text contrast inside shaded boxes and dark page corners without amplifying paper grain."""
    h, w = bgr.shape[:2]
    lab = cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB)
    l_chan, a_chan, b_chan = cv2.split(lab)
    sigma = max(25.0, min(h, w) / 40.0)
    bg = cv2.GaussianBlur(l_chan, (0, 0), sigma)
    norm_l = cv2.divide(l_chan, np.maximum(bg, 40), scale=238)
    norm_l = cv2.GaussianBlur(norm_l, (3, 3), 0.55)
    blended_l = cv2.addWeighted(norm_l, 0.65, l_chan, 0.35, 0)
    return cv2.cvtColor(cv2.merge([blended_l, a_chan, b_chan]), cv2.COLOR_LAB2BGR)


def find_spread_gutter(bgr):
    """Detect a central book spine gutter on wide two-page textbook spreads."""
    h, w = bgr.shape[:2]
    if w / max(h, 1) < 1.18 or w < 1100:
        return None
    gray = cv2.cvtColor(bgr[int(h * 0.12):int(h * 0.88), :], cv2.COLOR_BGR2GRAY)
    grad_x = np.abs(cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3))
    grad_y = np.abs(cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3))
    stroke = (grad_x + grad_y > 48).astype(np.float32)
    profile = stroke.mean(axis=0)
    win = max(9, int(w * 0.014) | 1)
    smooth = np.convolve(profile, np.ones(win, dtype=np.float32) / win, mode='same')

    left_med = float(np.median(smooth[int(w * 0.12):int(w * 0.40)]))
    right_med = float(np.median(smooth[int(w * 0.60):int(w * 0.88)]))
    page_density = max(min(left_med, right_med), 1e-4)

    c0, c1 = int(w * 0.43), int(w * 0.57)
    center_slice = smooth[c0:c1]
    if center_slice.size == 0:
        return None
    best_offset = int(np.argmin(center_slice))
    min_density = float(center_slice[best_offset])
    if min_density <= max(0.012, page_density * 0.42):
        return c0 + best_offset
    return None


def columns(lines, width, height):
    """Split only when two substantial text groups leave a consistent central gutter."""
    if width / max(height, 1) < 1.15 or len(lines) < 12:
        return [('전체', lines)]
    candidates = []
    for fraction in np.linspace(0.4, 0.6, 17):
        cut = width * fraction
        left = [x for x in lines if x['box'][2] <= cut]
        right = [x for x in lines if x['box'][0] >= cut]
        crossing = len(lines) - len(left) - len(right)
        if min(len(left), len(right)) >= 5 and crossing / len(lines) < 0.12:
            candidates.append((crossing, abs(fraction - 0.5), cut))
    if not candidates:
        return [('전체', lines)]
    cut = min(candidates)[2]
    return [
        ('왼쪽', [x for x in lines if (x['box'][0] + x['box'][2]) / 2 < cut]),
        ('오른쪽', [x for x in lines if (x['box'][0] + x['box'][2]) / 2 >= cut]),
    ]


def _line_geometry(item):
    box = item['box']
    poly = item.get('poly')
    if poly is not None and len(poly) == 4:
        pts = np.asarray(poly, dtype=np.float32)
        left_pt = (pts[0] + pts[3]) / 2.0
        right_pt = (pts[1] + pts[2]) / 2.0
        h = max(
            float(np.linalg.norm(pts[3] - pts[0])),
            float(np.linalg.norm(pts[2] - pts[1])),
            1.0,
        )
        lx, ly = float(left_pt[0]), float(left_pt[1])
        rx, ry = float(right_pt[0]), float(right_pt[1])
    else:
        lx, rx = float(box[0]), float(box[2])
        ly = ry = float((box[1] + box[3]) / 2.0)
        h = max(float(box[3] - box[1]), 1.0)
    span = max(rx - lx, h)
    slope = float(np.clip((ry - ly) / span, -0.35, 0.35))
    return lx, ly, rx, ry, h, slope


def filter_margin_folios(lines, page_x0, page_x1):
    """Exclude isolated outer book-trim page tabs (e.g. '148', '149', '복습 7') from body prose."""
    pw = max(page_x1 - page_x0, 1.0)
    if len(lines) < 8:
        return lines
    kept = []
    for item in lines:
        text = item['text'].strip()
        bw = item['box'][2] - item['box'][0]
        rel_x0 = (item['box'][0] - page_x0) / pw
        rel_x1 = (item['box'][2] - page_x0) / pw
        in_outer_trim = rel_x1 < 0.055 or rel_x0 > 0.945
        if in_outer_trim and bw < pw * 0.085 and len(text) <= 8:
            continue
        if len(text) <= 2 and item['score'] < 0.48 and not re.search(r'[가-힣0-9①-⑳㉠-㉭OXox]', text):
            continue
        kept.append(item)
    return kept or lines


def reading_rows(lines):
    """Combine fragments along curved or slanted baselines in natural reading order."""
    enriched = []
    for item in lines:
        lx, ly, rx, ry, h, slope = _line_geometry(item)
        enriched.append({
            **item,
            '_lx': lx,
            '_ly': ly,
            '_rx': rx,
            '_ry': ry,
            '_h': h,
            '_slope': slope,
            '_cy': (ly + ry) / 2.0,
        })

    # Sort primarily by left-edge vertical anchor so curved lines start from their left head.
    enriched.sort(key=lambda x: (x['_ly'], x['_lx']))
    rows = []
    for item in enriched:
        best_idx = None
        best_dist = None
        for idx, row in enumerate(rows):
            ref_h = max(item['_h'], row['height'])
            # Candidate continues to the right of the row's current tail: project along curved slope.
            rightmost = max(row['lines'], key=lambda x: x['_rx'])
            leftmost = min(row['lines'], key=lambda x: x['_lx'])
            if item['_lx'] >= rightmost['_rx'] - 0.85 * ref_h:
                dx = item['_lx'] - rightmost['_rx']
                avg_slope = 0.65 * rightmost['_slope'] + 0.35 * item['_slope']
                expected_ly = rightmost['_ry'] + avg_slope * dx
                dist = abs(item['_ly'] - expected_ly)
                limit = 0.64 * ref_h
            elif item['_rx'] <= leftmost['_lx'] + 0.85 * ref_h:
                dx = leftmost['_lx'] - item['_rx']
                avg_slope = 0.65 * item['_slope'] + 0.35 * leftmost['_slope']
                expected_ry = leftmost['_ly'] - avg_slope * dx
                dist = abs(item['_ry'] - expected_ry)
                limit = 0.64 * ref_h
            else:
                dist = abs(item['_cy'] - row['center'])
                limit = 0.45 * ref_h

            if dist <= limit and (best_dist is None or dist < best_dist):
                best_dist = dist
                best_idx = idx

        if best_idx is not None:
            target = rows[best_idx]
            target['lines'].append(item)
            target['center'] = float(np.mean([x['_cy'] for x in target['lines']]))
            target['left_y'] = float(min(row_x['_lx'] for row_x in target['lines']) and
                                     min(target['lines'], key=lambda x: x['_lx'])['_ly'])
            target['height'] = float(np.median([x['_h'] for x in target['lines']]))
        else:
            rows.append({
                'center': item['_cy'],
                'left_y': item['_ly'],
                'height': item['_h'],
                'lines': [item],
            })

    rows.sort(key=lambda r: r['left_y'])
    output = []
    for row in rows:
        parts = sorted(row['lines'], key=lambda x: x['_lx'])
        text = ' '.join(x['text'] for x in parts)
        scores = [x['score'] for x in parts]
        box = [
            min(x['box'][0] for x in parts),
            min(x['box'][1] for x in parts),
            max(x['box'][2] for x in parts),
            max(x['box'][3] for x in parts),
        ]
        output.append({
            'text': text,
            'score': min(scores),
            'center': row['left_y'],
            'height': row['height'],
            'box': box,
        })
    return output


def make_segments(region_groups, width, height, locator, preview, angle):
    segments = []
    for region, group, page_x0, page_x1 in region_groups:
        cleaned = filter_margin_folios(group, page_x0, page_x1)
        ordered = reading_rows(cleaned)
        blocks = []
        block = []
        for row in ordered:
            new_question = bool(
                re.match(r'^\s*(?:\[\d{1,3}(?:[-~–]\d{1,3})?\]|\d{1,3}[.)])', row['text'])
            )
            gap = bool(
                block and row['center'] - block[-1]['center'] > 2.5 * max(row['height'], block[-1]['height'])
            )
            if block and (new_question or gap or sum(len(x['text']) for x in block) > 900):
                blocks.append(block)
                block = []
            block.append(row)
        if block:
            blocks.append(block)

        for block in blocks:
            uncertain = [x['text'] for x in block if x['score'] < LOW_SCORE]
            text = '\n'.join(x['text'] for x in block)
            block_box = [
                round(min(x['box'][0] for x in block), 1),
                round(min(x['box'][1] for x in block), 1),
                round(max(x['box'][2] for x in block), 1),
                round(max(x['box'][3] for x in block), 1),
            ]
            min_score = round(min(x['score'] for x in block), 3)
            avg_score = round(sum(x['score'] for x in block) / len(block), 3)
            pieces = split_text(text)
            for piece in pieces:
                segments.append({
                    'text': piece,
                    'image': preview,
                    '_crop_box': block_box if len(pieces) == 1 else None,
                    'locator': {
                        **locator,
                        'mode': 'korean_ocr',
                        'region': region,
                        'rotation': angle,
                        'ocr_score': avg_score,
                        'min_line_score': min_score,
                        'uncertain_lines': uncertain,
                        'reviewed': False,
                    },
                })
    return segments


def _extract_lines(result, offset_x=0.0):
    lines = []
    polys = result.get('rec_polys')
    if polys is None or len(polys) != len(result['rec_texts']):
        polys = [None] * len(result['rec_texts'])
    for text, score, box, poly in zip(
        result['rec_texts'], result['rec_scores'], result['rec_boxes'], polys, strict=True
    ):
        text = text.strip()
        score_f = float(score)
        if not text or score_f < MIN_TOKEN_SCORE:
            continue
        bx = [
            float(box[0]) + offset_x,
            float(box[1]),
            float(box[2]) + offset_x,
            float(box[3]),
        ]
        shifted_poly = None
        if poly is not None:
            pts = np.asarray(poly, dtype=np.float32).copy()
            pts[:, 0] += offset_x
            shifted_poly = pts.tolist()
        lines.append({'text': text, 'score': score_f, 'box': bx, 'poly': shifted_poly})
    return lines


def _orient_upright(bgr, rotation):
    """Resolve document orientation once so subsequent page splitting operates on upright coordinates."""
    if rotation != 'auto':
        return bgr, int(rotation)
    h, w = bgr.shape[:2]
    scale = min(1.0, 960.0 / max(h, w))
    probe = cv2.resize(bgr, (max(1, int(w * scale)), max(1, int(h * scale)))) if scale < 1.0 else bgr
    with LOCK:
        res = next(iter(engine().doc_preprocessor([probe])))
    angle = int(res.get('angle', 0) or 0)
    if angle == 90:
        bgr = cv2.rotate(bgr, cv2.ROTATE_90_COUNTERCLOCKWISE)
    elif angle == 180:
        bgr = cv2.rotate(bgr, cv2.ROTATE_180)
    elif angle == 270:
        bgr = cv2.rotate(bgr, cv2.ROTATE_90_CLOCKWISE)
    return bgr, angle


def transcribe(payload, source_id, locator, progress, rotation='auto', model='', refine=True):
    if rotation not in ('auto', '0', '90', '180', '270'):
        raise ValueError('사진 방향은 자동·0·90·180·270도 중에서 선택하세요.')
    with Image.open(io.BytesIO(payload)) as original:
        if original.width * original.height > 40_000_000:
            raise ValueError('사진은 4천만 화소 이하로 나누어 주세요.')
        image = original.convert('RGB')
    if rotation not in ('auto', '0'):
        image = image.rotate(-int(rotation), expand=True)

    raw_bgr = np.asarray(image)[:, :, ::-1].copy()
    progress('OCR 모델 준비 중 · 첫 사진은 모델을 메모리에 불러옵니다.')
    with LOCK:
        reader = engine()
    progress('사진에서 페이지 경계를 확인하는 중…')

    height, width = raw_bgr.shape[:2]
    gutter = find_spread_gutter(raw_bgr) if rotation in ('auto', '0') else None
    upright_bgr = raw_bgr
    angle = 0 if rotation == 'auto' else int(rotation)
    pre_oriented = gutter is not None

    region_groups = []
    if gutter is not None:
        overlap = int(width * 0.008)
        left_end = min(width, gutter + overlap)
        right_start = max(0, gutter - overlap)
        halves = [
            ('왼쪽', upright_bgr[:, :left_end], 0.0, 0.0, float(gutter)),
            ('오른쪽', upright_bgr[:, right_start:], float(right_start), float(gutter), float(width)),
        ]
        all_lines = []
        for idx, (region_name, sub_bgr, offset_x, px0, px1) in enumerate(halves, 1):
            progress(f'{region_name} 페이지 {idx}/2 · 이미지 대비 보정 중…')
            enh = enhance_for_ocr(sub_bgr)
            progress(f'{region_name} 페이지 {idx}/2 · CPU에서 글자 위치와 내용을 인식하는 중…')
            with LOCK:
                res = next(iter(reader.predict(enh, use_doc_orientation_classify=False)))
            page_lines = _extract_lines(res, offset_x=offset_x)
            # Deduplicate boxes whose center sits on the opposite side of the true gutter.
            if region_name == '왼쪽':
                page_lines = [x for x in page_lines if (x['box'][0] + x['box'][2]) / 2.0 < gutter]
            else:
                page_lines = [x for x in page_lines if (x['box'][0] + x['box'][2]) / 2.0 >= gutter]
            all_lines.extend(page_lines)
            region_groups.append((region_name, page_lines, px0, px1))
        processed_bgr = upright_bgr
    else:
        progress('사진 1/1 · 이미지 대비 보정 중…')
        enh = enhance_for_ocr(upright_bgr)
        progress('사진 1/1 · CPU에서 글자 위치와 내용을 인식하는 중…')
        with LOCK:
            res = next(iter(reader.predict(enh, use_doc_orientation_classify=not pre_oriented)))
        if not pre_oriented:
            processed_bgr = res['doc_preprocessor_res']['output_img']
            angle = int(res['doc_preprocessor_res'].get('angle', 0) or 0)
            height, width = processed_bgr.shape[:2]
        else:
            processed_bgr = upright_bgr
        all_lines = _extract_lines(res, offset_x=0.0)
        for reg_name, reg_lines in columns(all_lines, width, height):
            px0 = 0.0 if reg_name != '오른쪽' else width * 0.48
            px1 = width if reg_name != '왼쪽' else width * 0.52
            region_groups.append((reg_name, reg_lines, px0, px1))

    progress(f'인식 후보 {len(all_lines)}줄 · 신뢰도를 확인하고 문단을 정리하는 중…')
    readable = sum(len(x['text']) for x in all_lines if x['score'] >= 0.75)
    if readable < 24:
        raise ValueError(
            '읽을 수 있는 글자가 부족합니다. 사진 방향·해상도를 확인하거나 그림 설명 모드를 선택하세요.'
        )

    upright_rgb = processed_bgr[:, :, ::-1]
    preview = f'previews/{source_id}-ocr-{store.uid()}.jpg'
    im = Image.fromarray(upright_rgb)
    im.thumbnail((1800, 1800))
    im.save(store.DATA / preview, quality=92)

    segments = make_segments(region_groups, width, height, locator, preview, int(angle))

    if refine and model:
        from .ocr_refine import refine_segments
        segments = refine_segments(upright_rgb, segments, model, progress)

    for seg in segments:
        seg.pop('_crop_box', None)
    return segments
