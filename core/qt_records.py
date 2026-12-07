"""Read operational views without instantiating an engine or running a migration."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3


def _dice_profile_name_map(root):
    """Map string profile IDs to saved profile names without mutating settings."""
    settings_file = root / 'config' / 'settings.json'
    if not settings_file.is_file():
        return {}
    try:
        raw = json.loads(settings_file.read_text(encoding='utf-8'))
        profiles = raw.get('resume_profiles', []) if isinstance(raw, dict) else []
        return {
            str(item.get('id')): str(item.get('name') or f"Profile #{item.get('id')}")
            for item in profiles if isinstance(item, dict) and item.get('id') is not None
        }
    except Exception:
        return {}


def dice_outcomes(root, outcome):
    path = root / 'data' / 'bot_state.db'
    if outcome not in {'all','applied','already_applied','skipped','blocked','needs_review','unconfirmed','failed'}:
        raise ValueError('Unknown outcome filter')
    if not path.is_file():
        return []
    names = _dice_profile_name_map(root)
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        rows = []
        for row in conn.execute("""
            SELECT a.id, j.url AS job_url, j.title, j.company, j.location, a.outcome, a.reason,
                   a.resume_profile_id AS profile_id, a.created_at
            FROM application_attempts a JOIN jobs j ON j.job_key=a.job_key
            WHERE j.source='dice' AND (?='all' OR a.outcome=?)
            ORDER BY a.created_at DESC, a.rowid DESC LIMIT 100""", (outcome, outcome)):
            rec = dict(row)
            pid = str(rec.get('profile_id') or '').strip()
            reason = str(rec.get('reason') or '').strip()
            rec['resume'] = names.get(pid, f'Profile #{pid}' if pid else '—')
            rec['ats_score'] = reason if reason else ('Confirmed submission' if rec.get('outcome') == 'applied' else '—')
            created = str(rec.get('created_at') or '').strip()
            rec['recorded_at'] = created.replace('T', ' ')[:16] if created else '—'
            rows.append(rec)
        return rows


def outreach_contacts(root, filters, page):
    from core.outreach.review import clean, email_outcome, job_url, records_page, resume_decision
    settings_file = root / 'config' / 'outreach_settings.json'
    config = json.loads(settings_file.read_text(encoding='utf-8')) if settings_file.exists() else {}
    path = root / Path(config.get('outreach_excel_path', 'data/outreach_jobs.xlsx'))
    search, status, calling = filters
    if status not in {'All','Drafted','Sent','Needs Review','Failed','Not Drafted','Outcome unclear'}:
        raise ValueError('Unknown mail outcome filter')
    rows, total = records_page(path, page=page, search=search, status_filter=status,
                               calling_only=calling, hide_called=True)
    keys = dict(id='Dedup Hash', title='Job Title', company='Company', recruiter='Recruiter Name',
                email='Recruiter Email', phone='Phone', location='Location', resume='Resume Used',
                phone_status='Phone Status', description='Description', cc='CC', bcc='BCC',
                recorded_status='Status', source='Source', added='Posted Date', subject='Subject',
                body='Email Body')
    return [dict({k:clean(row.get(v)) for k,v in keys.items()}, email_status=email_outcome(row),
                 url=job_url(row), resume_decision=resume_decision(row)) for row in rows], total


def outreach_summary_counts(root):
    """Read non-destructive workbook outcome counts for the Nvoids dashboard."""
    from core.outreach.review import email_outcome, records_page
    settings_file = root / 'config' / 'outreach_settings.json'
    config = json.loads(settings_file.read_text(encoding='utf-8')) if settings_file.exists() else {}
    path = root / Path(config.get('outreach_excel_path', 'data/outreach_jobs.xlsx'))
    if not path.is_file():
        return {'collected': 0, 'pipeline': 0, 'drafted': 0, 'sent': 0, 'review': 0}
    rows, total = records_page(path, page=0, size=None, hide_called=False)
    drafted = sent = review = pipeline = 0
    for row in rows:
        out = email_outcome(row)
        if out == 'Drafted':
            drafted += 1
        elif out == 'Sent':
            sent += 1
        elif out in ('Needs Review', 'Failed', 'Outcome unclear'):
            review += 1
        else:
            pipeline += 1
    return {
        'collected': total,
        'pipeline': pipeline,
        'drafted': drafted,
        'sent': sent,
        'review': review,
    }


def _suggest_dice_review(outcome, reason, pending_q=''):
    out_cf = str(outcome or '').strip().casefold()
    rsn_cf = str(reason or '').strip().casefold()
    if out_cf == 'unconfirmed' or 'submission unconfirmed' in rsn_cf:
        return (
            '1. Issue: Submit started without final confirmation.\n'
            '2. Check Dice Applied Jobs in Chrome to confirm whether it went through.\n'
            '3. Action: Tick verification checkbox below -> click "Mark Applied (verified)" if submitted, or "Skip / Dismiss". Auto-replay stays blocked.'
        )
    if 'question' in rsn_cf or 'answer' in rsn_cf or out_cf == 'blocked':
        q_hint = f' (Pending question: "{pending_q}")' if pending_q else ''
        return (
            f'1. Issue: Required form question blocked submission.{q_hint}\n'
            '2. Fill in the truthful Question Answer below (saves for all future Dice jobs).\n'
            '3. Click "Verify Fix on This JD", then click "Approve Safe Retry".'
        )
    if 'attachment' in rsn_cf or 'upload' in rsn_cf or 'resume save' in rsn_cf or 'wizard advance' in rsn_cf:
        return (
            '1. Issue: Pre-submit résumé upload or Next-step advance hold.\n'
            '2. Pick/confirm the résumé profile below and click "Verify Fix on This JD" to verify file readability & ATS match.\n'
            '3. Click "Approve Safe Retry" (learns this review for future jobs).'
        )
    if 'no eligible' in rsn_cf or 'no suitable' in rsn_cf or 'ats' in rsn_cf:
        return (
            '1. Issue: No résumé met strict ATS selection gates.\n'
            '2. Select a Résumé profile below and click "Verify Fix on This JD" to inspect ATS score & missing keywords.\n'
            '3. Click "Approve Safe Retry" (applies learning for future similar roles) or "Skip / Dismiss".'
        )
    return (
        '1. Inspect the Stop Reason above.\n'
        '2. Pick a résumé or note below and click "Verify Fix on This JD".\n'
        '3. Click "Approve Safe Retry" or "Skip / Dismiss".'
    )


def dice_review_items(root):
    """Return latest Dice jobs currently held in needs_review, blocked, or unconfirmed states."""
    path = root / 'data' / 'bot_state.db'
    if not path.is_file():
        return []
    names = _dice_profile_name_map(root)
    q_by_url = {}
    q_db = root / 'data' / 'dice_questions.db'
    if q_db.is_file():
        try:
            with closing(sqlite3.connect(q_db.resolve().as_uri() + '?mode=ro', uri=True)) as qconn:
                qconn.row_factory = sqlite3.Row
                for qr in qconn.execute(
                    "SELECT j.job_url, q.pattern, q.question FROM question_jobs j "
                    "JOIN questions q USING(pattern) WHERE q.status='pending' ORDER BY q.last_seen DESC"
                ):
                    ukey = str(qr['job_url'] or '').strip().casefold().rstrip('/')
                    if ukey and ukey not in q_by_url:
                        q_by_url[ukey] = (str(qr['pattern'] or ''), str(qr['question'] or ''))
        except Exception:
            pass
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        phases = {}
        try:
            for w in conn.execute("SELECT lower(rtrim(item_key, '/')) AS k, phase FROM work_items WHERE bot='dice'"):
                phases[w['k']] = str(w['phase'] or '').strip().casefold()
        except Exception:
            pass
        rows = []
        seen = set()
        for row in conn.execute("""
            SELECT a.id, j.url AS job_url, j.title, j.company, j.location, j.payload_json,
                   a.outcome, a.reason, a.resume_profile_id AS profile_id, a.created_at
            FROM application_attempts a JOIN jobs j ON j.job_key=a.job_key
            WHERE j.source='dice'
            ORDER BY a.created_at DESC, a.rowid DESC
            LIMIT 500
        """):
            norm_key = str(row['job_url'] or '').strip().casefold().rstrip('/')
            if not norm_key or norm_key in seen:
                continue
            seen.add(norm_key)
            outcome_val = str(row['outcome'] or '').strip().casefold()
            if outcome_val not in {'needs_review', 'blocked', 'unconfirmed'}:
                continue
            pid = str(row['profile_id'] or '').strip()
            reason = str(row['reason'] or '').strip()
            phase = phases.get(norm_key, '')
            created = str(row['created_at'] or '').strip()
            q_pat, q_text = q_by_url.get(norm_key, ('', ''))
            desc_text = ''
            match_reason = ''
            try:
                payload = json.loads(row['payload_json'] or '{}')
                if isinstance(payload, dict):
                    desc_text = str(payload.get('Job Description') or payload.get('Description') or '')
                    match_reason = str(payload.get('Match Reason') or '')
            except Exception:
                pass
            prof_name = names.get(pid, f'Profile #{pid}' if pid else 'None / Held')
            rows.append({
                'id': str(row['job_url']),
                'job_url': str(row['job_url']),
                'title': str(row['title'] or 'Unknown'),
                'company': str(row['company'] or '—'),
                'location': str(row['location'] or '—'),
                'outcome': outcome_val.replace('_', ' ').title(),
                'resume': prof_name,
                'suggested_resume': names.get(pid, ''),
                'reason': reason or outcome_val,
                'match_reason': match_reason,
                'pending_question': q_text,
                'pending_question_pattern': q_pat,
                'description': desc_text[:2000],
                'suggestion': _suggest_dice_review(outcome_val, reason, q_text),
                'recorded_at': created.replace('T', ' ')[:16] if created else '—',
                'can_retry': 'Yes' if (outcome_val != 'unconfirmed' and phase != 'external_action_started') else 'Verify Dice first',
            })
        return rows


def _suggest_nvoids_review(outcome, status, error, suggested_resume=''):
    text = f'{status} {error}'.casefold()
    if 'unconfirmed' in text or outcome == 'Outcome unclear':
        extra = ' Outlook Web could not confirm the résumé attachment.' if 'attachment' in text else ''
        return (
            f'1. Issue: Compose/send began before confirmation.{extra}\n'
            '2. Check Outlook Drafts/Sent in Chrome and close any stray compose editor.\n'
            '3. Action: Tick verification checkbox below -> click "Mark Drafted/Sent" if already completed, '
            'or click "Verify Fix on This JD" then "Release & Re-queue".'
        )
    if 'no eligible ats resume' in text or 'resume' in text:
        hint = f" Top candidate: '{suggested_resume}'." if suggested_resume else ''
        return (
            f'1. Issue: No résumé passed strict ATS gates.{hint}\n'
            '2. Choose an Assign/override résumé below and click "Verify Fix on This JD" to test file & score.\n'
            '3. Click "Release & Re-queue" (keeps review learning enabled for future similar roles) or "Skip / Dismiss".'
        )
    if 'failed' in outcome.casefold() or 'error:' in text:
        return (
            '1. Issue: Provider dispatch failed before completion.\n'
            '2. Check Email Config / provider connection, then click "Verify Fix on This JD".\n'
            '3. Click "Release & Re-queue" or "Skip / Dismiss".'
        )
    return (
        '1. Inspect the Stop Reason below.\n'
        '2. Pick a Résumé override if needed and click "Verify Fix on This JD".\n'
        '3. Click "Release & Re-queue" or "Skip / Dismiss".'
    )


def nvoids_review_items(root):
    """Return Nvoids jobs needing review, clarification, or failure resolution."""
    from core.outreach.review import clean, email_outcome, job_url, records_page, resume_decision
    settings_file = root / 'config' / 'outreach_settings.json'
    config = json.loads(settings_file.read_text(encoding='utf-8')) if settings_file.exists() else {}
    excel_path = root / Path(config.get('outreach_excel_path', 'data/outreach_jobs.xlsx'))
    if not excel_path.is_file():
        return []
    rows, _ = records_page(excel_path, page=0, size=None, hide_called=False)
    db_errors = {}
    db_path = root / 'data' / 'bot_state.db'
    if db_path.is_file():
        try:
            with closing(sqlite3.connect(db_path.resolve().as_uri() + '?mode=ro', uri=True)) as conn:
                conn.row_factory = sqlite3.Row
                for r in conn.execute("SELECT message_key, status, error FROM outreach_messages"):
                    db_errors[str(r['message_key'])] = (clean(r['status']), clean(r['error']))
        except Exception:
            pass
    items = []
    for row in rows:
        out = email_outcome(row)
        if out not in {'Needs Review', 'Failed', 'Outcome unclear'}:
            continue
        key = clean(row.get('Dedup Hash'))
        rec_status = clean(row.get('Status'))
        _, err = db_errors.get(key, ('', ''))
        reason = rec_status or out
        if err and err not in reason:
            reason = f'{reason} — {err}' if reason else err
        decision = resume_decision(row)
        suggested_resume = ''
        raw_assess = row.get('Resume Assessment')
        try:
            assess = json.loads(raw_assess) if isinstance(raw_assess, str) else raw_assess
            top = (assess.get('rankings') or [None])[0] if isinstance(assess, dict) else None
            if isinstance(top, dict):
                suggested_resume = clean(top.get('name'))
        except Exception:
            pass
        if not suggested_resume and clean(row.get('Resume Used')) not in {'', 'None', 'Default', 'Default/None'}:
            suggested_resume = clean(row.get('Resume Used'))
        unconfirmed = rec_status.casefold().startswith('unconfirmed:') or out == 'Outcome unclear'
        items.append({
            'id': key,
            'title': clean(row.get('Job Title')) or 'Unknown',
            'company': clean(row.get('Company')) or '—',
            'recruiter': clean(row.get('Recruiter Name')) or '—',
            'email': clean(row.get('Recruiter Email')) or '—',
            'outcome': out,
            'resume': clean(row.get('Resume Used')) or 'None',
            'suggested_resume': suggested_resume,
            'reason': reason,
            'suggestion': _suggest_nvoids_review(out, rec_status, err, suggested_resume),
            'recorded_status': rec_status,
            'resume_decision': decision,
            'url': job_url(row),
            'description': clean(row.get('Description'))[:2000],
            'can_requeue': 'Verify mailbox first' if unconfirmed else 'Yes',
        })
    return items


def verify_review_fix(
    root: Path,
    bot: str,
    item: dict,
    *,
    resume_override: str = '',
    question_pattern: str = '',
    answer_text: str = '',
    verified_site: bool = False,
) -> dict:
    """Offline check of a proposed review fix against this held item's stored data."""
    settings_file = root / 'config' / 'settings.json'
    dice_cfg = {}
    if settings_file.is_file():
        try:
            dice_cfg = json.loads(settings_file.read_text(encoding='utf-8'))
        except Exception:
            dice_cfg = {}
    profiles = dice_cfg.get('resume_profiles', []) if isinstance(dice_cfg, dict) else []
    chosen_name = str(resume_override or '').strip()
    if chosen_name in {'Keep existing / Auto-Match', 'Keep existing / Auto-select', 'None', 'Default/None'}:
        chosen_name = ''
    if not chosen_name and str(item.get('resume') or '').strip() not in {'', '—', 'None', 'Default', 'Default/None', 'None / Held'}:
        chosen_name = str(item.get('resume') or '').strip()

    chosen_prof = next((p for p in profiles if str(p.get('name') or '').strip().lower() == chosen_name.lower()), None) if chosen_name else None
    lines = []
    blockers = []

    if chosen_name and not chosen_prof:
        blockers.append(f"Selected résumé profile '{chosen_name}' was not found in saved profiles.")
    elif chosen_prof:
        fp = str(chosen_prof.get('file_path') or '').strip()
        if not fp or not Path(fp).is_file():
            blockers.append(f"Résumé file for '{chosen_name}' is missing on disk: {fp or '(empty)'}")
        else:
            from core.ats_resume_bank import file_hash
            try:
                digest = file_hash(fp)
                lines.append(f"File verified: {Path(fp).name} (SHA-256 {digest[:10]}…)")
            except Exception as exc:
                blockers.append(f"Résumé file could not be read/hashed: {exc}")

    title = str(item.get('title') or '').strip()
    desc = str(item.get('description') or '').strip()
    if bot == 'dice':
        outcome_cf = str(item.get('outcome') or '').strip().casefold()
        if outcome_cf == 'unconfirmed' and not verified_site:
            blockers.append('Submit status is Unconfirmed: check Applied Jobs on Dice and tick the verification box first.')
        if str(item.get('pending_question_pattern') or '').strip() or question_pattern.strip():
            qpat = (question_pattern or item.get('pending_question_pattern') or '').strip()
            if not answer_text.strip():
                blockers.append(f"Missing answer for question pattern '{qpat}'. Enter your truthful answer first.")
            else:
                lines.append(f"Answer ready: '{qpat}' -> '{answer_text.strip()}' (will save to explicit answers for future jobs).")
    else:
        unconfirmed = (
            str(item.get('recorded_status') or '').strip().casefold().startswith('unconfirmed:')
            or str(item.get('outcome') or '').strip() == 'Outcome unclear'
        )
        if unconfirmed and not verified_site:
            blockers.append('Mailbox status is Unconfirmed: check Outlook Drafts/Sent and tick the verification box before re-queuing.')

    target_profs = [chosen_prof] if chosen_prof else profiles
    if target_profs and (desc or title):
        try:
            from core.ats_resume_bank import apply_auto_mode_defaults, select_resumes
            from core.matcher import ResumeMatcher
            cfg_for_bank = dict(dice_cfg)
            if bot == 'nvoids' and (root / 'config' / 'outreach_settings.json').is_file():
                cfg_for_bank.update(json.loads((root / 'config' / 'outreach_settings.json').read_text(encoding='utf-8')))
            cfg_for_bank = apply_auto_mode_defaults(cfg_for_bank)
            matcher = ResumeMatcher(target_profs)
            sel = select_resumes(target_profs, title, desc or title, cfg_for_bank, legacy_matcher=matcher)
            top = sel.eligible[0] if sel.eligible else (sel.rankings[0] if sel.rankings else None)
            if top:
                matched_kws = sorted(set(list(top.get('matched_uni', [])) + list(top.get('matched_gen', []))))
                missing_kws = list(top.get('missing_keywords', []))[:8]
                lines.append(
                    f"Tested résumé: {top.get('name', chosen_name or '—')} | "
                    f"ATS: {top.get('ats_score', top.get('score', 0))}/100 | "
                    f"Coverage: {top.get('coverage', 0)}%"
                )
                if matched_kws:
                    lines.append('Matched keywords: ' + ', '.join(matched_kws[:12]))
                if missing_kws:
                    lines.append('Remaining JD keywords: ' + ', '.join(missing_kws))
                if not sel.eligible and sel.review_reason and not chosen_prof:
                    lines.append(f'Strict bank note: {sel.review_reason}')
            elif chosen_prof:
                lines.append(f"Selected résumé '{chosen_prof.get('name')}' verified readable for manual review override.")
        except Exception as exc:
            lines.append(f'ATS preview note: {exc}')

    if blockers:
        return {
            'ok': False,
            'pill': 'Still blocked',
            'kind': 'red' if not lines else 'amber',
            'report': '\n'.join(['STATUS: NEEDS ATTENTION', *blockers, *lines]),
        }
    return {
        'ok': True,
        'pill': 'Verified ready',
        'kind': 'green',
        'report': '\n'.join(['STATUS: VERIFIED READY (safe to apply / re-queue)', *(lines or ['No remaining blockers detected.'])]),
    }


def record_review_learning(root: Path, profiles: list[dict], chosen_name: str, items: list[dict]) -> list[str]:
    """Persist approved review decisions into LearningEngine and ATS tie-break feedback."""
    learned: list[str] = []
    if not items or not profiles:
        return learned
    from core.learning_engine import LearningEngine
    from core.ats_resume_bank import file_hash
    from core.resume_selection_feedback import FEEDBACK

    override = str(chosen_name or '').strip()
    if override in {'Keep existing / Auto-Match', 'Keep existing / Auto-select', 'None', 'Default/None'}:
        override = ''

    le = LearningEngine(str(root / 'data' / 'learning_v3.db'))
    try:
        for rec in items:
            target = override or str(rec.get('resume') or rec.get('suggested_resume') or '').strip()
            if not target or target in {'—', 'None', 'Default', 'Default/None', 'None / Held'}:
                continue
            prof = next((p for p in profiles if str(p.get('name') or '').strip().lower() == target.lower()), None)
            if not prof or prof.get('id') is None:
                continue
            title = str(rec.get('title') or '').strip()
            desc = str(rec.get('description') or title).strip()
            if title:
                le.record_success(prof['id'], title, desc, source='manual')
            fp = str(prof.get('file_path') or '').strip()
            if fp and Path(fp).is_file():
                try:
                    FEEDBACK.record(prof.get('role_family') or 'general', file_hash(fp), accepted=True)
                except Exception:
                    pass
            if str(prof.get('name') or target) not in learned:
                learned.append(str(prof.get('name') or target))
    finally:
        le.close()
    return learned
