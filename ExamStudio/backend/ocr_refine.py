"""Targeted cropped-block VLM proofreading for Korean OCR with anti-hallucination guardrails."""
from difflib import SequenceMatcher
import io
import re
from PIL import Image
from . import models

REFINE_SYSTEM = (
    '한국어 교재·시험지 OCR 정밀 교정기다. 이미지 조각을 직접 보고 [OCR 초안]에서 잘못 인식된 '
    '한글 자모, 원문자 기호(㉠㉡㉢㉣, ①②③④⑤), 손글씨, 문장 부호만 이미지에 실제로 적힌 글자로 고친다. '
    '규칙: 1) 이미지에 없는 문장·설명을 절대 추가하지 않는다. '
    '2) 빈칸 문제를 임의로 풀거나 정답을 추측하지 않는다(손글씨가 적혀 있으면 적힌 글자만 그대로 옮긴다). '
    '3) 줄바꿈과 문항 번호 구조를 유지하고 교정된 본문만 그대로 출력한다.'
)

# Patterns that frequently signal mobile-OCR character confusion even when score looks high.
SUSPICIOUS_RE = re.compile(
    r'(?:[가-힣]\d[가-힣])'          # e.g. 대전7가지 -> 대전까지
    r'|(?:[⑥-⑳]\s*에\b)'            # e.g. 17.⑦에 -> 17.㉠에
    r'|(?:\(\s*[71]\s*[-)]?)'        # e.g. ( 7 -) -> ( ㉠ )
    r'|(?:(?:^|\s)[ㄱ-ㅎㅏ-ㅣ](?:\s|$))'
    r'|(?:_[가-힣]|[가-힣]_)'
)

MAX_REFINED_BLOCKS = 8


def _compact(text):
    return re.sub(r'\s+', '', text or '')


def needs_refinement(segment):
    box = segment.get('_crop_box')
    if not box:
        return False, 1.0
    loc = segment.get('locator', {})
    min_score = float(loc.get('min_line_score', loc.get('ocr_score', 1.0)))
    avg_score = float(loc.get('ocr_score', 1.0))
    text = segment.get('text', '')
    suspicious = bool(SUSPICIOUS_RE.search(text))
    if suspicious:
        return True, min_score - 0.25
    if min_score < 0.915 or avg_score < 0.94:
        return True, min_score
    return False, min_score


def crop_jpeg(upright_rgb, box, max_width=1440):
    h, w = upright_rgb.shape[:2]
    x1, y1, x2, y2 = box
    bh = max(y2 - y1, 16.0)
    pad_x = max(16, min(36, int(bh * 0.25)))
    pad_y = max(8, min(18, int(bh * 0.08)))
    cx1 = max(0, int(x1) - pad_x)
    cy1 = max(0, int(y1) - pad_y)
    cx2 = min(w, int(x2) + pad_x)
    cy2 = min(h, int(y2) + pad_y)
    if cx2 - cx1 < 16 or cy2 - cy1 < 12:
        return None
    crop = Image.fromarray(upright_rgb[cy1:cy2, cx1:cx2])
    if crop.width > max_width:
        ratio = max_width / crop.width
        crop = crop.resize((max_width, max(12, int(crop.height * ratio))), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    crop.save(buf, format='JPEG', quality=92)
    return buf.getvalue()


def clean_candidate(raw):
    text = (raw or '').strip()
    text = re.sub(r'^```(?:text|markdown|ko)?\s*', '', text)
    text = re.sub(r'\s*```$', '', text).strip()
    text = re.sub(r'^\[(?:OCR\s*초안|교정\s*본문|교정\s*결과)\]\s*', '', text).strip()
    return text


def accept_refinement(draft, candidate):
    """Reject hallucinations or structural drift while allowing character and symbol fixes."""
    cand = clean_candidate(candidate)
    if not cand:
        return None
    if '위 초안을 이미지와' in cand or '오탈자와 기호만 교정한' in cand:
        return None

    c_draft = _compact(draft)
    c_cand = _compact(cand)
    if not c_draft or not c_cand:
        return None
    if c_draft == c_cand and cand.strip() == draft.strip():
        return draft.strip()

    ratio_len = len(c_cand) / len(c_draft)
    min_len_ratio = 0.50 if len(c_draft) < 25 else 0.65
    max_len_ratio = 1.60 if len(c_draft) < 25 else 1.35
    if not (min_len_ratio <= ratio_len <= max_len_ratio):
        return None

    # Preserve leading question number if present in OCR draft (e.g. '17.', '[16-18]').
    lead = re.match(r'^\s*(\[\d{1,3}(?:[-~–]\d{1,3})?\]|\d{1,3}[.)])', draft)
    if lead:
        digits = re.findall(r'\d+', lead.group(1))
        cand_head = cand[: max(16, len(lead.group(0)) + 6)]
        if any(d not in cand_head for d in digits):
            return None

    sim = SequenceMatcher(None, c_draft, c_cand).ratio()
    min_sim = 0.44 if len(c_draft) < 24 else 0.58
    if sim < min_sim:
        return None
    return cand


def refine_segments(upright_rgb, segments, model, progress):
    if not models.supports_vision(model):
        return segments

    targets = []
    for idx, seg in enumerate(segments):
        flag, priority = needs_refinement(seg)
        if flag:
            targets.append((priority, idx))
    if not targets:
        return segments

    targets.sort(key=lambda x: x[0])
    chosen_indices = [idx for _, idx in targets[:MAX_REFINED_BLOCKS]]

    for step, idx in enumerate(chosen_indices, 1):
        seg = segments[idx]
        crop_bytes = crop_jpeg(upright_rgb, seg['_crop_box'])
        if not crop_bytes:
            continue
        progress(f'불확실한 한글 구간을 비전 모델로 정밀 검독하는 중 ({step}/{len(chosen_indices)})…')
        draft = seg['text']
        prompt = (
            f'[OCR 초안]\n{draft}\n\n'
            '위 초안을 이미지 조각과 글자 단위로 대조해 오인식된 한글·기호·손글씨만 고친 본문을 그대로 출력하라.'
        )
        try:
            reply = models.complete_vision_line(model, REFINE_SYSTEM, prompt, crop_bytes)
        except Exception:
            # Never fail the entire document extraction if a local/remote vision model times out.
            break
        accepted = accept_refinement(draft, reply)
        if accepted and accepted != draft:
            seg['locator'] = {
                **seg['locator'],
                'vlm_refined': True,
                'uncertain_lines': [],
            }
            seg['text'] = accepted
    return segments
