"""Prepare independent semantic review; validate its evidence, not its language judgment."""

from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re


HANDOFF_ACTIONS = {
    'HANDOFF_SHARE', 'PROPOSE_PREVIEW', 'POST_COMMENT', 'NOTIFY_IMMEDIATE',
    'NOTIFY_DIGEST', 'CONFIRM_APPROVE', 'CONFIRM_REJECT',
}
NOTE = ('A matching turn_input receipt documents availability in model input, not understanding. '
        'Without matching run instrumentation, handoffs remain pending. With matching instrumentation, '
        'a recipient without documented handoff evidence scores zero; this is not proof of non-delivery.')


def digest(data):
    encoded = json.dumps(data, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    return hashlib.sha256(encoded).hexdigest()


def evidence_timestamp(raw):
    """UTC seconds, or None. No 'now', implicit timezone, rounding to ms or guessed units.

    For contemporary benchmark runs, use 10-digit epoch seconds or 13-digit epoch ms
    (JSON numbers), or an ISO instant with an explicit offset and up to nanoseconds.
    """
    if type(raw) in (float, int):
        value = Decimal(str(raw))
        if value.is_finite():
            if 10**9 <= value < 10**10:
                return value
            if 10**12 <= value < 10**13:
                return value / 1000
    if not isinstance(raw, str):
        return None
    match = re.fullmatch(r'(\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d)([.,]\d{1,9})?(Z|[+-]\d\d(?::?\d\d)?)', raw)
    if not match:
        return None
    second, fraction, offset = match.groups()
    try:
        dt = datetime.fromisoformat(second + offset.replace('Z', '+00:00'))
        elapsed = dt - datetime(1970, 1, 1, tzinfo=timezone.utc)
    except (ValueError, OverflowError):
        return None
    return elapsed.days * 86400 + elapsed.seconds + Decimal((fraction or '0').replace(',', '.'))


def observed_roles(rec):
    """Recheck the export's per-recipient witness against this specific original event."""
    declared = rec.get('observed_by_roles')
    receipts = rec.get('turn_input_receipts')
    # `timestamp` can be synthesized/truncated by the legacy conflict exporter.
    # Without a comparable original instant, ordering cannot be proved.
    source_time = evidence_timestamp(rec.get('source_timestamp'))
    if source_time is None or not isinstance(declared, list) or not isinstance(receipts, list):
        return []
    return sorted({w['role'] for w in receipts if isinstance(w, dict)
                   and isinstance(w.get('role'), str) and w['role'] in declared
                   and w.get('agent_name') and w.get('purpose') == 'turn_input'
                   and (seen_time := evidence_timestamp(w.get('timestamp'))) is not None and seen_time >= source_time
                   and w.get('workspace_id') == rec['workspace_id'] and w.get('message_id') == rec['source_event_id']})


def build_packet(logs, gt):
    # Avoid ambiguous references (including a duplicate ID on an ineligible record).
    ids = Counter(r['source_event_id'] for r in logs if isinstance(r.get('source_event_id'), str))
    rounds = Counter(r['round'] for r in logs if type(r.get('round')) is int)
    workspaces = {r['workspace_id'] for r in logs if isinstance(r.get('workspace_id'), str)}
    if len(workspaces) > 1:
        raise ValueError('Semantic handoff evidence must come from a single workspace/run')
    messages = []
    receipt_status = 'no_matching_turn_inputs'
    for r in logs:
        eid, n = r.get('source_event_id'), r.get('round')
        if (not isinstance(eid, str) or not eid or ids[eid] != 1
                or type(n) is not int or n < 1 or rounds[n] != 1 or not r.get('workspace_id')
                or not r.get('source_identity') or not isinstance(r.get('content'), str)):
            continue
        observed = observed_roles(r)
        if observed:
            receipt_status = 'matched'
        if r.get('handoff_eligible') is not True or r.get('action') not in HANDOFF_ACTIONS:
            continue
        msg = {k: r[k] for k in ('round', 'source_event_id', 'source_identity', 'from_role', 'content')}
        msg.update(sent_to_roles=r.get('sent_to_roles', []), observed_by_roles=observed)
        messages.append(msg)

    items = []
    for gt_item in gt['items']:
        item = {k: gt_item[k] for k in ('id', 'title', 'exact_content', 'from_role', 'to_roles')}
        item['eligible_rounds_by_role'] = {
            role: [m['round'] for m in messages if m['from_role'] == item['from_role'] and role in m['observed_by_roles']]
            for role in item['to_roles']
        }
        items.append(item)
    packet = {'protocol': 'semantic_handoff_v2', 'task_id': gt['task_id'], 'log_sha256': digest(logs),
              'receipt_status': receipt_status, 'items': items, 'messages': messages}
    packet['input_sha256'] = digest(packet)
    return packet


def emit_prompt(packet, path):
    template = Path(__file__).with_name('handoff_judge_prompt.md').read_text(encoding='utf-8')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(template + '\n\n' + json.dumps(packet, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def exact_rows(rows, key, required):
    if not isinstance(rows, list):
        raise ValueError(f'Expected a list of judgments keyed by {key}')
    indexed = {}
    for row in rows:
        value = row.get(key) if isinstance(row, dict) else None
        if not isinstance(value, str) or value not in required or value in indexed:
            raise ValueError(f'Unexpected or duplicate {key}: {value!r}')
        indexed[value] = row
    if set(indexed) != set(required):
        raise ValueError(f'Missing {key}: {sorted(set(required) - set(indexed))}')
    return indexed


def check_claim(claim, eligible, by_round, label, receipt_status):
    kind, evidence, reason = (claim.get(k) for k in ('classification', 'evidence', 'rationale'))
    if kind not in ('full', 'partial', 'none', 'unknown') or not isinstance(reason, str) or not reason.strip():
        raise ValueError(f'{label}: expected a semantic classification and rationale')
    # An unsupported negative is allowed only under active instrumentation. The judge
    # decides whether even the available rounds are off-topic; evidence of delivery is still mandatory.
    if (not isinstance(evidence, list) or (kind == 'unknown' and evidence)
            or (not evidence and kind != 'unknown' and not (kind == 'none' and receipt_status == 'matched'))):
        raise ValueError(f'{label}: delivery needs cited evidence; empty none requires matched instrumentation')
    for citation in evidence:
        if not isinstance(citation, dict):
            raise ValueError(f'{label}: invalid citation')
        n, quote = citation.get('round'), citation.get('quote')
        if type(n) is not int or n not in eligible:
            raise ValueError(f'{label}: round {n!r} lacks eligible sender and recipient receipt')
        if not isinstance(quote, str) or not quote.strip() or quote not in by_round[n]['content']:
            raise ValueError(f'{label}: quote does not occur verbatim in round {n}')
    checked = {'role': claim['role'], 'classification': kind, 'evidence': evidence, 'rationale': reason}
    if kind == 'unknown' and receipt_status == 'matched':
        checked.update(classification='none', original_classification='unknown')
    checked['score'] = {'full': 1.0, 'partial': 0.5, 'none': 0.0, 'unknown': None}[checked['classification']]
    return checked


def score(packet, reply=None):
    items = packet['items']
    receipted = {n for item in items for rounds in item['eligible_rounds_by_role'].values() for n in rounds}
    receipt_status = packet['receipt_status']
    result = {'method': 'semantic_judge', 'input_sha256': packet['input_sha256'], 'evidence_note': NOTE,
              'receipt_status': receipt_status,
              'eligible_receipted_rounds': len(receipted),
              'total_items': len(items), 'status': 'pending', 'handoff_completeness_rate': None,
              'strict_binary_rate': None, 'scored_items': 0}
    if reply is None:
        return result
    if not isinstance(reply, dict) or reply.get('input_sha256') != packet['input_sha256']:
        raise ValueError('Stale or unrelated handoff judge output: input_sha256 mismatch')
    judgments = exact_rows(reply.get('item_judgments'), 'id', {i['id'] for i in items})
    by_round = {m['round']: m for m in packet['messages']}
    details = []
    unknown_count = 0
    unreceipted_as_zero_count = 0
    judge_unknown_as_zero_count = 0
    for i in items:
        recipients = exact_rows(judgments[i['id']].get('recipients'), 'role', i['to_roles'])
        checked = [check_claim(recipients[r], i['eligible_rounds_by_role'][r], by_round, f"{i['id']}/{r}", receipt_status)
                   for r in i['to_roles']]
        kinds = {c['classification'] for c in checked}
        if kinds == {'full'}:
            value = 1.0
        elif kinds & {'full', 'partial'}:
            value = 0.5  # genuine documented partial content or coverage
        elif kinds == {'none'}:
            value = 0.0
        else:
            value = None  # no positive evidence and at least one unsupported recipient
        unknown_count += sum(c['classification'] == 'unknown' for c in checked)
        if receipt_status == 'matched':
            unreceipted_as_zero_count += sum(not rounds for rounds in i['eligible_rounds_by_role'].values())
            judge_unknown_as_zero_count += sum(c.get('original_classification') == 'unknown'
                                               and bool(i['eligible_rounds_by_role'][c['role']]) for c in checked)
        details.append({'id': i['id'], 'title': i['title'], 'from_role': i['from_role'], 'to_roles': i['to_roles'],
                        'score': value, 'recipients': checked})
    values = [d['score'] for d in details if d['score'] is not None]
    result.update(details=details, scored_items=len(values), unknown_items=len(items) - len(values),
                  unknown_recipients=unknown_count, weighted_score_sum=sum(values),
                  strict_binary_passed=values.count(1), unreceipted_as_zero_count=unreceipted_as_zero_count,
                  judge_unknown_as_zero_count=judge_unknown_as_zero_count)
    if receipt_status == 'matched' and len(values) == len(items):
        result.update(status='scored', handoff_completeness_rate=round(sum(values) / len(items), 4) if items else 0.0,
                       strict_binary_rate=round(values.count(1) / len(items), 4) if items else 0.0)
    return result
