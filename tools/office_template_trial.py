"""One-template Design RAG trial; keeps the Studio search index and source PPTX untouched."""
from pathlib import Path
import hashlib
from copy import deepcopy
from itertools import permutations
import json
import math
import sys
import zipfile

from pptx import Presentation
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.enum.shapes import MSO_SHAPE
from pptx.dml.color import RGBColor
from pptx.util import Pt

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "LocalStudyAI_Studio"))
from studio_core import office_ppt as office

NAME = "[블루] 다몬드 - 노션스타일 포트폴리오 템플릿.pptx"
EMBEDDER = "embeddinggemma:latest"
GENERATION_MODEL = "qwen3-vl:4b-instruct"
TOPIC = "작업표준서 검토 파일럿"
SOURCE = ("가상 검증 자료. 한국어 작업표준서와 베트남어 번역본의 숫자와 단위를 대조한다. "
          "준비 문서는 두 개다. 변경 위치를 기록하고 담당자의 승인을 받는다. "
          "수동 검토와 누락 건수를 비교할 계획이다. 실제 사업 실적은 아직 없다.")
ROLES = (
    "발표 표지, 발표 제목과 짧은 목적, 키워드 태그",
    "배경, 현재 문제점과 필요성, 간단한 근거 비교",
    "접근 방법, 순서가 있는 실행절차, 단계별 접근",
    "검증 계획, 평가 기준, 수동 검토와 누락 비교, 체크 항목",
    "다음 단계, 적용 시점, 담당자 승인과 이후 실행 계획",
)
# Manually validated editable slots in this specific template. Other pages are out of scope.
CARDS = {
    1: ("표지. 왼쪽 큰 제목, 작은 태그 3개와 우측 대형 라벨. 발표 목적 소개.", None),
    5: ("3열 시각 사례 비교, 작은 그림과 카드 제목 및 본문. 배경 사례, 세 가지 근거 비교나 방법 소개.",
        ((0,), (2,0), ((6,), (7,), (8,)), ((9,), (10,), (11,)))),
    10: ("좌측 큰 제목과 우측 3개 번호 카드 01, 02, 03. 순서가 있는 작업 방법과 핵심 단계.",
         ((0,), (2,), ((3,0,1), (3,2,1), (3,1,1)), None)),
    11: ("중앙 제목과 이미지, 하단 넓은 요약 텍스트. 한 가지 배경을 자세히 설명하거나 마무리 요약.",
         ((0,), (2,), ((4,),), None)),
    13: ("가운데 제목과 하단 3개의 블루 카드. 단계별 향후 실행 계획, 일의 순서와 다음 단계.",
         ((0,), (2,), ((3,0,1), (3,2,1), (3,1,1)), None)),
    14: ("상단 작은 제목과 2×2 넓은 카드 그리드. 평가 항목, 판단 기준, 검증 계획, 체크리스트 비교.",
         ((1,), (2,), ((4,0,0), (4,0,1), (4,1,0), (4,1,1)), None)),
}

def rank(deck):
    registry = office._local("/api/tags").get("models", [])
    info = next((x for x in registry if x.get("name") == EMBEDDER and x.get("size", 0) > 100_000_000), None)
    details = office._local("/api/show", {"model": EMBEDDER}) if info else {}
    if not info or "embedding" not in details.get("capabilities", []) or any(
        details.get(k) for k in ("remote_model", "remote_host", "remote")
    ):
        raise RuntimeError("Installed local EmbeddingGemma is unavailable")
    nums = list(CARDS)
    documents = ["title: 슬라이드 레이아웃 | text: " + CARDS[n][0] for n in nums]
    queries = ["task: search result | query: " + role + " / " + slide["title"] + " / " + " ".join(slide["points"])
               for role, slide in zip(ROLES, deck["slides"])]
    rows = office._local("/api/embed", {"model": EMBEDDER, "input": documents + queries, "truncate": False}).get("embeddings", [])
    if len(rows) != len(documents) + len(queries) or any(not row or len(row) != len(rows[0]) for row in rows):
        raise RuntimeError("Incomplete embedding response")
    def norm(row):
        total = math.sqrt(sum(x*x for x in row))
        if not total or not math.isfinite(total):
            raise RuntimeError("Invalid embedding")
        return [x/total for x in row]
    rows = [norm(x) for x in rows]
    vectors = dict(zip(nums, rows[:len(nums)]))
    # The cover is required. Rank all eligible interior layouts globally, without duplicates.
    scores = [{n: sum(x*y for x,y in zip(q, vectors[n])) for n in nums}
              for q in rows[len(nums):]]
    best = max(permutations(nums[1:], 4), key=lambda order: sum(scores[i+1][n] for i,n in enumerate(order)))
    return [1, *best], scores, vectors

def fill_cards(deck, order):
    # Each constrained draft sees only the supporting facts for its own slide.
    slots_by_role = {
       1: [("문서 범위","한국어 작업표준서와 베트남어 번역본 두 문서를 시험 대상으로 삼는다."),
           ("검토 목적","번역본의 숫자와 단위가 원문과 일치하는지 확인한다."),
           ("진행 상태","가상 자료를 쓰는 파일럿이며 실제 사업 실적은 아직 없다.")],
       2: [("원문 대조","한국어 원문과 베트남어 번역본의 숫자와 단위를 나란히 대조한다."),
           ("위치 기록","차이가 있는 항목을 문서의 변경 위치와 함께 기록한다."),
           ("담당자 승인","담당자가 변경 기록을 확인한 뒤 승인한다.")],
       3: [("비교 방식","같은 문서를 수동 방식과 파일럿 방식으로 각각 검토한다."),
           ("누락 건수","두 검토 방식에서 빠뜨린 항목 수를 비교할 계획이다."),
           ("수치와 단위","번역본의 수치와 단위를 원문에 대조한다."),
           ("변경 위치","차이가 발견된 위치가 기록되었는지 확인한다.")],
       4: [("자료 준비","가상 한국어 작업표준서와 베트남어 번역본 한 쌍을 준비한다."),
           ("검토 실행","두 문서로 수동 검토와 파일럿 검토를 실행한다."),
           ("결과 확인","담당자 승인 뒤 두 방식에서 기록된 누락 건수를 비교한다.")],
    }
    counts={5:3,10:3,11:1,13:3,14:4}
    result={}
    for i,n in enumerate(order[1:],1):
        selected=slots_by_role[i][:counts[n]]
        if n == 14 and len(selected)==3:
            selected += [("가상 자료","이 파일럿은 가상 자료로 먼저 검증하며 실제 실적이 아니다.")]
        schema={"type":"object","required":["points"],"additionalProperties":False,"properties":{
          "points":{"type":"array","minItems":len(selected),"maxItems":len(selected),
              "items":{"type":"string","minLength":1,"maxLength":49}}}}
        reply=office._local("/api/chat", {"model":GENERATION_MODEL, "messages":[
            {"role":"system","content":"입력 근거 배열의 각 원소를 같은 순서에서 한국어 한 문장으로 다듬어라. 원소를 합치거나 순서를 바꾸지 마라. 새로운 사실이나 수치는 추가하지 말고, 수행 예정인 것을 완료한 일로 쓰지 마라. 각 문장은 49자 이하. JSON만 반환."},
            {"role":"user","content":json.dumps([fact for _,fact in selected],ensure_ascii=False)}
        ],"format":schema,"stream":False,"think":False,"options":{"temperature":0.1,"num_ctx":4096,"num_predict":650}})
        points=json.loads(reply["message"]["content"])["points"]
        if len(points)!=len(selected):
            raise RuntimeError("Card count mismatch")
        checked=[office._text(p,49) for p in points]
        if len(set(checked))!=len(checked):
            raise RuntimeError("Duplicate card content")
        result[i]=[(label,point) for (label,_),point in zip(selected,checked)]
    return result

def at(slide, path):
    parts=slide.shapes
    for n in path[:-1]:
        parts=parts[n].shapes
    return parts[path[-1]]

def replace(shape, lines, limit=0):
    tf = shape.text_frame
    pars = list(tf.paragraphs)
    while len(pars) < len(lines):
        pars.append(tf.add_paragraph())
    for i,p in enumerate(pars):
        if i >= len(lines):
            p._p.getparent().remove(p._p)
            continue
        runs = list(p.runs)
        original = next((r for r in runs if r.text.strip()), None)
        # Keep the first visible run's template styling, not the original copy.
        if original is None:
            original = p.add_run()
        for r in runs:
            if r is not original:
                r._r.getparent().remove(r._r)
        for part in list(p._p):
            if part.tag.rsplit("}",1)[-1] in ("br", "fld"):
                p._p.remove(part)
        original.text = lines[i]
        if limit and (original.font.size is None or original.font.size.pt > limit):
            original.font.size = Pt(limit)
    tf.word_wrap = True
    tf.auto_size = MSO_AUTO_SIZE.NONE

def slots(d, order, deck, filled):
    original = list(d.slides)
    tags = ("문서 QA", "다국어", "파일럿")
    for i, n in enumerate(order):
        slide = original[n-1]
        info = deck["slides"][i]
        if n==1:
            replace(at(slide,(0,)), [deck["title"], "한·베 작업 지침 문서 QA"], 27)
            replace(at(slide,(1,)), ["PILOT"], 41)
            at(slide,(1,)).text_frame.word_wrap = False
            for j, tag in enumerate(tags,2):
                replace(at(slide,(j,)), [tag], 10)
            replace(at(slide,(5,0)), ["LocalStudyAI", "로컬 모델로 제작한 검토용 예제"], 12)
            for j in (2,1):
                icon=at(slide,(5,j))
                icon._element.getparent().remove(icon._element)
            continue
        nav, headline, body_boxes, separate = CARDS[n][1]
        replace(at(slide,nav), ["LOCALSTUDYAI    /    작업표준서 검토 파일럿"], 13)
        replace(at(slide,headline), [info["title"]], 25 if n in (10,11,13) else 19)
        cards = filled[i]
        if n==11:
            replace(at(slide,body_boxes[0]), [cards[0][1]], 13)
        elif separate:
            for j,(h,b) in enumerate(zip(body_boxes,separate)):
                replace(at(slide,h), [cards[j][0]], 15)
                replace(at(slide,b), [cards[j][1]], 12)
            # Remove irrelevant demo photos; preserve their template geometry and layering.
            panels=[at(slide,(j,)) for j in (3,4,5)]
            for photo in panels:
                panel=slide.shapes.add_shape(MSO_SHAPE.RECTANGLE,photo.left,photo.top,photo.width,photo.height)
                panel.fill.solid()
                panel.fill.fore_color.rgb=RGBColor.from_string("E9EFFB")
                panel.line.fill.background()
                photo._element.addprevious(panel._element)
                photo._element.getparent().remove(photo._element)
        else:
            for j, loc in enumerate(body_boxes):
                box = at(slide,loc)
                replace(box, list(cards[j]), 13)
                if n == 10:
                    box.height += Pt(18)
                    for para in box.text_frame.paragraphs:
                        para.line_spacing = 1.15
                        para.space_after = Pt(4)
    ids = d.slides._sldIdLst
    entries = list(ids)
    assert len(entries) == len(original)
    keep = {n-1 for n in order}
    for i, entry in enumerate(entries):
        if i not in keep:
            d.part.drop_rel(entry.rId)
            ids.remove(entry)
    for n in order:
        ids.append(entries[n-1])

def main():
    root=Path(__file__).resolve().parents[1]
    source=Path.home() / "Downloads" / NAME
    if not source.is_file():
        raise FileNotFoundError(source)
    original=hashlib.sha256(source.read_bytes()).hexdigest()
    d=Presentation(source)
    if len(d.slides)!=15 or d.slides[0].shapes[1].text.strip()!="PORTFOLIO":
        raise RuntimeError("Template version does not match the verified slot mapping")
    out=root / "planning" / "exports"
    dest=out / "LocalStudyAI-DesignRAG-Pilot-Final.pptx"
    report=out / "LocalStudyAI-DesignRAG-Pilot-Final.json"
    if dest.exists() or report.exists():
        raise FileExistsError("Use a fresh destination for another trial")
    deck=office.generate(TOPIC,SOURCE,GENERATION_MODEL)
    order,scores,vectors=rank(deck)
    print("source-slide-order",order,"vector-dimensions",len(vectors[1]),flush=True)
    filled=fill_cards(deck,order)
    slots(d,order,deck,filled)
    for rid, rel in list(d.part.package._rels.items()):
        if rel.reltype.endswith("/thumbnail"):
            d.part.package._rels.pop(rid)
    d.core_properties.title=deck["title"]
    d.core_properties.author="LocalStudyAI Studio"
    d.core_properties.subject="Local Design RAG template trial"
    d.core_properties.keywords=""
    d.core_properties.comments=""
    from io import BytesIO
    blob=BytesIO()
    d.save(blob)
    with zipfile.ZipFile(blob) as z:
        if z.testzip() is not None:
            raise RuntimeError("Corrupt PPTX")
        for name in z.namelist():
            lo=name.lower()
            if any(x in lo for x in ("/embeddings/","/comments/","customxml","vbaproject","activex")):
                raise RuntimeError("Unexpected embedded or shared data: "+name)
            if name.endswith((".xml",".rels")):
                raw=z.read(name)
                if any(x in raw for x in (b"010-1234-5678",b"pptppt@naver.com",b'TargetMode="External"')):
                    raise RuntimeError("Retained sample contact info or external link")
    blob.seek(0)
    checked=Presentation(blob)
    assert len(checked.slides)==5 and hashlib.sha256(source.read_bytes()).hexdigest()==original
    with dest.open("xb") as f:
        f.write(blob.getvalue())
    record={"template_sha256":original, "embedding_model":EMBEDDER, "generation_model":GENERATION_MODEL,
            "source_slide_order":order,"layout_descriptions":{n:CARDS[n][0] for n in CARDS},
            "similarities":scores,"layout_embeddings":vectors,"filled_cards":filled,"deck":deck}
    with report.open("x",encoding="utf-8") as f:
        json.dump(record,f,ensure_ascii=False,indent=2)
    print("PPTX",dest,flush=True)

if __name__=="__main__":
    main()
