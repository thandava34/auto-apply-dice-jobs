"""Read-only, bounded-page views of outreach records."""
from openpyxl import load_workbook
import re
import json
from pathlib import Path
from io import BytesIO
from urllib.parse import urlsplit


def clean(value):
    text = str(value or '').strip()
    return '' if text.casefold() in {'nan', 'none', 'nat'} else text


def job_url(record):
    value = clean(record.get('Job URL'))
    try:
        parsed = urlsplit(value)
        return value if parsed.scheme in {'http', 'https'} and parsed.hostname else ''
    except ValueError:
        return ''


def resume_decision(record):
    """Summarize the stored evidence without rerunning résumé selection."""
    raw = record.get('Resume Assessment')
    if not raw:
        return 'Not recorded'
    try:
        assessment = json.loads(raw) if isinstance(raw, str) else raw
        disposition = clean(assessment.get('disposition')) or 'Not recorded'
        reason = clean(assessment.get('review_reason'))
        rankings = assessment.get('rankings') or []
        top = rankings[0] if isinstance(rankings, list) and rankings else None
    except (ValueError, TypeError, AttributeError):
        return 'Stored assessment is unavailable or truncated; full evidence may remain in SQLite'
    parts = [f'Decision: {disposition.replace("_", " ").title()}']
    if isinstance(top, dict):
        parts.append(
            f"Top assessment: {clean(top.get('name')) or 'Unnamed résumé'} — "
            f"{top.get('ats_score', top.get('score', 'Not recorded'))}/100, "
            f"{top.get('coverage', 'Not recorded')}% assessed coverage"
        )
    if reason:
        parts.append('Reason: ' + reason)
    return '\n'.join(parts)


def email_outcome(record):
    status = clean(record.get('Status')).casefold()
    flag = clean(record.get('Email Sent?')).casefold()
    if status.startswith(('unconfirmed', 'review', 'needs review', 'needs_review')) or flag == 'review':
        return 'Needs Review'
    if status.startswith(('error', 'failed')):
        return 'Failed'
    if status == 'sent':
        return 'Outcome unclear' if flag == 'drafted' else 'Sent'
    if status in {'draft', 'drafted'}:
        return 'Drafted'
    if flag == 'drafted':
        return 'Drafted'
    if flag in {'yes', 'sent'}:
        return 'Outcome unclear'
    if status.startswith(('pending', 'queued', 'skipped', 'call pending', 'no email')) or flag == 'no':
        return 'Not Drafted'
    return 'Outcome unclear'


def needs_calling(record):
    phone = clean(record.get('Phone'))
    handled = ('called', 'skipped')
    return (len(re.sub(r'\D', '', phone)) >= 7
            and not clean(record.get('Phone Status')).casefold().startswith(handled)
            and not clean(record.get('Status')).casefold().startswith(handled))


def records_page(path, page=0, size=50, search='', failed_only=False,
                 status_filter='All', calling_only=False, hide_called=False):
    search = clean(search)
    if page < 0 or (size is not None and not 1 <= size <= 100) or (size is None and page != 0):
        raise ValueError('Invalid page size or offset')
    if not Path(path).exists():
        return [], 0
    # Snapshot the export before parsing. openpyxl otherwise keeps the source
    # file handle open for the whole background scan, which can block an atomic
    # phone/status update or window teardown on Windows.
    workbook = load_workbook(BytesIO(Path(path).read_bytes()), read_only=True, data_only=True)
    try:
        iterator = workbook.active.iter_rows(values_only=True)
        headers = next(iterator, ())
        col_idx = {name: idx for idx, name in enumerate(headers)}
        idx_status = col_idx.get('Status')
        idx_email_sent = col_idx.get('Email Sent?')
        idx_phone_status = col_idx.get('Phone Status')
        idx_phone = col_idx.get('Phone')
        search_indices = [
            col_idx[k] for k in ('Recruiter Email', 'Company', 'Job Title', 'Phone', 'Recruiter Name')
            if k in col_idx
        ]
        empty_tokens = {'', 'nan', 'none', 'nat'}
        search_cf = search.casefold()
        count, records = 0, []

        def cell(row_vals, idx):
            return row_vals[idx] if idx is not None and idx < len(row_vals) else None

        for values in iterator:
            has_content = False
            for value in values:
                if value is None:
                    continue
                if isinstance(value, str):
                    stripped = value.strip()
                    if not stripped or stripped.casefold() in empty_tokens:
                        continue
                has_content = True
                break
            if not has_content:
                continue
            status_val = cell(values, idx_status)
            email_sent_val = cell(values, idx_email_sent)
            if status_filter != 'All' and email_outcome({'Status': status_val, 'Email Sent?': email_sent_val}) != status_filter:
                continue
            phone_status_val = cell(values, idx_phone_status)
            called = (
                clean(phone_status_val).casefold().startswith('called')
                or clean(status_val).casefold().startswith('called')
            )
            # The job browser hides completed calls until an explicit search.
            # Other callers (including bulk actions) keep their existing rules.
            search_history = hide_called and bool(search) and called
            if hide_called and called and not search:
                continue
            if calling_only and not needs_calling({
                'Phone': cell(values, idx_phone),
                'Phone Status': phone_status_val,
                'Status': status_val,
            }) and not search_history:
                continue
            if failed_only and not str(status_val or '').startswith(('Error:', 'Unconfirmed:')):
                continue
            if search and search_cf not in ' '.join(str(cell(values, i) or '') for i in search_indices).casefold():
                continue
            if size is None or page * size <= count < (page + 1) * size:
                records.append(dict(zip(headers, values)))
            count += 1
        return records, count
    finally:
        workbook.close()
