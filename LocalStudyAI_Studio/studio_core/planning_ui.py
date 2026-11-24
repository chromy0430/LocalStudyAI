"""Dedicated planning workspace. Document state survives navigation independently of widgets."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import uuid

import streamlit as st

from .common import ROOT, safe_upload_name
from .planning import (new_document, now, save_document, saved_documents, load_document,
                       import_document, encode_document, extract_reference, apply_outline,
                       replace_body, planning_prompt, document_markdown)
from .planning_pdf import blocks, export_pdf
from .providers import stream_answer


def changed(document, target, name, key):
    target[name] = st.session_state[key]
    document['updated'] = now()
    st.session_state['planning_dirty'] = True


def field(document, target, name, label, prefix, multiline=False, **options):
    key = prefix + name
    if key not in st.session_state:
        st.session_state[key] = target[name]
    widget = st.text_area if multiline else st.text_input
    if not multiline:
        options.setdefault('max_chars', 32 if name == 'version' else 200 if name == 'author' else 160)
    return widget(label, key=key, on_change=changed,
                  args=(document, target, name, key), **options)


def activate(document, directory):
    previous = st.session_state.get('planning_document')
    if previous and st.session_state.get('planning_dirty'):
        save_document(directory, previous)
    st.session_state['planning_document'] = document
    st.session_state['planning_epoch'] = uuid.uuid4().hex
    st.session_state['planning_dirty'] = False


def request_text(document, task, provider, model, api_key, section=None):
    system, user = planning_prompt(document, task, section)
    with st.status('기획서 작성 중…', expanded=True) as progress:
        response = st.write_stream(stream_answer(provider, model, system, user, [], gemini_key=api_key))
        if not isinstance(response, str) or not response.strip():
            raise ValueError('사용할 수 있는 답변이 없습니다. 모델 응답을 확인하세요.')
        progress.update(label='작성 완료', state='complete', expanded=False)
    return response


def document_toolbar(document, directory):
    left, right = st.columns(2)
    with left:
        if st.button('기획서 저장', key='planning_save', type='primary', width='stretch'):
            try:
                path = save_document(directory, document)
                st.session_state['planning_dirty'] = False
                st.success('새 버전으로 저장했습니다.')
                st.caption(str(path))
            except (OSError, ValueError) as exc:
                st.error(str(exc))
    with right:
        if st.button('새 기획서', key='planning_new', width='stretch'):
            try:
                activate(new_document(), directory)
                st.rerun()
            except (OSError, ValueError) as exc:
                st.error(f'현재 기획서 저장을 확인하세요. {exc}')
    st.caption('문서를 바꿀 때 편집 중인 내용도 새 버전으로 저장합니다. 저장된 버전은 프로젝트 폴더에 남습니다.')
    with st.expander('저장한 기획서 열기 · JSON 가져오기'):
        revisions = saved_documents(directory)
        labels = {}
        for path in revisions:
            try:
                saved = load_document(directory, path)
                labels[str(path)] = f'{saved["title"]} · v{saved["version"]} · {saved.get("updated", "")}'
            except (ValueError, OSError):
                continue
        selected = st.selectbox('저장한 문서', list(labels), format_func=labels.get,
                                index=None, placeholder='저장한 문서를 선택하세요', key='planning_saved')
        if st.button('선택 문서 열기', disabled=selected is None):
            try:
                activate(load_document(directory, selected), directory)
                st.rerun()
            except (OSError, ValueError) as exc:
                st.error(str(exc))
        imported = st.file_uploader('편집용 기획서 JSON', type=['json'], key='planning_import')
        if st.button('JSON을 새 문서로 열기', disabled=imported is None):
            try:
                activate(import_document(imported.getvalue()), directory)
                st.rerun()
            except (ValueError, OSError) as exc:
                st.error(str(exc))


def reference_editor(document, prefix):
    with st.expander('참고 자료와 작성 규칙'):
        key = prefix + 'reference_mode'
        if key not in st.session_state:
            st.session_state[key] = document['reference_mode']
        st.radio('자료 사용 방식', ['구성 참고', '현재 프로젝트 자료'], key=key,
                 on_change=changed, args=(document, document, 'reference_mode', key))
        st.caption('구성 참고는 문서 구성 규칙을 사용합니다. 현재 프로젝트 자료를 선택하면 관련 본문 발췌를 AI에 전달합니다.')
        uploads = st.file_uploader('PDF·Markdown·텍스트 참고 자료', type=['pdf', 'md', 'txt'],
                                   accept_multiple_files=True, key='planning_references')
        use_examples = st.button('예시 PDF 2개 불러오기', key='planning_examples')
        add_uploads = st.button('선택한 참고 자료 추가', disabled=not uploads)
        if use_examples or add_uploads:
            try:
                if use_examples:
                    downloads = Path.home() / 'Downloads'
                    sources = [(name, (downloads/name).read_bytes()) for name in ['기획서.pdf', '상세설정.pdf']]
                else:
                    sources = [(file.name, file.getvalue()) for file in uploads]
                references = {reference['name']: reference for reference in document['references']}
                for name, data in sources:
                    references[name] = extract_reference(name, data)
                if len(references) > 8:
                    raise ValueError('참고 자료는 최대 8개입니다.')
                document['references'] = list(references.values())
                document['updated'] = now()
                st.session_state['planning_dirty'] = True
                st.success('참고 자료를 추가했습니다.')
            except (OSError, ValueError, RuntimeError) as exc:
                st.error(f'자료를 읽지 못했습니다. {exc}')
        for reference in document['references']:
            st.caption(f'{reference["name"]} · {len(reference["pages"])}쪽 · {sum(map(len, reference["pages"])):,}자')
        if document['references'] and st.button('참고 자료 목록 비우기'):
            document['references'] = []
            st.session_state['planning_dirty'] = True
            st.rerun()
        field(document, document, 'rules', '기획서 작성 규칙', prefix, multiline=True, height=240)


def editor(document, prefix, provider, model, api_key):
    field(document, document, 'title', '기획서 제목', prefix)
    a, b = st.columns(2)
    with a:
        field(document, document, 'genre', '장르', prefix)
        field(document, document, 'version', '문서 버전', prefix)
    with b:
        field(document, document, 'platform', '플랫폼', prefix)
        field(document, document, 'author', '작성자', prefix)
    field(document, document, 'idea', '게임 아이디어와 원하는 플레이 경험', prefix, multiline=True, height=150)
    field(document, document, 'confirmed', '확정 사항 · 제작 범위 · 제약', prefix, multiline=True, height=120)
    reference_editor(document, prefix)
    st.subheader('목차')
    document.setdefault('outline_draft', '\n'.join(section['title'] for section in document['sections']))
    if st.button('AI로 목차 제안', key='planning_outline_generate', disabled=not model):
        try:
            document['outline_draft'] = request_text(document, 'outline', provider, model, api_key)
            st.session_state[prefix+'outline_draft'] = document['outline_draft']
            st.session_state['planning_dirty'] = True
        except Exception as exc:
            st.error(f'목차 생성에 실패했습니다. {exc}')
    field(document, document, 'outline_draft', '한 줄에 한 제목 · 순서대로 적용', prefix, multiline=True, height=190)
    if st.button('목차 적용', key='planning_outline_apply'):
        try:
            apply_outline(document, document['outline_draft'])
            st.session_state['planning_dirty'] = True
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))
    st.caption('목차에서 빠진 절은 보관하며, 편집용 JSON과 저장 버전에 포함됩니다.')
    st.subheader('절별 본문 작성')
    empty_sections = [section for section in document['sections'] if not section['body'].strip()]
    if st.button('비어 있는 절 모두 작성', key='planning_generate_empty', disabled=not model or not empty_sections):
        completed = 0
        try:
            for section in empty_sections:
                st.caption(f'{completed+1}/{len(empty_sections)} · {section["title"]}')
                response = request_text(document, 'section', provider, model, api_key, section)
                replace_body(document, section, response, model)
                st.session_state[prefix+section['id']+'_body'] = section['body']
                st.session_state['planning_dirty'] = True
                completed += 1
            st.success(f'{completed}개 절을 작성했습니다.')
        except Exception as exc:
            st.error(f'{completed}개 절까지 작성했습니다. 이어서 작성할 수 있습니다. {exc}')
    sections = {section['id']: section for section in document['sections']}
    selected = st.selectbox('작성할 절', list(sections), key=prefix+'selected',
                            format_func=lambda identifier: sections[identifier]['title'])
    section = sections[selected]
    body_prefix = prefix + section['id'] + '_'
    if st.button('선택한 절 작성·개선', key='planning_section_generate', disabled=not model):
        try:
            response = request_text(document, 'section', provider, model, api_key, section)
            replace_body(document, section, response, model)
            st.session_state[body_prefix+'body'] = section['body']
            st.session_state['planning_dirty'] = True
        except Exception as exc:
            st.error(f'본문 생성에 실패했습니다. {exc}')
    st.caption('작성·개선 전 본문은 변경 이력에 보관됩니다. AI 제안과 확정 내용을 확인해 편집하세요.')
    field(document, section, 'body', section['title']+' 본문', body_prefix, multiline=True, height=420)
    if st.button('용어·규칙·제작 범위 검토', key='planning_review', disabled=not model):
        try:
            document['review'] = request_text(document, 'review', provider, model, api_key)
            st.session_state['planning_dirty'] = True
        except Exception as exc:
            st.error(f'검토 요청에 실패했습니다. {exc}')
    st.caption('검토에는 분량을 제한한 문서 발췌를 사용합니다. 결과에 표시된 검토 범위를 확인하세요.')
    if document['review']:
        with st.expander('검토 결과', expanded=True):
            st.markdown(document['review'])
    with st.expander('이전 본문 · 보관한 절'):
        for number, item in enumerate(document['history']):
            st.caption(f'{item["section"]} · {item["at"]}')
            st.text(item['body'] or '(빈 본문)')
            if st.button('이 본문을 선택한 절에 복원', key=f'{prefix}restore_{number}'):
                replace_body(document, section, item['body'] or '[미정] 작성 전', '사용자 복원')
                st.session_state['planning_epoch'] = uuid.uuid4().hex
                st.session_state['planning_dirty'] = True
                st.rerun()
        for item in document['archived_sections']:
            st.markdown('**'+item['title']+'**')
            st.text(item['body'])


def preview(document):
    st.title(document['title'])
    st.caption(f'v{document["version"]} · {document["author"] or "작성자 미정"}')
    st.caption(f'{document["genre"] or "장르 미정"} · {document["platform"] or "플랫폼 미정"}')
    for number, section in enumerate(document['sections'], 1):
        st.header(f'{number}. {section["title"]}')
        for kind, value in blocks(section['body'] or '[미정] 작성 전'):
            if kind == 'flow':
                steps = [step.strip() for step in value.splitlines() if step.strip()]
                for index, step in enumerate(steps):
                    with st.container(border=True):
                        st.markdown(step)
                    if index+1 < len(steps):
                        st.write('↓')
            elif kind == 'heading':
                st.subheader(value)
            elif kind == 'table':
                # Escape pipes in cells to keep preview aligned with the parsed PDF table.
                rows = ['| '+' | '.join(row)+' |' for row in value]
                rows.insert(1, '| '+' | '.join(['---']*len(value[0]))+' |')
                st.markdown('\n'.join(rows))
            elif kind == 'code':
                st.code(value)
            elif kind == 'rule':
                st.divider()
            else:
                st.markdown(value)


def exports(document, prefix):
    st.subheader('PDF 서식과 다운로드')
    layout = document['layout']
    for name, label, lower, upper, step in [
        ('font_size', '본문 크기 (pt)', 10.0, 13.0, 0.5),
        ('leading', '줄간격 (배)', 1.2, 1.8, 0.1),
        ('margin_mm', '페이지 여백 (mm)', 18.0, 25.0, 1.0),
    ]:
        key = prefix + name
        if key not in st.session_state:
            st.session_state[key] = float(layout[name])
        st.slider(label, lower, upper, step=step, key=key,
                  on_change=changed, args=(document, layout, name, key))
    st.caption('A4 · 한글 글꼴 포함 · 자동 목차·페이지 번호 · 표 머리글 반복 · 제목과 다음 문단 연결')
    name = safe_upload_name(document['title'])[:90]
    markdown = document_markdown(document)
    signature = hashlib.sha256((markdown+json.dumps(layout, sort_keys=True)).encode('utf-8')).hexdigest()
    if st.button('PDF 만들기', key='planning_pdf_generate', type='primary'):
        try:
            with st.spinner('한글 PDF 편집 중…'):
                data = export_pdf(document)
                import pymupdf
                with pymupdf.open(stream=data, filetype='pdf') as pdf:
                    first_page = pdf[0].get_pixmap(matrix=pymupdf.Matrix(1, 1)).tobytes('png')
                    pages = len(pdf)
                st.session_state['planning_pdf'] = (signature, data, first_page, pages)
        except Exception as exc:
            st.error(f'PDF를 만들지 못했습니다. {exc}')
    saved_pdf = st.session_state.get('planning_pdf')
    if saved_pdf and saved_pdf[0] == signature:
        st.success(f'PDF {saved_pdf[3]}쪽을 만들었습니다.')
        st.download_button('PDF 다운로드', data=saved_pdf[1], file_name=name+'.pdf', mime='application/pdf')
        st.image(saved_pdf[2], caption='PDF 첫 페이지', alt='기획서 PDF 첫 페이지 미리보기', width=550)
    st.download_button('Markdown 다운로드', markdown, file_name=name+'.md', mime='text/markdown')
    try:
        st.download_button('편집용 JSON 다운로드', encode_document(document), file_name=name+'.json', mime='application/json')
    except ValueError as exc:
        st.error(str(exc))


def render_planning(model_controls):
    st.subheader('기획서 작성')
    st.caption('목차 제안 → 절별 작성·편집 → 문서 미리보기 → PDF 다운로드')
    if 'planning_document' not in st.session_state:
        activate(new_document(), ROOT/'planning'/'projects')
    document = st.session_state['planning_document']
    directory = ROOT/'planning'/'projects'
    controls = st.expander('AI 작성 모델', expanded=False) if st.query_params.get('embedded') == '1' else st.sidebar
    with controls:
        provider, model, api_key = model_controls()
        st.caption('AI 생성 버튼을 누르면 아이디어와 선택한 자료 발췌가 답변 모델에 전달됩니다.')
    document_toolbar(document, directory)
    prefix = '_pf_'+st.session_state['planning_epoch']+'_'
    stage = st.segmented_control('작업 단계', ['본문 편집', '문서 미리보기', 'PDF·파일 내보내기'],
                                 default='본문 편집', key='planning_stage', selection_mode='single')
    if stage == '문서 미리보기':
        preview(document)
    elif stage == 'PDF·파일 내보내기':
        exports(document, prefix)
    else:
        editor(document, prefix, provider, model, api_key)
