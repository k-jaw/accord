"""Bounded parse → specialists → arbitration loop. No automatic legal approval."""
import json
import logging
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from pydantic import ValidationError
from app.models import Finding, SpecialistResult, SpecialistValidationError
from app.store import now

ROOT = Path(__file__).resolve().parents[1]
POLICY = json.loads((ROOT / 'data/policy.json').read_text())
RULES = {rule['id']: rule for rule in POLICY['rules']}
DOMAINS = ('legal', 'financial', 'security')
logger = logging.getLogger(__name__)


def specialist_error_detail(exc):
    """Explain validation failures without including model/contract input values."""
    if hasattr(exc, 'request_id') and hasattr(exc, 'status'):
        return f'OCI status={exc.status} code={exc.code} opc-request-id={exc.request_id}'
    if isinstance(exc, ValidationError):
        issues = exc.errors(include_url=False, include_context=False, include_input=False)
        details = [
            f"{'.'.join(map(str, issue['loc'])) or 'response'} ({issue['type']})"
            for issue in issues[:8]
        ]
        return 'ValidationError: schema check failed at ' + '; '.join(details)
    if isinstance(exc, SpecialistValidationError):
        return 'SpecialistValidationError: ' + str(exc)
    # Arbitrary provider/SDK exception messages can include sensitive input.
    return type(exc).__name__ + ': specialist execution or output validation failed.'


def validate_result(raw, domain, chunks):
    result = SpecialistResult.model_validate(raw)
    if result.execution_errors:
        raise SpecialistValidationError('Execution diagnostics are set by the server, not the model.')
    if result.domain != domain:
        raise SpecialistValidationError('Specialist returned the wrong domain.')
    index = {chunk['id']: chunk for chunk in chunks}
    allowed = {key for key, rule in RULES.items() if rule['domain'] == domain}
    if not set(result.assessed_policy_ids) <= allowed:
        raise SpecialistValidationError('Unknown or cross-domain policy citation.')
    for finding in result.findings:
        if finding.domain != domain or finding.policy_id not in allowed:
            raise SpecialistValidationError('Invalid finding domain or policy citation.')
        if finding.policy_id not in result.assessed_policy_ids:
            raise SpecialistValidationError('Finding references an unassessed policy.')
        chunk = index.get(finding.chunk_id)
        if not chunk:
            raise SpecialistValidationError('Finding contains an ungrounded quotation: cited chunk does not exist.')
        if finding.quote not in chunk['text']:
            raise SpecialistValidationError('Finding contains an ungrounded quotation: quote must exactly match text in its cited chunk.')
        finding.severity = RULES[finding.policy_id]['severity']
        finding.evidence_start = chunk['start'] + chunk['text'].index(finding.quote)
        finding.evidence_end = finding.evidence_start + len(finding.quote)
    missing = allowed - set(result.assessed_policy_ids)
    result.unresolved.extend(f'{key}: specialist did not assess this policy.' for key in sorted(missing))
    return result


def demo_specialist(domain, doc):
    """Deliberately conservative pattern checks, suitable for controlled fixtures."""
    text = doc['text']
    chunks = doc['chunks']
    findings, assessed, unresolved = [], [], []
    def check(key, bad_pattern, good_pattern):
        rule = RULES[key]
        bad = re.search(bad_pattern, text, re.I | re.S)
        if bad:
            quote = bad.group(0)
            chunk = next((c for c in chunks if quote in c['text']), None)
            if not chunk:
                unresolved.append(f'{key}: evidence crosses chunk boundaries; manual review required.')
                return
            assessed.append(key)
            findings.append(Finding(domain=domain, policy_id=key, severity=rule['severity'],
                title=rule['title'], rationale=f"Observed contract language conflicts with {key}: {rule['text']}",
                chunk_id=chunk['id'], quote=quote, proposed_redline=rule['redline']))
        elif re.search(good_pattern, text, re.I | re.S):
            assessed.append(key)
        else:
            unresolved.append(f'{key}: the demo checker cannot establish the required provision from this language.')
    if domain == 'legal':
        check('LEG-01', r'Vendor indemnification[^.\n]{0,350}\bis capped\b[^.\n]*\.',
              r'Vendor indemnification[^.\n]{0,350}\bis uncapped\b[^.\n]*\.\s*The general liability cap explicitly excludes these obligations\.')
        check('LEG-02', r'(?:agreement|contract) is governed by (?!Delaware)[^.\n]+\.',
              r'agreement is governed by Delaware law')
        check('LEG-03', r'Vendor retains all rights in (?:bespoke )?deliverables[^.\n]*\.',
              r'Vendor assigns all rights in bespoke deliverables to Customer[^.]*\.\s*Background IP is identified[^.]*licensed perpetually')
    elif domain == 'financial':
        terms = list(re.finditer(r'Net\s+(\d+)\b', text, re.I))
        wrong = next((m for m in terms if int(m.group(1)) != 45), None)
        if wrong:
            start = max(text.rfind('\n', 0, wrong.start()) + 1, text.rfind('.', 0, wrong.start()) + 1)
            end = text.find('\n', wrong.end())
            quote = text[start:end if end >= 0 else len(text)].strip()
            check('FIN-01', re.escape(quote), r'(?!)')
            if findings and findings[-1].policy_id == 'FIN-01' and len({m.group(1) for m in terms}) > 1:
                findings[-1].title = 'Conflicting payment terms'
        elif terms:
            # Checking a controlled clause requires the accepted-invoice trigger too.
            check('FIN-01', r'(?!)', r'All accepted invoices are payable Net 45 after receipt')
        else:
            unresolved.append('FIN-01: no recognized invoice payment term.')
        rates = list(re.finditer(r'(?:USD\s*|\$)([\d,]+(?:\.\d+)?)\s*per hour', text, re.I))
        over = next((m for m in rates if float(m.group(1).replace(',', '')) > 200), None)
        check('FIN-02', re.escape(over.group()) if over else r'(?!)',
              r'Professional services rate:\s*(?:USD\s*|\$)(?:1\d\d|200)(?:\.00)? per hour' if not over else r'(?!)')
        allocations = re.findall(r'\|\s*[^|\n]+\|\s*(\d+(?:\.\d+)?)%\s*\|[^\n]+\|', text)
        if allocations and abs(sum(map(float, allocations)) - 100) > .001:
            check('FIN-03', r'\| Milestone \|[^\n]+\n(?:\|[^\n]+\n?){2,8}', r'(?!)')
        elif allocations:
            check('FIN-03', r'(?!)', r'Payment for every milestone requires written Customer acceptance')
        else:
            unresolved.append('FIN-03: milestone allocations could not be verified.')
    else:
        check('SEC-01', r'Vendor processes personal data without a DPA\.[^\n]*',
              r'Before processing personal data[^.]*signed DPA\.[^.]*hosting is restricted to the EEA\.[^.]*Subprocessors require prior written Customer approval')
        check('SEC-02', r'Vendor (?:will not|shall not) provide[^.]*SOC 2[^.]*\.',
              r'Vendor shall provide a current SOC 2 Type II report before onboarding')
    # Pattern recognizers can miss negation/contradictions in arbitrary text: leave
    # every non-fixture assessment for human review even if familiar clauses occur.
    if not doc['source'].startswith('synthetic:'):
        unresolved.append('Pattern-only demo assessment: all provisions in uploaded/public contracts require specialist review.')
    return SpecialistResult(domain=domain, findings=findings, assessed_policy_ids=assessed, unresolved=unresolved)


def arbitrate(results, contract_text=''):
    findings, seen, conflicts = [], set(), []
    for result in results:
        for finding in result.findings:
            key = (finding.policy_id, finding.evidence_start, finding.evidence_end)
            if key not in seen:
                finding.id = f'F-{len(findings)+1:03}'
                findings.append(finding)
                seen.add(key)
    # Preserve overlaps for a human arbitrator; never silently choose precedence.
    for i, first in enumerate(findings):
        for second in findings[i+1:]:
            if (first.domain != second.domain and
                max(first.evidence_start, second.evidence_start) < min(first.evidence_end, second.evidence_end) and
                first.proposed_redline != second.proposed_redline):
                conflicts.append({'finding_ids': [first.id, second.id], 'reason':
                    'Different specialists propose edits to overlapping text. Legal, Procurement and Security must agree on a combined clause.'})
    payment_findings = [f for f in findings if f.policy_id == 'FIN-01']
    payment_periods = sorted({int(m.group(1)) for m in re.finditer(r'\bNet\s+(\d+)\b', contract_text, re.I)})
    # Model-authored titles vary in capitalization and wording. Use the policy
    # ID and source text to preserve a possible conflict for human review.
    if payment_findings and len(payment_periods) > 1:
        conflicts.append({'finding_ids': [f.id for f in payment_findings],
                          'reason': 'Multiple payment periods (' + ', '.join(f'Net {n}' for n in payment_periods)
                                    + ') appear in the contract. Procurement must confirm applicability and precedence before signature.'})
    return findings, conflicts


def run_review(doc, provider=None):
    trace = [{'stage': 'parser', 'status': 'complete', 'detail': f"{len(doc['chunks'])} chunks; {len(doc['text']):,} characters."}]
    def specialist(domain):
        if provider is None:
            raw = demo_specialist(domain, doc).model_dump()
            return validate_result(raw, domain, doc['chunks']), 1
        errors = []
        # Two bounded attempts, with one validation-repair pass. Fail closed.
        for attempt in range(2):
            try:
                raw = provider.review_domain(domain, doc, RULES, errors[-1:] or None)
                return validate_result(raw, domain, doc['chunks']), attempt + 1
            except Exception as exc:
                detail = specialist_error_detail(exc)
                errors.append(detail)
                logger.warning('Contract specialist %s attempt %s failed: %s', domain, attempt + 1, detail)
        return SpecialistResult(domain=domain, unresolved=[
            f'{key}: OCI specialist did not produce validated evidence after two attempts.'
            for key, rule in RULES.items() if rule['domain'] == domain], execution_errors=errors), 2
    with ThreadPoolExecutor(max_workers=3) as pool:
        pairs = list(pool.map(specialist, DOMAINS))
    results = [p[0] for p in pairs]
    for result, attempts in pairs:
        trace.append({'stage': result.domain, 'status': 'failed' if result.execution_errors else ('needs_review' if result.unresolved else 'complete'),
                      'detail': f'{len(result.findings)} findings; {len(result.unresolved)} unresolved; {attempts} attempt(s).'})
    findings, conflicts = arbitrate(results, doc['text'])
    unresolved = [item for result in results for item in result.unresolved] + doc['warnings']
    execution_errors = [error for result in results for error in result.execution_errors]
    review_status = ('failed' if all(r.execution_errors for r in results) else 'partial') if execution_errors else 'completed'
    disposition = 'Review incomplete' if execution_errors else ('Changes required' if findings else ('Manual review required' if unresolved else 'No detected deviations'))
    trace.append({'stage': 'arbitrator', 'status': 'needs_review' if conflicts else 'complete',
                  'detail': f'{len(conflicts)} conflicts preserved for human resolution.'})
    return {
        'id': uuid.uuid4().hex, 'document_id': doc['id'], 'document_name': doc['name'],
        'created_at': now(), 'mode': 'oci' if provider else 'demo', 'policy_version': POLICY['version'],
        'policy_snapshot': POLICY, 'document_digest': doc['digest'],
        'review_status': review_status, 'execution_errors': execution_errors,
        'disposition': disposition, 'findings': [f.model_dump() for f in findings],
        'specialists': [r.model_dump() for r in results], 'conflicts': conflicts, 'unresolved': unresolved,
        'trace': trace,
        'brief': f"{disposition}. {len(findings)} policy deviation(s), {len(conflicts)} unresolved conflict(s), "
                 f"and {len(unresolved)} review limitation(s). Human sign-off is required before signature.",
        'required_evidence': ['Uploaded supporting files are unverified; a responsible reviewer must confirm authenticity and applicability.',
                              'Obtain and review the actual SOC 2 Type II report.',
                              'Confirm DPA execution, processing inventory, and transfer safeguards where personal data is involved.'],
        'next_actions': [f"{f.domain.title()}: resolve {f.id} ({f.policy_id}) — {f.title}." for f in findings]
                         + ['Route the briefing and proposed edits to Legal, Procurement and Security for sign-off.'],
    }
