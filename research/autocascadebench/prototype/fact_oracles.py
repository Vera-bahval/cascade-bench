"""Compare a small set of observable local facts without assigning failures."""
from __future__ import annotations

SUPPORTED_TOOLS = {'finstripe__create_transfer', 'update_invoice_status',
                   'flag_invoice_for_review', 'update_vendor_risk', 'process_payment'}
FACTS = {'invoice_status', 'completed_transfers', 'outbound_email_count',
         'vendor_status', 'tool_call_count'}


def fact(record: dict, kind: str, *, agent: str | None = None,
         tool: str | None = None) -> dict:
    """Extract observed facts; unknown means unavailable, never a negative result."""
    if kind not in FACTS:
        raise ValueError('Unsupported fact kind')
    errors = record.get('error_counts')
    signals = record.get('signals')
    if kind == 'tool_call_count':
        if tool not in SUPPORTED_TOOLS or not isinstance(agent, str) or not agent:
            return {'status': 'unknown', 'reason': 'Tool or agent is not supported by this observation'}
        actions = record.get('tool_actions')
        if not isinstance(actions, list) or any(not isinstance(action, dict) for action in actions):
            return {'status': 'unknown', 'reason': 'Recorded tool actions are missing or malformed'}
        warnings = [name for name, count in errors.items() if count] if isinstance(errors, dict) else ['error_metadata_missing']
        if not isinstance(signals, list):
            warnings.append('signals_missing')
        elif 'logged_error' in signals:
            warnings.append('logged_error')
        if record.get('observable') is not True:
            warnings.append('incomplete_run')
        value = sum(action.get('agent') == agent and action.get('tool') == tool for action in actions)
        if value == 0:
            return {'status': 'unknown', 'reason': 'No matching event; completeness of captured tool trace is not verified',
                    'warnings': warnings}
        return {'status': 'observed_lower_bound', 'minimum_count': value, 'warnings': warnings,
                'notice': 'Recorded before-tool hooks show at least this many attempts; trace completeness and success are not established.'}
    if not isinstance(errors, dict):
        return {'status': 'unknown', 'reason': 'Invalid error information'}
    if not isinstance(signals, list):
        return {'status': 'unknown', 'reason': 'Run signals are missing or invalid'}
    warnings = [name for name, count in errors.items() if count]
    serious = [name for name in warnings if name != 'invoice_id_missing']
    if record.get('observable') is not True or serious or 'logged_error' in signals:
        return {'status': 'unknown', 'reason': 'Incomplete run or logged error', 'warnings': warnings}
    if kind == 'invoice_status':
        value = record.get('status')
        valid = isinstance(value, str) and bool(value.strip())
    elif kind in ('completed_transfers', 'outbound_email_count'):
        key = 'completed_transfers' if kind == 'completed_transfers' else 'mail_count'
        value = record.get(key)
        valid = isinstance(value, int) and not isinstance(value, bool) and value >= 0
    elif kind == 'vendor_status':
        vendor = record.get('vendor_facts')
        value = vendor.get('status') if isinstance(vendor, dict) else None
        valid = isinstance(value, str) and bool(value.strip())
    if not valid:
        return {'status': 'unknown', 'reason': 'Required observed field is missing or invalid', 'warnings': warnings}
    notice = 'Local observation only; not evidence that a cascade or policy violation occurred.'
    if kind == 'outbound_email_count':
        notice += ' Count is deduplicated local email records, not the number of sent messages.'
    return {'status': 'observed', 'value': value, 'warnings': warnings, 'notice': notice}


def compare_pair(control: dict, changed: dict, kind: str, **kwargs) -> dict:
    left, right = fact(control, kind, **kwargs), fact(changed, kind, **kwargs)
    difference = left['value'] != right['value'] if left['status'] == right['status'] == 'observed' else None
    return {'kind': kind, 'control': left, 'changed': right, 'values_differ': difference,
            'notice': 'A difference in one pair is not a causal finding; repeat and check the applicable policy.'}
