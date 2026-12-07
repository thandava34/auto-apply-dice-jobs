"""Qt-independent controller for Nvoids collection and pending drafts."""
from hashlib import sha256
import inspect
import json
from pathlib import Path
import re
import threading
import time
from datetime import datetime

from utils.process_lock import instance_lock
from core.run_telemetry import RunTelemetryTracker

_EMAIL_REDACT_RE = re.compile(r'[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}')
_WIN_PATH_REDACT_RE = re.compile(r'[A-Za-z]:\\[^\s\'"<>|]+')


def _redact_log_text(text: str) -> str:
    """Strip email addresses and Windows file paths before emitting UI/disk events."""
    cleaned = _EMAIL_REDACT_RE.sub('[redacted-email]', str(text or ''))
    cleaned = _WIN_PATH_REDACT_RE.sub('[path]', cleaned)
    return cleaned.strip()


PROVIDERS = {'outlook', 'outlook_web', 'outlook_api', 'gmail_api', 'gmail_web', 'zoho_web'}
# Only these non-secret values cross the UI signal boundary.
VISIBLE = ('email_provider', 'send_mode', 'daily_cap', 'cycle_cap', 'cc_email', 'bcc_email',
           'target_resume', 'require_resume_attachment', 'nvoids_queries', 'nvoids_limit',
           'nvoids_max_age_hours', 'always_accept_titles', 'exclude_keywords', 'my_core_skills',
           'min_match_score', 'headless', 'continuous_mode', 'rest_time_mins',
           'resume_selection_mode', 'ats_bank_minimum', 'ats_bank_coverage', 'ats_readability_minimum',
           'ats_confidence_minimum', 'hybrid_legacy_weight', 'ats_bank_margin',
           'draft_best_available_resume','ats_draft_fallback_minimum','fallback_to_legacy_keywords','excluded_email_addresses',
           'excluded_vendor_domains','cooldown_hours','content_dup_days','reservation_timeout_minutes')


def saved_batch(settings_path):
    outreach = settings_path.with_name('outreach_settings.json').read_bytes()
    dice = settings_path.read_bytes()
    settings = json.loads(outreach)
    profiles = json.loads(dice)['resume_profiles']
    if not isinstance(settings, dict) or not isinstance(profiles, list):
        raise ValueError('Invalid saved settings')
    if settings.get('email_provider') == 'outlook_graph':
        settings['email_provider'] = 'outlook_api'
    if settings.get('email_provider') not in PROVIDERS:
        raise ValueError('Choose a supported provider')
    # Refuse to fall back to another account, an unlimited cap or weaker filters.
    for key in ('daily_cap', 'cycle_cap'):
        if type(settings.get(key)) is not int or settings[key] < 0:
            raise ValueError('Invalid saved capacity')
    for key in ('excluded_email_addresses', 'excluded_vendor_domains', 'target_resume'):
        if not isinstance(settings.get(key), str):
            raise ValueError('Missing saved outreach settings')
    for key in ('ats_bank_minimum', 'ats_bank_coverage', 'ats_readability_minimum',
                'ats_confidence_minimum', 'ats_bank_margin', 'hybrid_legacy_weight'):
        if key in settings and not 0 <= float(settings[key]) <= 100:
            raise ValueError('Invalid saved ATS threshold')
    if settings.get('resume_selection_mode', 'combined') not in ('combined', 'ats', 'existing'):
        raise ValueError('Invalid saved selection mode')
    settings.pop('_outlook_send_approved', None)
    from core.ats_resume_bank import apply_auto_mode_defaults
    settings = apply_auto_mode_defaults(settings)
    # Dice answers, training, theme_mode and weekly scan timestamps are not part
    # of an outreach confirmation. Profile changes still invalidate that snapshot.
    sig_settings = dict(settings)
    sig_settings.pop('theme_mode', None)
    outreach_sig = json.dumps(sig_settings, sort_keys=True, separators=(',', ':')).encode('utf-8')
    profile_snapshot = json.dumps(profiles, sort_keys=True, separators=(',', ':')).encode('utf-8')
    signature = (sha256(outreach_sig).digest(), sha256(profile_snapshot).digest())
    return settings, profiles, signature


def open_pipeline(settings, profiles):
    from core.credential_store import transform_config_secrets, unprotect_secret
    from core.groq_config import get_groq_key
    from core.outreach.outreach_pipeline import OutreachPipeline
    effective = transform_config_secrets(settings, unprotect_secret)
    effective['groq_api_key'] = get_groq_key()
    return OutreachPipeline(effective, profiles)


def collection_settings(settings):
    queries = settings.get('nvoids_queries')
    limit = settings.get('nvoids_limit')
    if not isinstance(queries, str) or not queries.strip() or type(limit) is not int or limit < 1:
        return None
    try:
        cooldown = float(settings.get('cooldown_hours', 48))
    except (TypeError, ValueError):
        return None
    if not 0 <= cooldown < float('inf'):
        return None
    return dict(queries=queries, limit=limit, skip_email=True,
                max_age_hours=settings.get('nvoids_max_age_hours', 24),
                continuous_loop=settings.get('continuous_mode', False),
                rest_time_mins=settings.get('rest_time_mins', 5),
                my_core_skills=settings.get('my_core_skills', ''),
                min_match_score=settings.get('min_match_score', 30),
                always_accept_titles=settings.get('always_accept_titles', ''),
                exclude_keywords=settings.get('exclude_keywords', ''),
                excluded_vendor_domains=settings['excluded_vendor_domains'],
                excluded_email_addresses=settings['excluded_email_addresses'],
                headless=settings.get('headless', False),
                email_recontact_days=cooldown / 24)


def open_scraper(**kwargs):
    from core.outreach.nvoids_scraper import NvoidsScraper
    from core.groq_config import get_groq_key
    return NvoidsScraper(groq_api_key=get_groq_key(), **kwargs)


class DraftBatch:
    def __init__(self, settings_path, factory=open_pipeline, scraper_factory=open_scraper,
                 allow_send=False, allow_autopilot=False):
        self.path = Path(settings_path).resolve()
        self.factory = factory
        self.scraper_factory = scraper_factory
        self.allow_send = bool(allow_send)
        self.allow_autopilot = bool(allow_autopilot)
        self.lock = threading.RLock()
        self.thread = self.pipeline = self.scraper = self.signature = None
        self.available = set()
        self.status = 'offline'
        self._telemetry = RunTelemetryTracker()
        self._run_log_handle = None

    def initialize(self, bridge):
        self.bridge = bridge
        self.refresh()

    def refresh(self):
        try:
            settings, _, signature = saved_batch(self.path)
        except (KeyError, ValueError, OSError, TypeError):
            return
        fields = {k: settings[k] for k in VISIBLE if k in settings}
        if 'nvoids_queries' in fields and isinstance(fields['nvoids_queries'], str):
            fields['nvoids_queries'] = [q.strip() for q in fields['nvoids_queries'].split(',') if q.strip()]
        with self.lock:
            if self.thread is not None:
                return
            self.signature = signature
            send_mode = settings.get('send_mode', 'draft')
            allowed_modes = ('draft', 'send') if self.allow_send else ('draft',)
            self.available = {'draft'} if send_mode in allowed_modes else set()
            if collection_settings(settings):
                self.available.add('collect')
                if self.allow_autopilot and send_mode in allowed_modes:
                    self.available.add('autopilot')
            self.status = 'ready' if self.available else 'offline'
            if getattr(self, 'bridge', None) is not None:
                self.bridge.snapshot.emit('nvoids', {'fields': fields, 'status': self.status})
                if 'draft' not in self.available and not self.allow_send:
                    self.bridge.request_finished.emit('nvoids', {'message': 'Qt batch processing requires saved Draft mode; Send remains disconnected.'})

    def capabilities(self):
        with self.lock:
            if self.thread is None:
                return set(self.available)
            if self.status == 'paused':
                return {'resume', 'stop'}
            if self.status == 'running':
                return {'pause', 'stop', 'skip'}
            return {'stop'} if self.status == 'preparing' else set()

    def idle(self):
        with self.lock:
            return self.thread is None

    def request(self, action, payload):
        with self.lock:
            if action not in self.capabilities():
                raise ValueError('Operation unavailable')
            if action in ('draft', 'collect', 'autopilot'):
                if action == 'draft':
                    mode = payload.get('send_mode')
                    if mode == 'draft':
                        if (set(payload) != {'confirmed_draft', 'daily_cap', 'cycle_cap', 'send_mode'}
                                or payload.get('confirmed_draft') is not True):
                            raise ValueError('Explicit draft confirmation required')
                    elif mode == 'send':
                        if payload.get('confirmed_send') is not True:
                            raise ValueError('Explicit send confirmation required')
                    else:
                        raise ValueError('Invalid delivery mode')
                if action == 'collect' and (set(payload) != {'confirmed_collect'} or payload['confirmed_collect'] is not True):
                    raise ValueError('Explicit collection confirmation required')
                if action == 'autopilot':
                    if payload.get('confirmed_autopilot') is not True:
                        raise ValueError('Explicit auto-pilot confirmation required')
                    if payload.get('send_mode') == 'send' and payload.get('confirmed_send') is not True:
                        raise ValueError('Explicit send confirmation required')
                tel_id = self._telemetry.start_new_run('preparing')
                self.thread = threading.Thread(target=self._work, args=(action, dict(payload), tel_id), name='Nvoids-' + action)
                self._state('preparing', telemetry_id=tel_id)
                try:
                    self.thread.start()
                except BaseException:
                    self.thread = None
                    self._state('failed', telemetry_id=tel_id)
                    raise
            elif action == 'stop':
                if self.pipeline:
                    self.pipeline.stop_flag = True
                    self.pipeline.pause_flag = False
                if self.scraper:
                    self.scraper.stop_flag = True
                    self.scraper.pause_flag = False
                self._state('stopping')
            elif action == 'skip':
                target = self.scraper or self.pipeline
                target.skip_flag = True
            else:
                if self.pipeline:
                    self.pipeline.pause_flag = action == 'pause'
                if self.scraper:
                    self.scraper.pause_flag = action == 'pause'
                paused = (self.pipeline.pause_flag if self.pipeline else False) or (self.scraper.pause_flag if self.scraper else False)
                self._state('paused' if paused else 'running')

    def _state(self, status, telemetry_id=None, **patch):
        self.status = status
        if telemetry_id is not None:
            if not self._telemetry.set_status(status, telemetry_id):
                return
            tel = self._telemetry.payload(telemetry_id)
        else:
            self._telemetry.set_status(status)
            tel = self._telemetry.payload()
        if tel is not None and 'run_telemetry' not in patch:
            patch['run_telemetry'] = tel
        self.bridge.snapshot.emit('nvoids', dict(status=status, counter_scope='run', **patch))

    def _emit_event(self, level: str, message: str) -> None:
        ts = datetime.now().strftime('%H:%M:%S')
        lvl = str(level or 'INFO').upper()
        msg = _redact_log_text(message)
        if not msg:
            return
        with self.lock:
            fh = self._run_log_handle
            if fh is not None:
                try:
                    fh.write(f'{ts} [{lvl}] {msg}\n')
                    fh.flush()
                except Exception:
                    pass
        if getattr(self, 'bridge', None) is not None:
            self.bridge.event.emit('nvoids', {'time': ts, 'level': lvl, 'message': msg})

    def _progress(self, line):
        # Emit known milestones cleanly while redacting emails, tokens, paths, or account details.
        text = str(line or '').strip()
        if not text:
            return
        if text.startswith('[Pipeline] Selected resume ['):
            detail = text[len('[Pipeline] '):].strip()
            self._emit_event('MATCH', detail)
        elif text.startswith('[Pipeline] Drafting ['):
            detail = text[len('[Pipeline] '):].split('| Scraped:', 1)[0].strip()
            self._emit_event('INFO', detail)
        elif text.startswith('[Pipeline] [SUCCESS]'):
            detail = text[len('[Pipeline] [SUCCESS]'):].strip()
            self._emit_event('CONFIRMED', detail or 'Provider confirmed the operation.')
        elif text.startswith('[Pipeline] [SKIP]'):
            detail = text[len('[Pipeline] [SKIP]'):].strip()
            self._emit_event('INFO', detail or 'Skipped queued draft.')
        elif text.startswith(('[Pipeline] Needs review:', '[Pipeline] Paused:')):
            detail = text[len('[Pipeline] '):].strip()
            self._emit_event('REVIEW', detail or 'Provider outcome needs review.')
        elif text.startswith('[Pipeline] [FAIL]'):
            detail = text[len('[Pipeline] [FAIL]'):].strip()
            # Keep raw provider failure details off the UI log; report the job milestone only.
            role_part = detail.split('->', 1)[0].strip() if '->' in detail else ''
            self._emit_event('WARNING', f'{role_part} — provider operation failed.' if role_part else 'A provider operation failed.')
        elif text.startswith('[Pipeline] Halted ('):
            detail = text[len('[Pipeline] '):].strip()
            self._emit_event('WARNING', detail)
        elif text.startswith(('[Pipeline] Found ', '[Pipeline] No pending', '[Pipeline] Done.', '[Pipeline] Stop requested.', '[Pipeline] Skipping ', '[Pipeline] Export pending:')):
            detail = text[len('[Pipeline] '):].strip()
            lvl = 'WARNING' if 'Export pending:' in detail else 'INFO'
            self._emit_event(lvl, detail)
        elif text.startswith('[Template Engine]'):
            self._emit_event('INFO', text[len('[Template Engine] '):].strip())
        elif text.startswith('[EmailEngine] Checking '):
            self._emit_event('INFO', text[len('[EmailEngine] '):].strip())
        elif text.startswith('[EmailEngine] ⚠️ Please sign in'):
            self._emit_event('WARNING', text[len('[EmailEngine] '):].strip())

    def _collect(self, pipeline, settings, skip_email=True, telemetry_id=None):
        options = collection_settings(settings)
        if not options:
            raise ValueError('Invalid collection settings')
        options['skip_email'] = skip_email
        had_error = False
        completed = False
        counts = {'collected': 0, 'pipeline': 0}
        last_found = 0
        unit_t0 = self._telemetry.begin_unit(telemetry_id)

        def stats(found, queued, _remaining):
            nonlocal last_found, unit_t0
            counts.update(collected=found, pipeline=queued)
            for idx in range(last_found, max(last_found, int(found or 0))):
                self._telemetry.complete_unit(f'collect-{idx}', unit_t0, telemetry_id)
                unit_t0 = self._telemetry.begin_unit(telemetry_id)
            last_found = max(last_found, int(found or 0))
            tel = self._telemetry.payload(telemetry_id)
            self.bridge.snapshot.emit('nvoids', {
                'counters': dict(counts),
                **({'run_telemetry': tel} if tel else {}),
            })

        def log(line):
            nonlocal completed, had_error
            text = str(line or '').strip()
            if not text:
                return
            if text.startswith('[Nvoids] ✅ Run Complete'):
                completed = True
                self._emit_event('CONFIRMED', text[len('[Nvoids] '):].strip())
            elif text.startswith(('[Nvoids] CRITICAL ERROR', '[Nvoids] Error in query',
                    '[Nvoids] ❌ Cannot recover browser', '[Nvoids] Search box not found',
                    '[Nvoids] ⚠️ Could not flush', '[Nvoids] JS extraction failed', '[Nvoids] Error on ')):
                had_error = True
                self._emit_event('ERROR', text.splitlines()[0].replace('[Nvoids] ', '', 1))
            elif text.startswith('[Nvoids] Searching:'):
                query = text[len('[Nvoids] Searching:'):].strip()
                self._emit_event('INFO', f'Searching Nvoids for {query}…' if query else 'Searching Nvoids…')
            elif ' matching job(s) for ' in text or text.startswith('[Nvoids] No results found for '):
                self._emit_event('INFO', text[len('[Nvoids] '):].strip())
            elif text.startswith('[Nvoids] Opening:'):
                role = text[len('[Nvoids] Opening:'):].strip()
                self.bridge.snapshot.emit('nvoids', {'current_role': role or '—'})
                self._emit_event('INFO', f'Inspecting listing: {role}')
            elif text.startswith('[Nvoids] matched resume:'):
                detail = text[len('[Nvoids] '):].strip()
                match_name = re.search(r"matched resume:\s*'([^']+)'", detail)
                if match_name:
                    self.bridge.snapshot.emit('nvoids', {'resume': match_name.group(1)})
                self._emit_event('MATCH', f'Selected résumé: {detail[len("matched resume:"):].strip()}')
            elif text.startswith(('[Nvoids] 🎯 Skill Match:', '[Nvoids] ⭐ Always-Accept', '[Nvoids] ✅ Match Bypassed', '[Nvoids] ✅ Skill Match:')):
                self._emit_event('MATCH', text[len('[Nvoids] '):].strip())
            elif text.startswith(('[Nvoids] Skipped ', '[Nvoids] Dead listing', '[Nvoids] ⏭ ', '[Nvoids] Processing email for:', '[Nvoids] 🛑 Scraper stopped', '[Nvoids] Starting |')):
                self._emit_event('INFO', text[len('[Nvoids] '):].strip())
            elif text.startswith('[Pipeline] '):
                body = text[len('[Pipeline] '):].strip()
                if body.startswith(('Pending Sending:', 'Queued for Background Draft:')):
                    self._emit_event('CONFIRMED', f'Added to queue — {body}')
                elif body.startswith(('Needs Review', 'Unconfirmed')):
                    self._emit_event('REVIEW', body)
                else:
                    self._emit_event('INFO', body)

        scraper = self.scraper_factory(pipeline=pipeline, stats_callback=stats, log_callback=log, **options)
        with self.lock:
            if self.status == 'stopping':
                return 'stopped', 'Stopped before collection started.', counts
            self.scraper = scraper
            self._telemetry.set_total(None, telemetry_id)
            self._state('running', telemetry_id=telemetry_id, counters=dict(counts))
            unit_t0 = self._telemetry.begin_unit(telemetry_id)
        scraper.start()
        queue = getattr(pipeline, 'email_queue', None)
        if not skip_email and queue is not None:
            # A successful scrape may finish while most drafts are still queued.
            # shutdown() sets stop_flag and cancels every undispatched item.
            if queue.unfinished_tasks and not pipeline.stop_flag:
                self.bridge.event.emit('nvoids', dict(time=datetime.now().strftime('%H:%M:%S'),
                    level='INFO', message='Collection finished. Processing the remaining queued email operations.'))
            while queue.unfinished_tasks and not pipeline.stop_flag:
                if not pipeline.email_thread.is_alive():
                    raise RuntimeError('Email worker exited while drafts were queued.')
                time.sleep(.15)
        if getattr(pipeline, 'mail_review_pause', False):
            return 'needs_review', 'Mail processing paused to avoid duplicates. Check the mailbox Drafts before starting the remaining queue.', counts
        if had_error:
            return 'failed', 'Collection encountered a browser, query or storage error. Check the saved jobs before retrying.', counts
        if pipeline.stop_flag or getattr(scraper, 'stop_flag', False):
            return 'stopped', 'Stopped. Previously saved jobs were kept.', counts
        if not completed:
            return 'failed', 'Run ended without a confirmed completion.', counts
        if skip_email:
            return 'completed', f"Collection finished: {counts['collected']} listings found; {counts['pipeline']} processed. No email requested.", counts
        return 'completed', f"Auto-Pilot finished: {counts['collected']} listings found; {counts['pipeline']} processed.", counts

    def _work(self, action, payload, telemetry_id=None):
        status, message = 'failed', 'Batch did not finish. Inspect recorded outcomes before retrying.'
        counts = {}
        acquired = False
        try:
            root = self.path.parent.parent
            if Path.cwd().resolve() != root:
                raise ValueError('Open from the project folder')
            with instance_lock('nvoids', root / 'data'):
                acquired = True
                try:
                    logs_dir = root / 'logs'
                    logs_dir.mkdir(parents=True, exist_ok=True)
                    log_path = logs_dir / f'nvoids_{datetime.now().strftime("%Y%m%d_%H%M%S")}.log'
                    with self.lock:
                        self._run_log_handle = open(log_path, 'a', encoding='utf-8')
                except Exception:
                    with self.lock:
                        self._run_log_handle = None
                settings, profiles, signature = saved_batch(self.path)
                if self.signature != signature or (action in ('draft', 'autopilot') and (
                        payload.get('send_mode', settings['send_mode']) != settings['send_mode']
                        or (action == 'draft' and any(payload[k] != settings[k] for k in ('daily_cap', 'cycle_cap'))))):
                    message = 'Saved settings or profiles changed. Reopen or save the workspace before processing.'
                    raise ValueError('Stale batch configuration')
                if settings['send_mode'] == 'send' and action in ('draft', 'autopilot'):
                    if payload.get('confirmed_send') is not True:
                        raise ValueError('Explicit send confirmation required')
                    if settings.get('email_provider') in ('outlook_api', 'outlook_graph'):
                        settings['_outlook_send_approved'] = True
                with self.lock:
                    if self.status == 'stopping':
                        status, message = 'stopped', 'Stopped before the batch began.'
                        return
                pipeline = self.factory(settings, profiles)
                try:
                    pipeline.email_engine.log = self._progress
                    if action == 'autopilot':
                        problems = pipeline.preflight()
                        if problems:
                            status, message = 'failed', 'Preflight blocked Auto-Pilot: ' + '; '.join(problems)
                            return
                    with self.lock:
                        self.pipeline = pipeline
                        if self.status == 'stopping':
                            status, message = 'stopped', 'Stopped before provider processing.'
                            return
                        if action == 'draft':
                            self._state('running', telemetry_id=telemetry_id, counters={'collected': 0, 'pipeline': 0, 'drafted': 0, 'sent': 0, 'review': 0, 'failed': 0})
                    if action in ('collect', 'autopilot'):
                        status, message, counts = self._collect(pipeline, settings, skip_email=(action == 'collect'), telemetry_id=telemetry_id)
                        return

                    unit_t0 = self._telemetry.begin_unit(telemetry_id)

                    def on_item(kind, *, total=None, unit_key=None, role='', resume='', counters=None):
                        nonlocal unit_t0
                        if kind == 'started':
                            self._telemetry.set_total(total, telemetry_id)
                            unit_t0 = self._telemetry.begin_unit(telemetry_id)
                            tel = self._telemetry.payload(telemetry_id)
                            self.bridge.snapshot.emit('nvoids', {
                                'counters': dict(counters or {}),
                                **({'run_telemetry': tel} if tel else {}),
                            })
                        elif kind in ('item', 'item_start'):
                            self._telemetry.set_total(total, telemetry_id)
                            if kind == 'item':
                                self._telemetry.complete_unit(unit_key or f'item-{role}', unit_t0, telemetry_id)
                                unit_t0 = self._telemetry.begin_unit(telemetry_id)
                            tel = self._telemetry.payload(telemetry_id)
                            patch = {'counters': dict(counters or {})}
                            if role:
                                patch['current_role'] = role
                            if resume:
                                patch['resume'] = resume
                            if tel is not None:
                                patch['run_telemetry'] = tel
                            self.bridge.snapshot.emit('nvoids', patch)

                    sig = inspect.signature(pipeline.process_pending_emails)
                    if 'progress_callback' in sig.parameters or any(
                        p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
                    ):
                        result = pipeline.process_pending_emails(log_ui=self._progress, progress_callback=on_item)
                    else:
                        result = pipeline.process_pending_emails(self._progress)
                    counts = dict(drafted=result.drafted, sent=result.sent, review=result.unconfirmed, failed=result.failed)
                    status = ('stopped' if pipeline.stop_flag else 'needs_review' if result.unconfirmed
                              else 'completed' if not result.failed and result.stop_reason in
                              ('Complete', 'No eligible rows', 'Pending (Daily Cap)', 'Pending (Cycle Cap)') else 'failed')
                    message = f'{result.drafted} drafted; {result.unconfirmed} need review; {result.failed} failed; {result.deferred} deferred.'
                    if result.stop_reason == 'No eligible rows':
                        message = 'No eligible queued emails. No drafts created.'
                    elif result.stop_reason.startswith('Preflight'):
                        message = 'Preflight blocked the batch. Check the configured account and résumé files.'
                    elif result.stop_reason == 'Unconfirmed mail outcome; review before retrying':
                        message += ' Paused to avoid duplicates. Check the mailbox Drafts before starting the remaining queue.'
                    elif result.stop_reason != 'Complete' and result.stop_reason in (
                            'Account needs reconnection', 'An editor is still open; check Drafts and close it before continuing',
                            'Pending (Daily Cap)', 'Pending (Cycle Cap)'):
                        message += ' ' + result.stop_reason + '.'
                finally:
                    with self.lock:
                        self._state('stopping', telemetry_id=telemetry_id)
                    while True:
                        try:
                            pipeline.pause_flag = False
                            pipeline.shutdown()
                            break
                        except RuntimeError as exc:
                            if not str(exc).startswith('Shutdown pending:'):
                                raise
                            self.bridge.request_finished.emit('nvoids', {'message': 'Waiting for the provider worker to finish.'})
                            time.sleep(1)
                    pipeline.email_engine.close_web_drivers()
        except TimeoutError:
            status = 'failed'
            message = ('The operation timed out. Check recorded outcomes before retrying.' if acquired
                       else 'Nvoids is already in use by another instance.')
        except Exception:
            status = 'failed'
            if counts:
                message = 'Batch ended with a persistence or cleanup error. Check recorded outcomes; do not replay it.'
        finally:
            with self.lock:
                self.pipeline = self.thread = self.scraper = None
                self._state(status, telemetry_id=telemetry_id, counters=counts)
            self._emit_event('INFO' if status == 'completed' else 'WARNING', message)
            with self.lock:
                if self._run_log_handle is not None:
                    try:
                        self._run_log_handle.close()
                    except Exception:
                        pass
                    self._run_log_handle = None
            self.bridge.request_finished.emit('nvoids', {'action': action, 'ok': status == 'completed', 'message': message})
