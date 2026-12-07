import json
import pytest
from app.parser import extract
from app.review import run_review, validate_result, arbitrate, demo_specialist, POLICY
from app.store import Store
from app.models import Finding, SpecialistResult
from scripts.generate_samples import ROOT, generate

@pytest.fixture
def store(tmp_path):
    return Store(tmp_path)


def fixture_document(store, name, source=None):
    path = ROOT/'data/synthetic'/f'sow-{name}.md'
    text, chunks, warnings = extract(path.name, path.read_bytes())
    return store.add_document(path.name, text, chunks, warnings, source or 'synthetic:'+name)

@pytest.mark.parametrize('scenario,expected', [
    ('clean', []), ('indemnification-cap', ['LEG-01']),
    ('payment-conflict', ['FIN-01']), ('privacy-gap', ['SEC-01'])])
def test_scenarios_are_grounded_and_complete(store, scenario, expected):
    doc = fixture_document(store, scenario)
    result = run_review(doc)
    assert sorted(f['policy_id'] for f in result['findings']) == expected
    assert not result['unresolved']
    assert sum(len(s['assessed_policy_ids']) for s in result['specialists']) == 8
    for finding in result['findings']:
        assert doc['text'][finding['evidence_start']:finding['evidence_end']] == finding['quote']
        assert finding['proposed_redline']
    if scenario == 'payment-conflict':
        assert len(result['conflicts']) == 1
    store.save_review(result)
    assert store.review(result['id']) == result


def test_arbitrary_uploaded_language_never_gets_implicit_clearance(store):
    doc = fixture_document(store, 'clean', source='upload')
    result = run_review(doc)
    assert result['disposition'] == 'Manual review required'
    assert len(result['unresolved']) == 3


def test_fabricated_quote_rejected(store):
    doc = fixture_document(store, 'clean')
    raw = {'domain':'legal', 'assessed_policy_ids':['LEG-01'], 'findings':[
        {'domain':'legal','policy_id':'LEG-01','severity':'high','title':'Fake',
         'rationale':'Fake','chunk_id':'c0001','quote':'invented evidence','proposed_redline':'Replace.'}]}
    with pytest.raises(ValueError, match='ungrounded'):
        validate_result(raw, 'legal', doc['chunks'])


def test_unknown_and_cross_domain_policy_rejected(store):
    doc = fixture_document(store, 'clean')
    with pytest.raises(ValueError, match='policy citation'):
        validate_result({'domain':'legal','assessed_policy_ids':['SEC-01']}, 'legal', doc['chunks'])


def test_missing_policy_coverage_is_unresolved(store):
    doc = fixture_document(store, 'clean')
    result = validate_result({'domain':'legal'}, 'legal', doc['chunks'])
    assert len(result.unresolved) == 3


def test_failed_model_has_bounded_retries_and_fails_closed(store):
    class BrokenProvider:
        def __init__(self): self.calls = []
        def review_domain(self, domain, doc, rules, repair):
            self.calls.append(domain)
            raise ValueError('Invalid JSON')
    provider = BrokenProvider()
    result = run_review(fixture_document(store, 'clean'), provider)
    assert len(provider.calls) == 6
    assert result['disposition'] == 'Review incomplete'
    assert result['review_status'] == 'failed'
    assert len(result['execution_errors']) == 6
    assert len(result['unresolved']) == 8
    assert not result['findings']


def test_bad_financial_quote_is_repaired_with_specific_feedback(store, caplog):
    class RepairingProvider:
        def __init__(self):
            self.feedback = []

        def review_domain(self, domain, doc, rules, repair):
            raw = demo_specialist(domain, doc).model_dump()
            if domain == 'financial':
                self.feedback.append(repair)
                if not repair:
                    raw['findings'][0]['quote'] = 'PRIVATE_MODEL_OUTPUT_MUST_NOT_BE_LOGGED'
            return raw

    provider = RepairingProvider()
    report = run_review(fixture_document(store, 'payment-conflict'), provider)
    assert report['review_status'] == 'completed'
    assert report['execution_errors'] == []
    assert len(provider.feedback) == 2
    assert 'quote must exactly match' in provider.feedback[1][0]
    assert 'PRIVATE_MODEL_OUTPUT' not in caplog.text
    financial_trace = next(item for item in report['trace'] if item['stage'] == 'financial')
    assert '2 attempt(s)' in financial_trace['detail']
    finding = next(item for item in report['findings'] if item['policy_id'] == 'FIN-01')
    assert finding['quote'] in fixture_document(store, 'payment-conflict')['text']


def test_schema_diagnostics_identify_field_without_input_values():
    from pydantic import ValidationError
    from app.review import specialist_error_detail
    with pytest.raises(ValidationError) as captured:
        SpecialistResult.model_validate({
            'domain': 'financial', 'findings': 'PRIVATE_CONTRACT_TEXT',
        })
    diagnostic = specialist_error_detail(captured.value)
    assert 'findings (list_type)' in diagnostic
    assert 'PRIVATE_CONTRACT_TEXT' not in diagnostic


def test_unknown_provider_errors_do_not_disclose_raw_input():
    from app.review import specialist_error_detail
    diagnostic = specialist_error_detail(ValueError('PRIVATE_CONTRACT_TEXT'))
    assert diagnostic.startswith('ValueError:')
    assert 'PRIVATE_CONTRACT_TEXT' not in diagnostic


def test_overlapping_redlines_preserved():
    common = dict(severity='high', title='Overlap', rationale='Conflicting obligations',
                  chunk_id='c0001', quote='example', evidence_start=10, evidence_end=17)
    legal = Finding(domain='legal', policy_id='LEG-01', proposed_redline='Uncapped liability.', **common)
    financial = Finding(domain='financial', policy_id='FIN-01', proposed_redline='Cap all payments.', **common)
    findings, conflicts = arbitrate([SpecialistResult(domain='legal',findings=[legal]),
                                    SpecialistResult(domain='financial',findings=[financial])])
    assert len(findings) == 2 and len(conflicts) == 1


@pytest.mark.parametrize('title', ['Conflicting Payment Terms', 'Invoice period override'])
def test_payment_conflict_uses_policy_and_source_not_model_title(store, title):
    doc = fixture_document(store, 'payment-conflict')
    result = demo_specialist('financial', doc)
    result.findings[0].title = title
    result = validate_result(result.model_dump(), 'financial', doc['chunks'])
    findings, conflicts = arbitrate([result], doc['text'])
    assert len(conflicts) == 1
    assert conflicts[0]['finding_ids'] == [findings[0].id]
    assert 'Net 15' in conflicts[0]['reason'] and 'Net 45' in conflicts[0]['reason']


@pytest.mark.parametrize('text', ['Invoices payable Net 15.', 'Invoices Net 45. Milestones Net 45.'])
def test_payment_conflict_is_not_created_from_title_alone(text):
    finding = Finding(domain='financial', policy_id='FIN-01', severity='high',
                      title='Conflicting payment terms', rationale='Review needed',
                      chunk_id='c0001', quote=text, proposed_redline='Confirm the payment term.')
    _, conflicts = arbitrate([SpecialistResult(domain='financial', findings=[finding])], text)
    assert conflicts == []


def test_offset_chunking_and_model_isolation(store):
    raw = ('paragraph with governing law and indemnification.\n'*200).encode()
    text, chunks, warnings = extract('long.txt', raw)
    assert len(chunks) > 1
    for chunk in chunks:
        assert text[chunk.start:chunk.end] == chunk.text
    doc = store.add_document('long.txt', text, chunks, warnings, 'test', 'reference')
    assert store.search('governing law', 'reference')[0]['metadata']['document_id'] == doc['id']
    assert store.search('governing law', 'policy') == []
    assert store.search('governing law', 'reference', model='other-model') == []


def test_missing_or_unsupported_text_rejected():
    for name, data in [('empty.txt', b'   '), ('file.exe', b'data'), ('bad.txt', b'\xff')]:
        with pytest.raises(ValueError):
            extract(name, data)


def test_docx_table_extraction_preserves_order():
    from docx import Document
    from io import BytesIO
    document = Document()
    document.add_paragraph('Before table')
    table = document.add_table(rows=1, cols=2)
    table.cell(0,0).text='Milestone'
    table.cell(0,1).text='100%'
    document.add_paragraph('After table')
    content = BytesIO()
    document.save(content)
    text, chunks, warnings = extract('sow.docx', content.getvalue())
    assert text.index('Before table') < text.index('Milestone | 100%') < text.index('After table')


def test_pdf_text_and_offsets():
    # Small valid single-page PDF generated without adding a runtime dependency.
    from io import BytesIO
    lines = [b'%PDF-1.4\n']
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>',
               b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
               b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
               b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']
    stream = b'BT /F1 12 Tf 50 700 Td (Invoice payment terms Net 45.) Tj ET'
    objects.append(b'<< /Length '+str(len(stream)).encode()+b' >>\nstream\n'+stream+b'\nendstream')
    offsets=[0]
    for i, obj in enumerate(objects,1):
        offsets.append(sum(map(len,lines)))
        lines.append(str(i).encode()+b' 0 obj\n'+obj+b'\nendobj\n')
    xref=sum(map(len,lines))
    lines.append(b'xref\n0 6\n0000000000 65535 f \n'+b''.join(f'{o:010} 00000 n \n'.encode() for o in offsets[1:]))
    lines.append(f'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode())
    text,chunks,warnings=extract('sample.pdf',b''.join(lines))
    assert 'Net 45' in text
    assert chunks[0].page == 1
    assert text[chunks[0].start:chunks[0].end] == chunks[0].text
