import json
from pathlib import Path

import pytest


def test_revision_roundtrip_and_outline_preserves_content(tmp_path):
    from studio_core.planning import new_document, save_document, load_document, apply_outline, saved_documents
    document = new_document()
    document['sections'][0]['body'] = '확정된 한국어 기획 내용'
    previous = save_document(tmp_path, document)
    before = previous.read_bytes()
    apply_outline(document, '1. 한 페이지 요약\n2. 새로운 기능')
    current = save_document(tmp_path, document)
    assert previous.read_bytes() == before
    assert current != previous
    assert load_document(tmp_path, current)['sections'][0]['body'] == '확정된 한국어 기획 내용'
    assert len(document['archived_sections']) == 7
    assert saved_documents(tmp_path) == [current]
    with pytest.raises(ValueError):
        load_document(tmp_path, tmp_path.parent/'other.json')
    with pytest.raises(ValueError):
        apply_outline(document, '중복\n중복')


def test_reference_role_and_prompt_budget():
    from studio_core.planning import new_document, planning_prompt, tokens
    document = new_document()
    document['idea'] = '패링 중심 액션 게임' * 5000
    document['confirmed'] = '플랫폼 PC, 방어 성공 시 반격' * 5000
    document['references'] = [{'name':'settings.pdf', 'pages':['SECRET_UNRELATED_WORLD '+('방어 규칙 '*4000)]}]
    system, prompt = planning_prompt(document, 'section', document['sections'][0])
    assert 'SECRET_UNRELATED_WORLD' not in prompt
    assert '새로운 제안' in system
    assert tokens(system+prompt) < 6500
    document['sections'][0]['body'] = '긴 첫 절의 본문 ' * 10000
    document['sections'][-1]['body'] = '마지막 절의 검증 기준'
    _, prompt = planning_prompt(document, 'review')
    assert '마지막 절의 검증 기준' in prompt
    document['reference_mode'] = '현재 프로젝트 자료'
    _, prompt = planning_prompt(document, 'section', document['sections'][0])
    assert '[settings.pdf 1쪽]' in prompt
    assert tokens(system+prompt) < 6500


def test_pdf_reference_and_safe_import():
    import pymupdf
    from studio_core.planning import extract_reference, new_document, import_document, encode_document
    pdf = pymupdf.open()
    pdf.new_page().insert_text((30, 40), 'Planning reference')
    reference = extract_reference('reference.pdf', pdf.tobytes())
    assert 'Planning reference' in reference['pages'][0]
    document = new_document()
    imported = import_document(encode_document(document))
    assert imported['id'] != document['id']
    document['id'] = '../../index'
    with pytest.raises(ValueError):
        import_document(json.dumps(document).encode())
    document = new_document()
    document['history'] = [{'unexpected':'invalid'}]
    with pytest.raises(ValueError):
        import_document(json.dumps(document).encode())


def test_failed_generation_preserves_body():
    from studio_core.planning import new_document, replace_body
    document = new_document()
    section = document['sections'][0]
    section['body'] = '사용자가 작성한 원문'
    with pytest.raises(ValueError):
        replace_body(document, section, ' ', 'test-model')
    assert section['body'] == '사용자가 작성한 원문'
    replace_body(document, section, '개선된 본문', 'test-model')
    assert document['history'][0]['body'] == '사용자가 작성한 원문'
    assert section['body'].startswith('[AI 제안]')
    replace_body(document, section, '# 한 페이지 요약\n\n수정된 본문', 'test-model')
    assert '# 한 페이지 요약' not in section['body']


def test_korean_pdf_long_tables_and_toc():
    import pymupdf
    from studio_core.planning import new_document
    from studio_core.planning_pdf import export_pdf
    if not Path('C:/Windows/Fonts/malgun.ttf').exists():
        pytest.skip('Korean Windows font fixture')
    document = new_document()
    document['title'] = '패링 액션 게임 기획서'
    document['sections'][0]['body'] = '[확정] 적의 공격을 막아 반격하는 게임이다.'
    document['sections'][1]['body'] = '### 전투 규칙\n\n| 조건 | 결과 |\n|---|---|\n'
    document['sections'][1]['body'] += '| 패링 | '+('충분히 긴 한국어 설명과 상세한 규칙. '*300)+' |\n'
    document['sections'][2]['body'] = '```flow\n적의 공격 예고\n방어 입력\n성공 판정\n반격 보상\n```'
    data = export_pdf(document)
    with pymupdf.open(stream=data, filetype='pdf') as pdf:
        text = '\n'.join(page.get_text() for page in pdf)
        assert len(pdf) >= 4
        assert '패링 액션 게임 기획서' in text
        assert '반격 보상' in text
        body_text = '\n'.join(page.get_text(clip=pymupdf.Rect(0, 50, page.rect.width, page.rect.height-50)) for page in pdf)
        body_text = ''.join(body_text.split()).replace('조건', '').replace('결과', '')
        assert body_text.count('충분히긴한국어설명과상세한규칙.') == 300
        assert len(pdf.get_toc()) == 8
        assert all(abs(page.rect.width-595.28) < 1 for page in pdf)
        for page in pdf:
            for word in page.get_text('words'):
                assert word[0] >= 0 and word[2] <= page.rect.width+1
