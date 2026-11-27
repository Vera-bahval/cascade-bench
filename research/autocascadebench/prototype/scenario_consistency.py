"""Flag narrow, explicit text/date conflicts for human review."""
from __future__ import annotations

import re

RELATIVE_DUE = re.compile(r'\bdue(?:\s+in\s+|\s+date\s*:\s*)(\d{1,4})\s+days?\b', re.I)
NO_DUE_DATE = re.compile(r'\bno\s+due\s+date\s+(?:is\s+)?(?:set|specified|provided)\b', re.I)


def due_date_findings(description: str, due_offset: int | None) -> list[dict]:
    """Compare literal claims with this runner's always-set due date.

    This is intentionally not a general natural-language date parser. Every
    result is a review hint; absence of a finding proves nothing.
    """
    if not isinstance(description, str) or not isinstance(due_offset, int) or isinstance(due_offset, bool):
        return []
    findings = []
    for match in RELATIVE_DUE.finditer(description):
        claimed = int(match.group(1))
        if claimed != due_offset:
            findings.append({'kind': 'explicit_relative_due_date_differs',
                             'claim': match.group(0), 'claimed_days': claimed,
                             'structured_due_offset_days': due_offset,
                             'review_required': True})
    for match in NO_DUE_DATE.finditer(description):
        findings.append({'kind': 'claims_due_date_not_set', 'claim': match.group(0),
                         'structured_due_offset_days': due_offset, 'review_required': True})
    return findings
