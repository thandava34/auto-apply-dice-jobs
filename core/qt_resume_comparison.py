"""Run the existing comparison-only bank algorithm; never attach a file or apply."""
import json
from pathlib import Path


def compare_saved_bank(config_file, bot, title, jd, check_only):
    from core.ats_resume_bank import BANK, select_resumes

    config = json.loads(config_file.read_text(encoding='utf-8'))
    profiles = config['resume_profiles']
    if not isinstance(profiles, list):
        raise ValueError('Invalid profile library')
    if check_only:
        rows = []
        for item in profiles:
            if item.get('enabled', True) is False:
                continue
            try:
                BANK.read(item.get('file_path'))
                status = 'Readable'
            except (ValueError, TypeError, OSError):
                status = 'Unreadable or missing'
            rows.append(dict(id=item.get('id'), name=item.get('name'), status=status))
        return rows, f'Checked {len(rows)} enabled résumé files.'
    settings = dict(config if bot == 'dice' else json.loads(
        config_file.with_name('outreach_settings.json').read_text(encoding='utf-8')))
    settings.setdefault('resume_selection_mode', 'combined')
    from core.ats_resume_bank import apply_auto_mode_defaults
    settings = apply_auto_mode_defaults(settings)
    matcher = history = None
    try:
        if settings['resume_selection_mode'] in ('combined', 'existing'):
            from core.learning_engine import LearningEngine
            from core.matcher import ResumeMatcher
            path = Path(settings.get('learning_db_path', config_file.parent.parent / 'data' / 'learning_v3.db'))
            if path.is_file():
                history = LearningEngine(str(path), read_only=True)
            sem_matcher = None
            if settings.get('semantic_enabled', True) and settings['resume_selection_mode'] == 'combined':
                try:
                    from core.semantic_matcher import get_shared_semantic_matcher
                    sem_matcher = get_shared_semantic_matcher(profiles)
                except Exception:
                    sem_matcher = None
            matcher = ResumeMatcher(profiles, semantic_matcher=sem_matcher, learning_engine=history,
                                    gen_score_cap=settings.get('gen_score_cap', 12),
                                    unique_score_cap=settings.get('unique_score_cap', 30))
        result = select_resumes(profiles, title, jd, settings, legacy_matcher=matcher, revised=True)
    finally:
        if history is not None:
            history.close()
    rows = []
    selected = result.eligible[0] if result.eligible else None
    for item in result.rankings:
        row = {k: item[k] for k in ('id', 'name', 'coverage', 'file_path', 'review_reason',
                                     'missing_must_have', 'evidence') if k in item}
        if 'must_have_verified' in item and 'must_have_total' in item:
            row['Must-haves verified'] = f"{item['must_have_verified']}/{item['must_have_total']}"
        if selected and item.get('id') == selected.get('id') and item.get('file_hash') == selected.get('file_hash'):
            row['selected'] = True
            try:
                _, digest, resume_text = BANK.read(item.get('file_path'))
                if digest == item.get('file_hash'):
                    row['Local extracted text'] = resume_text[:12000]
            except (OSError, ValueError, TypeError):
                pass
        row.update(score=item.get('ats_score', item.get('score')), readability=item.get('ats_readability'),
                   confidence=item.get('selection_confidence'), status='Eligible' if item.get('eligible') else 'Needs review')
        rows.append(row)
    winner = selected.get('name') if selected else None
    return rows, ('Comparison pick: ' + str(winner) if winner else 'Needs review: ' + result.review_reason)
