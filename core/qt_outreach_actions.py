"""GUI-independent controller for Nvoids settings, contacts, templates, OAuth, dedup, and bookkeeping."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
from urllib.parse import urlsplit
import webbrowser
from utils.process_lock import instance_lock


_MAIL_SESSION_ACTIONS = {'test_email', 'gmail_authorize', 'outlook_authorize', 'outlook_check'}


_OUTREACH_CONFIG_FIELDS = (
    'email_provider', 'send_mode', 'daily_cap', 'cycle_cap', 'cc_email', 'bcc_email',
    'zoho_domain', 'gmail_client_secret_path', 'gmail_token_path',
    'outlook_api_client_path', 'outlook_graph_client_id', 'outlook_graph_tenant',
    'outlook_graph_token_cache_path', 'outlook_api_html_body',
    'target_resume', 'require_resume_attachment', 'use_ai_email', 'allow_ai_email_auto_send',
    'template_selection_mode', 'selected_template_id', 'subject_template', 'template',
    'nvoids_queries', 'nvoids_limit', 'nvoids_max_age_hours', 'always_accept_titles',
    'exclude_keywords', 'my_core_skills', 'min_match_score', 'headless',
    'continuous_mode', 'always_on_top', 'rest_time_mins',
    'resume_selection_mode', 'ats_bank_minimum', 'ats_bank_coverage',
    'ats_readability_minimum', 'ats_confidence_minimum', 'hybrid_legacy_weight',
    'ats_bank_margin', 'draft_best_available_resume', 'ats_draft_fallback_minimum',
    'fallback_to_legacy_keywords',
    'excluded_email_addresses', 'excluded_vendor_domains',
    'cooldown_hours', 'content_dup_days', 'reservation_timeout_minutes',
)

_DEFAULT_TEMPLATE = {
    'id': '1',
    'name': 'Template 1 - Professional Standard',
    'subject': 'Application for {job_title}',
    'body': 'Hi {recruiter_name},\n\nPlease find my resume attached.\n\nBest regards,\n[Your Name]',
}


def _protect_and_write_json(path: Path, data: dict) -> None:
    from core.credential_store import protect_secret, transform_config_secrets
    path.parent.mkdir(parents=True, exist_ok=True)
    protected = transform_config_secrets(data, protect_secret)
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode='w', encoding='utf-8', dir=path.parent,
            prefix=path.name + '.', suffix='.tmp', delete=False,
        ) as handle:
            temp_path = handle.name
            json.dump(protected, handle, indent=4)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
    finally:
        if temp_path and os.path.exists(temp_path):
            try:
                os.unlink(temp_path)
            except OSError:
                pass


class OutreachActionsController:
    """Thread-safe controller for all Nvoids workspace actions outside DraftBatch."""

    def __init__(self, settings_file: str | Path, batch_idle_fn=None, batch_refresh_fn=None, contacts_refresh_fn=None):
        self.dice_settings_file = Path(settings_file).resolve()
        self.config_dir = self.dice_settings_file.parent
        self.outreach_file = self.config_dir / 'outreach_settings.json'
        self.root = self.config_dir.parent
        self._batch_idle_fn = batch_idle_fn or (lambda: True)
        self._batch_refresh_fn = batch_refresh_fn or (lambda: None)
        self._contacts_refresh_fn = contacts_refresh_fn or (lambda: None)
        self.bridge = None
        self._lock = threading.RLock()
        self._initialized = False
        self._busy: set[str] = set()
        self._tls = threading.local()

    def idle(self) -> bool:
        with self._lock:
            return not self._busy

    def mail_session_idle(self) -> bool:
        with self._lock:
            return not self._busy.intersection(_MAIL_SESSION_ACTIONS)

    def _emit_event(self, level: str, message: str) -> None:
        if self.bridge is None:
            return
        self.bridge.event.emit('nvoids', {
            'time': datetime.now().strftime('%H:%M:%S'),
            'level': level.upper(),
            'message': str(message),
        })

    def _emit_snapshot(self, **patch) -> None:
        if self.bridge is None:
            return
        self.bridge.snapshot.emit('nvoids', patch)

    def _emit_finished(self, action: str, ok: bool, message: str) -> None:
        buf = getattr(self._tls, 'finished_buf', None)
        if buf is not None:
            buf.append((action, bool(ok), str(message)))
            return
        if self.bridge is None:
            return
        self.bridge.request_finished.emit('nvoids', {
            'action': action,
            'ok': bool(ok),
            'message': str(message),
        })

    def _read_settings(self) -> dict:
        if not self.outreach_file.is_file():
            return {}
        from core.credential_store import transform_config_secrets, unprotect_secret
        raw = json.loads(self.outreach_file.read_text(encoding='utf-8'))
        if not isinstance(raw, dict):
            raise ValueError('outreach_settings.json must be a JSON object')
        if raw.get('email_provider') == 'outlook_graph':
            raw['email_provider'] = 'outlook_api'
        from core.ats_resume_bank import apply_auto_mode_defaults
        return apply_auto_mode_defaults(transform_config_secrets(raw, unprotect_secret))

    def _read_profiles(self) -> list[dict]:
        if not self.dice_settings_file.is_file():
            return []
        raw = json.loads(self.dice_settings_file.read_text(encoding='utf-8'))
        profiles = raw.get('resume_profiles', [])
        return profiles if isinstance(profiles, list) else []

    def _save_settings_update(self, updater) -> dict:
        with self._lock:
            cfg = self._read_settings()
            updater(cfg)
            cfg.pop('_outlook_send_approved', None)
            cfg.pop('groq_api_key', None)
            _protect_and_write_json(self.outreach_file, cfg)
            return deepcopy(cfg)

    def _excel_path(self, cfg: dict | None = None) -> Path:
        cfg = cfg if cfg is not None else self._read_settings()
        rel = Path(cfg.get('outreach_excel_path', 'data/outreach_jobs.xlsx'))
        return rel if rel.is_absolute() else (self.root / rel)

    def _dedup_path(self, cfg: dict | None = None) -> Path:
        cfg = cfg if cfg is not None else self._read_settings()
        rel = Path(cfg.get('dedup_db_path', 'data/outreach_dedup.db'))
        return rel if rel.is_absolute() else (self.root / rel)

    @staticmethod
    def _template_rows(cfg: dict) -> list[dict]:
        items = cfg.get('templates_list')
        if not isinstance(items, list) or not items:
            items = [{
                'id': '1',
                'name': 'Template 1 - Professional Standard',
                'subject': cfg.get('subject_template', _DEFAULT_TEMPLATE['subject']),
                'body': cfg.get('template', _DEFAULT_TEMPLATE['body']),
            }]
        selected_id = str(cfg.get('selected_template_id', '1'))
        rows = []
        for idx, t in enumerate(items):
            if not isinstance(t, dict):
                continue
            tid = str(t.get('id', idx + 1))
            rows.append({
                'id': tid,
                'name': str(t.get('name', f'Template {idx + 1}')),
                'subject': str(t.get('subject', cfg.get('subject_template', 'Application for {job_title}'))),
                'body': str(t.get('body', '')),
                'status': 'Active' if tid == selected_id else 'Ready',
            })
        return rows

    def _cooldown_rows(self, cfg: dict) -> list[dict]:
        db_path = self._dedup_path(cfg)
        if not db_path.is_file():
            return []
        from core.outreach.dedup_engine import DedupEngine
        dedup = DedupEngine(str(db_path), cooldown_hours=int(cfg.get('cooldown_hours', 48) or 48))
        try:
            records = dedup.get_cooldown_status()
        finally:
            dedup.close()
        return [
            {
                'id': f"{r['recruiter_email']}::{r['norm_title']}",
                'email': r['recruiter_email'],
                'title': r['norm_title'],
                'until': f"{r['hours_remaining']}h remaining (sent {r['sent_at']})",
                'status': 'Cooldown',
            }
            for r in records
        ]

    @staticmethod
    def _visible_fields(cfg: dict) -> dict:
        fields = {k: cfg[k] for k in _OUTREACH_CONFIG_FIELDS if k in cfg}
        fields.setdefault('fallback_to_legacy_keywords', True)
        fields.setdefault('cooldown_hours', 48)
        fields.setdefault('content_dup_days', 7)
        fields.setdefault('reservation_timeout_minutes', 120)
        if 'nvoids_queries' in fields and isinstance(fields['nvoids_queries'], str):
            fields['nvoids_queries'] = [q.strip() for q in fields['nvoids_queries'].split(',') if q.strip()]
        selected_id = str(cfg.get('selected_template_id', '1'))
        for t in cfg.get('templates_list') or []:
            if isinstance(t, dict) and str(t.get('id')) == selected_id:
                fields['template_name'] = str(t.get('name', '') or '')
                fields['subject_template'] = str(t.get('subject', cfg.get('subject_template', '')) or '')
                fields['template'] = str(t.get('body', cfg.get('template', '')) or '')
                break
        return fields

    def _provider_status_summary(self, cfg: dict) -> dict:
        """Compute non-secret configuration/session status for Email Config indicators."""
        provider = 'outlook_api' if cfg.get('email_provider') == 'outlook_graph' else str(cfg.get('email_provider', 'outlook_web')).strip().lower()
        prov_state = 'Not configured'
        prov_detail = ''
        prov_kind = 'neutral'
        try:
            if provider == 'gmail_api':
                from core.outreach.email_engine import EmailEngine
                ok, msg = EmailEngine(dict(cfg)).gmail_api_configuration_status()
                prov_state = 'Configured' if ok else 'Needs setup'
                prov_kind = 'green' if ok else 'amber'
                prov_detail = msg
            elif provider == 'outlook_api':
                from core.outreach.email_engine import EmailEngine
                engine = EmailEngine(dict(cfg))
                ok, msg = engine.outlook_graph_configuration_status()
                cached = engine.outlook_graph_has_cached_account() if ok else False
                prov_state = 'Cached account · connection not checked' if (ok and cached) else ('Configured · sign-in needed' if ok else 'Needs setup')
                prov_kind = 'blue' if (ok and cached) else ('amber' if ok else 'red')
                prov_detail = msg
            elif provider == 'outlook':
                if sys.platform == 'win32':
                    prov_state, prov_kind = 'Windows supported · account not checked', 'blue'
                    prov_detail = 'Authentication: local Outlook profile. Account identity and mailbox access have not been verified.'
                else:
                    prov_state, prov_kind = 'Unavailable on this OS', 'red'
                    prov_detail = 'Outlook Desktop COM is Windows-only.'
            elif provider in {'outlook_web', 'gmail_web', 'zoho_web'}:
                profile_exists = (self.root / 'chrome_profile').is_dir()
                prov_state = 'Profile available · sign-in not checked' if profile_exists else 'No browser profile · sign-in needed'
                prov_kind = 'blue' if profile_exists else 'amber'
                prov_detail = 'Authentication: browser session. Profile availability does not establish sign-in or mailbox access. Account identity is unknown until verified.'
        except Exception as exc:
            prov_state, prov_kind, prov_detail = 'Error', 'red', str(exc)

        groq_configured = False
        groq_masked = ''
        try:
            from core.groq_config import get_groq_key
            raw = str(get_groq_key(str(self.config_dir)) or '').strip() if (
                self.root.resolve() == Path(__file__).resolve().parent.parent.parent
                or (self.config_dir / 'settings.json').is_file()
            ) else ''
            if raw and (self.root.resolve() == Path(__file__).resolve().parent.parent.parent or raw != os.getenv('GROQ_API_KEY', '').strip()):
                groq_configured = True
                groq_masked = f'{raw[:4]}…{raw[-4:]}' if len(raw) > 8 else '****'
        except Exception:
            pass
        return {
            'provider': provider,
            'config_fields': [str(cfg.get(key) or '').strip() for key in {
                'gmail_api': ('gmail_client_secret_path', 'gmail_token_path'),
                'outlook_api': ('outlook_api_client_path', 'outlook_graph_client_id', 'outlook_graph_tenant', 'outlook_graph_token_cache_path'),
                'zoho_web': ('zoho_domain',),
            }.get(provider, ())],
            'provider_state': prov_state,
            'provider_kind': prov_kind,
            'provider_detail': prov_detail,
            'groq_configured': groq_configured,
            'groq_masked': groq_masked,
            'groq_state': f'Configured ({groq_masked})' if groq_configured else 'Not configured',
            'groq_kind': 'green' if groq_configured else 'neutral',
        }

    def initialize(self, bridge) -> None:
        self.bridge = bridge
        with self._lock:
            self._initialized = True
        try:
            cfg = self._read_settings()
            self._emit_snapshot(
                fields=self._visible_fields(cfg),
                provider_status=self._provider_status_summary(cfg),
                tables={
                    'templates': self._template_rows(cfg),
                    'cooldowns': self._cooldown_rows(cfg),
                },
            )
        except Exception:
            pass

    def capabilities(self) -> set[str]:
        with self._lock:
            if not self._initialized:
                return set()
            actions = {
                'save_search', 'save_settings', 'scan_resume', 'load_profiles',
                'contact_open', 'contact_called', 'contact_skip', 'contacts_mark_all',
                'add_job', 'manual_new',
                'template_new', 'template_save', 'template_delete', 'test_email',
                'gmail_authorize', 'gmail_check', 'outlook_authorize', 'outlook_check',
                'groq_save', 'groq_check',
                'dedup_refresh', 'export_jobs',
                'logs_refresh', 'logs_folder', 'support_report',
                'bank_prefer', 'bank_reject',
                'review_refresh', 'review_verify',
            }
            if self._batch_idle_fn():
                actions.update({
                    'dedup_clear_selected', 'dedup_clear_email', 'dedup_clear_all',
                    'dedup_erase', 'mark_all_drafted', 'mark_all_sent', 'erase_jobs',
                    'review_resolve',
                })
            if not self._batch_idle_fn() or not self.mail_session_idle():
                actions.difference_update(_MAIL_SESSION_ACTIONS)
            if 'add_job' in self._busy:
                actions.discard('manual_new')
            return actions - self._busy

    def request(self, action: str, payload: dict) -> None:
        if action not in self.capabilities():
            raise ValueError(f'Nvoids action unavailable: {action}')
        if action == 'manual_new':
            self._emit_snapshot(tables={'dialog_add_job': []}, fields={'description': ''}, force_fields=['description'])
            self._emit_finished(action, True, 'Cleared manual job entry form.')
            return
        self._run_async(action, lambda: self._dispatch(action, payload))

    def _run_async(self, task_name: str, fn) -> None:
        with self._lock:
            if task_name in self._busy:
                raise ValueError(f'{task_name} is already running')
            if task_name in _MAIL_SESSION_ACTIONS and (not self.mail_session_idle() or not self._batch_idle_fn()):
                raise ValueError('A mailbox operation is already active.')
            self._busy.add(task_name)
        self._emit_snapshot()

        def runner():
            buffered = []
            self._tls.finished_buf = buffered
            try:
                if task_name in _MAIL_SESSION_ACTIONS:
                    with instance_lock('nvoids', self.root / 'data'):
                        fn()
                else:
                    fn()
            except TimeoutError:
                self._emit_finished(task_name, False, 'Nvoids is in use. Finish the active operation and try again.')
            except Exception:
                self._emit_finished(task_name, False, 'The Nvoids operation failed before it could finish.')
            finally:
                self._tls.finished_buf = None
                with self._lock:
                    self._busy.discard(task_name)
                self._emit_snapshot()
                for act, ok, msg in buffered:
                    self._emit_finished(act, ok, msg)

        try:
            threading.Thread(target=runner, name=f'Nvoids-{task_name}', daemon=True).start()
        except BaseException:
            with self._lock:
                self._busy.discard(task_name)
            raise

    def _dispatch(self, action: str, payload: dict) -> None:
        if action in ('save_search', 'save_settings'):
            self._save_fields(action, payload)
        elif action == 'scan_resume':
            self._scan_resume(payload)
        elif action == 'load_profiles':
            self._load_profiles(action)
        elif action == 'contact_open':
            self._contact_open(payload)
        elif action in ('contact_called', 'contact_skip', 'contacts_mark_all'):
            self._contact_phone_update(action, payload)
        elif action == 'add_job':
            self._add_job(payload)
        elif action in ('template_new', 'template_save', 'template_delete'):
            self._handle_template(action, payload)
        elif action == 'test_email':
            self._test_email(payload)
        elif action in ('gmail_authorize', 'gmail_check'):
            self._handle_gmail(action, payload)
        elif action in ('outlook_authorize', 'outlook_check'):
            self._handle_outlook(action, payload)
        elif action in ('groq_save', 'groq_check'):
            self._handle_groq(action, payload)
        elif action in ('dedup_refresh', 'dedup_clear_selected', 'dedup_clear_email', 'dedup_clear_all', 'dedup_erase'):
            self._handle_dedup(action, payload)
        elif action in ('export_jobs', 'mark_all_drafted', 'mark_all_sent', 'erase_jobs'):
            self._handle_bookkeeping(action)
        elif action in ('logs_refresh', 'logs_folder', 'support_report'):
            self._handle_logs(action, payload)
        elif action in ('bank_prefer', 'bank_reject'):
            self._handle_bank_feedback(action, payload)
        elif action in ('review_refresh', 'review_verify', 'review_resolve'):
            self._handle_review(action, payload)

    # ── Settings & helpers ───────────────────────────────────────────────────

    def _save_fields(self, action: str, payload: dict) -> None:
        try:
            updated = self._save_settings_update(lambda cfg: self._merge_settings(cfg, payload))
            if self._batch_idle_fn():
                self._batch_refresh_fn()
            self._emit_snapshot(
                fields=self._visible_fields(updated),
                provider_status=self._provider_status_summary(updated),
            )
            self._emit_event('INFO', 'Nvoids settings saved.')
            self._emit_finished(action, True, 'Nvoids settings saved.')
        except Exception as exc:
            self._emit_finished(action, False, f'Could not save Nvoids settings: {exc}')

    @staticmethod
    def _merge_settings(cfg: dict, payload: dict) -> None:
        int_keys = {
            'daily_cap', 'cycle_cap', 'nvoids_limit', 'nvoids_max_age_hours',
            'rest_time_mins', 'cooldown_hours', 'content_dup_days',
            'reservation_timeout_minutes',
        }
        float_keys = {
            'min_match_score', 'ats_bank_minimum', 'ats_bank_coverage',
            'ats_readability_minimum', 'ats_confidence_minimum',
            'hybrid_legacy_weight', 'ats_bank_margin', 'ats_draft_fallback_minimum',
        }
        bool_keys = {
            'require_resume_attachment', 'use_ai_email', 'allow_ai_email_auto_send',
            'outlook_api_html_body', 'headless', 'continuous_mode', 'always_on_top',
            'draft_best_available_resume', 'fallback_to_legacy_keywords',
        }
        for key in _OUTREACH_CONFIG_FIELDS:
            if key not in payload:
                continue
            val = payload[key]
            if key == 'nvoids_queries':
                if isinstance(val, list):
                    cfg[key] = ', '.join(str(x).strip() for x in val if str(x).strip())
                else:
                    cfg[key] = str(val or '').strip()
            elif key in int_keys:
                num = int(val)
                if key == 'nvoids_limit' and num < 1:
                    raise ValueError('Maximum jobs must be at least 1.')
                if key in ('daily_cap', 'cycle_cap') and num < 0:
                    raise ValueError('Daily and cycle caps must be >= 0.')
                cfg[key] = max(0, num)
            elif key in float_keys:
                fval = float(val)
                if not 0.0 <= fval <= 100.0:
                    raise ValueError(f'{key} must be between 0 and 100.')
                cfg[key] = fval
            elif key in bool_keys:
                cfg[key] = bool(val)
            elif key == 'send_mode':
                mode = str(val or 'draft').strip().lower()
                if mode not in ('draft', 'send'):
                    raise ValueError('Invalid delivery mode.')
                cfg[key] = mode
            elif key == 'email_provider':
                prov = 'outlook_api' if val == 'outlook_graph' else str(val or '').strip()
                if prov not in {'outlook', 'outlook_web', 'outlook_api', 'gmail_api', 'gmail_web', 'zoho_web'}:
                    raise ValueError('Unsupported email provider.')
                cfg[key] = prov
            elif key == 'resume_selection_mode':
                mode = str(val or 'combined').strip().lower()
                if mode not in ('combined', 'ats', 'existing'):
                    raise ValueError('Invalid résumé selection mode.')
                cfg[key] = mode
            elif key in ('excluded_vendor_domains', 'excluded_email_addresses'):
                items = [x.strip() for x in re.split(r'[\n,]+', str(val or '')) if x.strip()]
                for item in items:
                    pattern = (r'[^\s@,]+@[^\s@,]+\.[^\s@,]+' if key == 'excluded_email_addresses'
                               else r'(?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+[A-Za-z]{2,}')
                    if not re.fullmatch(pattern, item):
                        raise ValueError('Invalid filter rule. Use a bare domain or an exact email address, not a URL.')
                cfg[key] = ', '.join(items)
            else:
                cfg[key] = '' if val is None else str(val).strip()
        if 'hybrid_legacy_weight' in payload:
            cfg['ats_engine_version'] = 2

    def _scan_resume(self, payload: dict) -> None:
        file_path = str(payload.get('file_path', '')).strip()
        if not file_path or not os.path.exists(file_path):
            self._emit_finished('scan_resume', False, 'Select a valid résumé file to scan.')
            return
        try:
            from core.file_utils import extract_text_from_file
            text = extract_text_from_file(file_path)
            if not text or not text.strip():
                raise ValueError('Could not extract text from the selected file.')
            catalog = [
                'Python', 'AWS', 'SQL', 'Spark', 'PySpark', 'Databricks', 'Snowflake', 'ETL', 'ELT',
                'Data Engineering', 'Big Data', 'Hadoop', 'Hive', 'Redshift', 'Glue', 'Athena',
                'Azure', 'ADF', 'Synapse', 'GCP', 'BigQuery', 'PostgreSQL', 'MySQL', 'MongoDB',
                'Redis', 'Kafka', 'Airflow', 'dbt', 'Docker', 'Kubernetes', 'Terraform', 'Git',
                'CI/CD', 'Linux', 'Pandas', 'NumPy', 'Scikit-Learn', 'TensorFlow', 'PyTorch',
                'Machine Learning', 'Deep Learning', 'NLP', 'LLM', 'RAG', 'LangChain', 'LangGraph',
                'FastAPI', 'Django', 'Flask', 'React', 'TypeScript', 'Java', 'Scala',
            ]
            lower = text.lower()
            found = [skill for skill in catalog if re.search(rf'(?<![a-z0-9]){re.escape(skill.lower())}(?![a-z0-9])', lower)]
            skills_str = ', '.join(found)
            self._emit_snapshot(fields={'my_core_skills': skills_str}, force_fields=['my_core_skills'])
            self._emit_finished('scan_resume', True, f'Extracted {len(found)} core skill(s) from résumé.')
        except Exception as exc:
            self._emit_finished('scan_resume', False, f'Résumé scan failed: {exc}')

    def _load_profiles(self, action: str) -> None:
        try:
            profiles = self._read_profiles()
            names = [str(p.get('name', '')).strip() for p in profiles if p.get('name')]
            self._emit_snapshot(fields={'always_accept_titles': ', '.join(names)}, force_fields=['always_accept_titles'])
            self._emit_finished(action, True, f'Loaded {len(names)} profile title(s) from Dice résumé bank.')
        except Exception as exc:
            self._emit_finished(action, False, f'Could not load profiles: {exc}')

    # ── Contacts & Add Job ───────────────────────────────────────────────────

    def _contact_open(self, payload: dict) -> None:
        selected = payload.get('selected', [])
        if not selected:
            self._emit_finished('contact_open', False, 'Select a contact row first.')
            return
        url = str(selected[0].get('url') or selected[0].get('Job URL') or '').strip()
        if not url:
            row_id = selected[0].get('id')
            path = self._excel_path()
            if path.is_file() and row_id:
                from core.outreach.review import records_page
                rows, _ = records_page(path, size=None, hide_called=False)
                match = next((r for r in rows if str(r.get('Dedup Hash', '')) == str(row_id)), None)
                if match:
                    url = str(match.get('Job URL', '') or '').strip()
        parsed = urlsplit(url)
        if parsed.scheme not in {'http', 'https'} or not parsed.hostname:
            self._emit_finished('contact_open', False, 'Selected row has no valid http/https job URL.')
            return
        webbrowser.open(url)
        self._emit_finished('contact_open', True, 'Opened job link in browser.')

    def _contact_phone_update(self, action: str, payload: dict) -> None:
        try:
            cfg = self._read_settings()
            excel_path = self._excel_path(cfg)
            from core.outreach.excel_store import OutreachExcelStore
            from core.outreach.review import records_page, needs_calling

            if action == 'contacts_mark_all':
                fields = payload.get('fields') if isinstance(payload.get('fields'), dict) else payload
                search = str(fields.get('contacts_query', '')).strip()
                status_filter = str(fields.get('email_status_filter', 'All'))
                records, total = records_page(excel_path, size=None, search=search, status_filter=status_filter, calling_only=True)
                if not records:
                    self._emit_finished(action, False, 'No eligible contacts match the current filters.')
                    return
            else:
                if payload.get('fields',{}).get('phone_filter') != 'Needs Calling':
                    self._emit_finished(action, False, 'Select the Needs Calling view before updating individual contacts.')
                    return
                selected = payload.get('selected', [])
                if not selected:
                    self._emit_finished(action, False, 'Select contact row(s) first.')
                    return
                ids = {str(r.get('id', '')) for r in selected if r.get('id')}
                all_rows, _ = records_page(excel_path, size=None, hide_called=False)
                records = [r for r in all_rows if str(r.get('Dedup Hash', '')) in ids and needs_calling(r)]
                if not records:
                    self._emit_finished(action, False, 'Selected contact(s) are not eligible for phone update.')
                    return

            status = (
                f"Called ({datetime.now().strftime('%Y-%m-%d %H:%M')})"
                if action in ('contact_called', 'contacts_mark_all')
                else 'Skipped to Contact'
            )
            store = OutreachExcelStore(str(excel_path))
            updated = store.update_phone_records(records, status)
            self._contacts_refresh_fn()
            self._emit_finished(action, True, f'Updated Phone Status for {updated} contact(s).')
        except Exception as exc:
            self._emit_finished(action, False, f'Phone update failed: {exc}')

    def _add_job(self, payload: dict) -> None:
        fields = payload.get('fields', payload)
        raw_text = str(fields.get('description', '')).strip()
        if not raw_text:
            self._emit_finished('add_job', False, 'Paste a job description before adding.')
            return
        try:
            cfg = self._read_settings()
            profiles = self._read_profiles()
            emails = [
                e for e in re.findall(r'[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}', raw_text)
                if not any(e.lower().endswith(ext) for ext in ('.png', '.jpg', '.jpeg', '.gif', '.svg'))
            ]
            recruiter_email = emails[0] if emails else ''
            phones = list(dict.fromkeys(re.findall(r'\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}', raw_text)))
            phone = phones[0] if phones else ''
            name_m = re.findall(r'(?:Recruiter|Contact|Hiring Manager|Name)\s*[:\-]\s*([^\n\r]+)', raw_text, re.IGNORECASE)
            recruiter_name = name_m[0].strip() if name_m else 'Recruiter'

            role_m = re.findall(r'(?:Role|Position|Job Title|Title)\s*[:\-]\s*([^\n\r]+)', raw_text, re.IGNORECASE)
            job_title = role_m[0].strip() if role_m else ''
            if not job_title:
                for line in raw_text.splitlines():
                    line = line.strip()
                    if line and '@' not in line and 'http' not in line.lower():
                        job_title = line[:80]
                        break
            job_title = job_title or 'AI / Data Engineer'

            comp_m = re.findall(r'(?:Company|Client|Vendor)\s*[:\-]\s*([^\n\r]+)', raw_text, re.IGNORECASE)
            if comp_m:
                company = comp_m[0].strip()
            elif recruiter_email and '@' in recruiter_email:
                dom = recruiter_email.split('@')[-1].split('.')[0].capitalize()
                company = dom if dom.lower() not in ('gmail', 'outlook', 'yahoo', 'hotmail', 'icloud') else 'Direct Reach out'
            else:
                company = 'Direct Reach out'

            loc_m = re.findall(r'(?:Location|Loc)\s*[:\-]\s*([^\n\r]+)', raw_text, re.IGNORECASE)
            location = loc_m[0].strip() if loc_m else 'Remote / Direct'

            from core.outreach.outreach_pipeline import OutreachPipeline
            from core.outreach.nvoids_scraper import is_email_blocked
            from core.groq_config import get_groq_key

            effective = dict(cfg)
            effective['groq_api_key'] = get_groq_key(str(self.config_dir))
            pipeline = OutreachPipeline(effective, profiles)
            try:
                raw_job = {
                    'Job Title': job_title, 'Company': company, 'Description': raw_text,
                    'Recruiter Email': recruiter_email, 'Phone': phone,
                }
                best = pipeline._pick_profile(job_title, raw_text, raw_job=raw_job)
                resume_name = best.get('name', 'None') if best else 'None'

                if recruiter_email and is_email_blocked(
                    recruiter_email, cfg.get('excluded_vendor_domains', ''), cfg.get('excluded_email_addresses', '')
                ):
                    recruiter_email = ''

                dedup_hash = pipeline.dedup._generate_hash(recruiter_email, company, job_title, location, '')
                if (pipeline.state.is_duplicate('outreach', dedup_hash)
                        or pipeline.dedup.is_duplicate(recruiter_email, company, job_title, location, '')
                        or pipeline.excel.is_in_excel(dedup_hash)):
                    self._emit_finished('add_job', False, f'Skipped as duplicate: {job_title} ({company}).')
                    return

                draft_status = 'Pending Sending' if recruiter_email else ('Call Pending' if phone else 'No Email Found')
                if not best and cfg.get('resume_selection_mode', 'combined') != 'existing':
                    draft_status = 'Needs Review: No eligible ATS resume'

                record = {
                    'Posted Date': datetime.now().strftime('%Y-%m-%d %H:%M'),
                    'Job Title': job_title, 'Company': company, 'Location': location,
                    'Keywords': cfg.get('my_core_skills', ''),
                    'Recruiter Name': recruiter_name, 'Recruiter Email': recruiter_email,
                    'Phone': phone, 'Status': draft_status, 'Resume Used': resume_name,
                    'Email Sent?': 'Review' if draft_status.startswith('Needs Review:') else 'No',
                    'Draft/Sent': cfg.get('send_mode', 'draft'),
                    'CC': cfg.get('cc_email', ''), 'BCC': cfg.get('bcc_email', ''),
                    'Source': 'Manual Paste', 'Dedup Hash': dedup_hash,
                    'Job URL': '', 'Description': raw_text[:30000],
                }
                if 'Resume Assessment' in raw_job:
                    record['Resume Assessment'] = raw_job['Resume Assessment']
                if raw_job.get('ATS Resume Hash'):
                    record['ATS Resume Hash'] = raw_job['ATS Resume Hash']
                pipeline.state.upsert_job(dedup_hash, 'nvoids', dict(record, Description=raw_text))
                pipeline.excel.append_record(record, auto_flush=True)
                pipeline.excel.flush()
            finally:
                pipeline.shutdown()

            self._contacts_refresh_fn()
            row = {
                'id': dedup_hash, 'title': job_title, 'company': company,
                'recruiter': recruiter_name, 'email': recruiter_email, 'phone': phone,
                'resume': resume_name, 'email_status': draft_status,
            }
            self._emit_snapshot(tables={'dialog_add_job': [row]})
            self._emit_event('INFO', f"Added manual job '{job_title}' ({company}).")
            self._emit_finished('add_job', True, f"Saved '{job_title}' to outreach database.")
        except Exception as exc:
            self._emit_finished('add_job', False, f'Could not add job: {exc}')

    # ── Templates & Test Email ───────────────────────────────────────────────

    def _handle_template(self, action: str, payload: dict) -> None:
        try:
            if action == 'template_new':
                def updater(cfg):
                    items = list(cfg.get('templates_list') or [_DEFAULT_TEMPLATE])
                    new_id = str(max([int(x.get('id', 0)) for x in items if str(x.get('id', '')).isdigit()] or [len(items)]) + 1)
                    items.append({
                        'id': new_id,
                        'name': f'Template {new_id} - Custom',
                        'subject': 'Application for {job_title}',
                        'body': 'Hi {recruiter_name},\n\nI am writing regarding the {job_title} position at {company}.\n\nBest regards,\n[Your Name]',
                    })
                    cfg['templates_list'] = items
                    cfg['selected_template_id'] = new_id

                updated = self._save_settings_update(updater)
                new_t = next((t for t in updated.get('templates_list', []) if str(t.get('id')) == str(updated['selected_template_id'])), {})
                t_fields = {
                    'selected_template_id': updated['selected_template_id'],
                    'template_name': str(new_t.get('name', '')),
                    'subject_template': str(new_t.get('subject', '')),
                    'template': str(new_t.get('body', '')),
                }
                self._emit_snapshot(
                    tables={'templates': self._template_rows(updated)},
                    fields=t_fields,
                    force_fields=list(t_fields.keys()),
                )
                self._emit_finished(action, True, 'Added new email template.')
                return

            if action == 'template_save':
                tid = str(payload.get('selected_template_id', '')).strip() or '1'
                tname = str(payload.get('template_name', '')).strip() or f'Template {tid}'
                subj = str(payload.get('subject_template', '')).strip() or 'Application for {job_title}'
                body = str(payload.get('template', '')).strip()
                if not body:
                    self._emit_finished(action, False, 'Template body cannot be empty.')
                    return
                unknown = set(re.findall(r'\{([A-Za-z0-9_]+)\}', subj + body)) - {
                    'job_title','company','company_name','recruiter_name','location','keywords','your_name'}
                if unknown or '\n' in subj or '\r' in subj:
                    self._emit_finished(action, False, 'Use a single-line subject and supported template variables only.')
                    return

                def updater(cfg):
                    items = list(cfg.get('templates_list') or [dict(_DEFAULT_TEMPLATE)])
                    matched = False
                    for t in items:
                        if str(t.get('id')) == tid:
                            t.update({'name': tname, 'subject': subj, 'body': body})
                            matched = True
                            break
                    if not matched:
                        items.append({'id': tid, 'name': tname, 'subject': subj, 'body': body})
                    cfg['templates_list'] = items
                    cfg['selected_template_id'] = tid
                    cfg['subject_template'] = subj
                    cfg['template'] = body
                    if 'template_selection_mode' in payload:
                        cfg['template_selection_mode'] = str(payload['template_selection_mode'])

                updated = self._save_settings_update(updater)
                self._emit_snapshot(tables={'templates': self._template_rows(updated)})
                self._emit_finished(action, True, f"Saved template '{tname}'.")
                return

            if action == 'template_delete':
                selected = payload.get('selected', [])
                if not selected:
                    self._emit_finished(action, False, 'Select a template row to delete.')
                    return
                del_id = str(selected[0].get('id', ''))

                def updater(cfg):
                    items = list(cfg.get('templates_list') or [dict(_DEFAULT_TEMPLATE)])
                    if len(items) <= 1:
                        raise ValueError('You must keep at least one template.')
                    remaining = [t for t in items if str(t.get('id')) != del_id]
                    if len(remaining) == len(items):
                        raise ValueError('Selected template not found.')
                    cfg['templates_list'] = remaining
                    cfg['selected_template_id'] = str(remaining[0].get('id', '1'))

                updated = self._save_settings_update(updater)
                self._emit_snapshot(tables={'templates': self._template_rows(updated)})
                self._emit_finished(action, True, 'Deleted selected template.')
        except Exception as exc:
            self._emit_finished(action, False, str(exc))

    def _test_email(self, payload: dict) -> None:
        recipient = str(payload.get('recipient', '')).strip()
        if not recipient or '@' not in recipient:
            self._emit_finished('test_email', False, 'Enter a valid recipient email address.')
            return
        try:
            cfg = self._read_settings()
            # A provider test targets only the address typed into its dialog.
            cfg['cc_email'] = cfg['bcc_email'] = ''
            profiles = self._read_profiles()
            mode = str(cfg.get('send_mode', 'draft')).strip().lower()
            if mode == 'send':
                if payload.get('confirmed_send') is not True:
                    self._emit_finished('test_email', False, 'Explicit send confirmation required.')
                    return
                if cfg.get('email_provider') in ('outlook_api', 'outlook_graph'):
                    cfg['_outlook_send_approved'] = True
            from core.outreach.outreach_pipeline import OutreachPipeline
            from core.groq_config import get_groq_key
            cfg['groq_api_key'] = get_groq_key(str(self.config_dir))
            pipeline = OutreachPipeline(cfg, profiles)
            try:
                mock_job = {
                    'Job Title': 'Test Software Engineer',
                    'Company': 'TestCorp Inc.',
                    'Recruiter Name': 'Alex Testing',
                    'Recruiter Email': recipient,
                    'Keywords': 'Python, React, SQL',
                    'Location': 'Remote',
                }
                resume_path = pipeline._resolve_resume_path(cfg.get('target_resume', ''))
                body, subject = pipeline._build_email(mock_job, mock_job['Job Title'], mock_job['Company'])
                status = pipeline.email_engine.send_email(mock_job, resume_path, body, subject)
                ok = status in {'Draft', 'Sent'}
                self._emit_event('CONFIRMED' if ok else 'WARNING', f'Test email result: {status}')
                self._emit_finished('test_email', ok, f'Test email result: {status}')
            finally:
                pipeline.shutdown()
        except Exception as exc:
            self._emit_finished('test_email', False, f'Test email failed: {exc}')

    # ── OAuth & Shared Groq ──────────────────────────────────────────────────

    def _handle_gmail(self, action: str, payload: dict) -> None:
        try:
            cfg = self._read_settings()
            cfg['email_provider'] = 'gmail_api'
            for key in ('gmail_client_secret_path', 'gmail_token_path'):
                if key in payload and payload[key] is not None:
                    cfg[key] = str(payload[key]).strip()
            from core.outreach.email_engine import EmailEngine
            engine = EmailEngine(cfg)
            if action == 'gmail_check':
                valid, msg = engine.gmail_api_configuration_status()
                st = self._provider_status_summary(cfg)
                st['provider_state'] = 'Configured (valid JSON/token)' if valid else 'Needs setup'
                st['provider_kind'] = 'green' if valid else 'amber'
                st['provider_detail'] = msg
                self._emit_snapshot(provider_status=st)
                self._emit_finished(action, valid, msg)
            else:
                valid, msg = engine.gmail_api_configuration_status()
                if not valid:
                    self._emit_finished(action, False, msg)
                    return
                engine.authorize_gmail_api()
                st = self._provider_status_summary(cfg)
                st.update({'provider_state': 'Connected', 'provider_kind': 'green', 'provider_detail': 'Gmail API authorized.'})
                self._emit_snapshot(provider_status=st)
                self._emit_finished(action, True, 'Gmail API authorization completed.')
        except Exception as exc:
            self._emit_finished(action, False, f'Gmail API check failed: {exc}')

    def _handle_outlook(self, action: str, payload: dict) -> None:
        try:
            cfg = self._read_settings()
            for key in (
                'outlook_api_client_path', 'outlook_graph_client_id',
                'outlook_graph_tenant', 'outlook_graph_token_cache_path',
            ):
                if key in payload and payload[key] is not None:
                    cfg[key] = str(payload[key]).strip()
            cfg['email_provider'] = 'outlook_api'
            from core.outreach.email_engine import EmailEngine
            engine = EmailEngine(cfg)
            if action == 'outlook_check':
                valid, msg = engine.outlook_graph_configuration_status()
                if not valid:
                    st = self._provider_status_summary(cfg)
                    st.update({'provider_state': 'Needs setup', 'provider_kind': 'amber', 'provider_detail': msg})
                    self._emit_snapshot(provider_status=st)
                    self._emit_finished(action, False, msg)
                    return
                ident = engine.check_outlook_graph_connection()
                st = self._provider_status_summary(cfg)
                st.update({'provider_state': f'Connected ({ident})', 'provider_kind': 'green', 'provider_detail': msg,
                           'account_identity': str(ident), 'connection_checked_at': datetime.now().astimezone().isoformat(timespec='seconds')})
                self._emit_snapshot(provider_status=st)
                self._emit_finished(action, True, f'Connected as {ident}')
            else:
                ident = engine.authorize_outlook_graph()
                st = self._provider_status_summary(cfg)
                st.update({'provider_state': f'Connected ({ident})', 'provider_kind': 'green', 'account_identity': str(ident)})
                self._emit_snapshot(provider_status=st)
                self._emit_finished(action, True, f'Outlook API connected as {ident}')
        except Exception as exc:
            self._emit_finished(action, False, f'Outlook API failed: {exc}')

    def _handle_groq(self, action: str, payload: dict) -> None:
        from core.groq_config import get_groq_key, save_groq_key
        key = str(payload.get('groq_api_key', '')).strip()
        if action == 'groq_save':
            if not key:
                self._emit_finished(action, False, 'Enter a Groq API key before saving.')
                return
            try:
                save_groq_key(key, str(self.config_dir))
                st = self._provider_status_summary(self._read_settings())
                self._emit_snapshot(provider_status=st)
                self._emit_finished(action, True, 'Saved shared Groq key securely.')
            except Exception as exc:
                self._emit_finished(action, False, f'Could not save Groq key: {exc}')
        else:
            check_key = key or get_groq_key(str(self.config_dir))
            if not check_key:
                self._emit_finished(action, False, 'No Groq API key configured.')
                return
            try:
                from groq import Groq
                from core.outreach.ai_extractor import AIExtractor
                models = {m.id for m in Groq(api_key=check_key, timeout=8, max_retries=0).models.list().data}
                st = self._provider_status_summary(self._read_settings())
                if AIExtractor.MODEL in models:
                    st.update({'groq_state': f"Connected ({st.get('groq_masked') or 'verified'})", 'groq_kind': 'green'})
                    self._emit_snapshot(provider_status=st)
                    self._emit_finished(action, True, 'Connected; Nvoids model available.')
                else:
                    st.update({'groq_state': 'Connected (model unlisted)', 'groq_kind': 'amber'})
                    self._emit_snapshot(provider_status=st)
                    self._emit_finished(action, True, 'Connected, but configured Nvoids model was not listed.')
            except Exception as exc:
                self._emit_finished(action, False, f'Groq check failed: {type(exc).__name__}')

    # ── Dedup & Bookkeeping ──────────────────────────────────────────────────

    def _handle_dedup(self, action: str, payload: dict) -> None:
        if action != 'dedup_refresh' and not self._batch_idle_fn():
            self._emit_finished(action, False, 'Stop active Nvoids workers before modifying dedup history.')
            return
        try:
            cfg = self._read_settings()
            db_path = self._dedup_path(cfg)
            cooldown_hours = int(cfg.get('cooldown_hours', 48) or 48)
            if action == 'dedup_refresh':
                rows = self._cooldown_rows(cfg)
                from core.nvoids_ui_records import delivery_reservations
                self._emit_snapshot(tables={'cooldowns': rows, 'reservations': delivery_reservations(self.root)})
                self._emit_finished(action, True, f'{len(rows)} active cooldown(s).')
                return
            if action == 'dedup_erase':
                if db_path.exists():
                    for p in (db_path, Path(str(db_path) + '-wal'), Path(str(db_path) + '-shm')):
                        if p.exists():
                            try:
                                p.unlink()
                            except OSError:
                                from core.outreach.dedup_engine import DedupEngine
                                d = DedupEngine(str(db_path))
                                try:
                                    d.wipe_database()
                                finally:
                                    d.close()
                                break
                self._emit_snapshot(tables={'cooldowns': []})
                self._emit_finished(action, True, 'Erased dedup tracking database.')
                return

            from core.outreach.dedup_engine import DedupEngine
            dedup = DedupEngine(str(db_path), cooldown_hours=cooldown_hours)
            try:
                if action == 'dedup_clear_selected':
                    selected = payload.get('selected', [])
                    if not selected:
                        self._emit_finished(action, False, 'Select a cooldown row first.')
                        return
                    for r in selected:
                        dedup.clear_cooldown(str(r.get('email', '')), norm_title=str(r.get('title', '') or None))
                    msg = f'Cleared {len(selected)} selected cooldown(s).'
                elif action == 'dedup_clear_email':
                    email = str(payload.get('cooldown_email', '')).strip()
                    if not email:
                        self._emit_finished(action, False, 'Enter a recruiter email address.')
                        return
                    dedup.clear_cooldown(email, norm_title=None)
                    msg = f'Cleared cooldowns for {email}.'
                else:
                    count = dedup.clear_all_cooldowns()
                    msg = f'Cleared {count} cooldown record(s).'
            finally:
                dedup.close()
            self._emit_snapshot(tables={'cooldowns': self._cooldown_rows(cfg)})
            self._emit_finished(action, True, msg)
        except Exception as exc:
            self._emit_finished(action, False, f'Dedup operation failed: {exc}')

    def _handle_bookkeeping(self, action: str) -> None:
        if action != 'export_jobs' and not self._batch_idle_fn():
            self._emit_finished(action, False, 'Stop active Nvoids workers before modifying job records.')
            return
        try:
            cfg = self._read_settings()
            excel_path = self._excel_path(cfg)
            if action == 'export_jobs':
                if not excel_path.is_file():
                    self._emit_finished(action, False, 'outreach_jobs.xlsx does not exist yet.')
                    return
                if sys.platform == 'win32':
                    os.startfile(str(excel_path))
                elif sys.platform == 'darwin':
                    subprocess.Popen(['open', str(excel_path)])
                else:
                    subprocess.Popen(['xdg-open', str(excel_path)])
                self._emit_finished(action, True, f'Opened {excel_path.name}.')
                return
            if action in ('mark_all_drafted', 'mark_all_sent'):
                target = 'draft' if action == 'mark_all_drafted' else 'sent'
                from core.outreach.outreach_pipeline import OutreachPipeline
                from core.groq_config import get_groq_key
                cfg['groq_api_key'] = get_groq_key(str(self.config_dir))
                pipeline = OutreachPipeline(cfg, self._read_profiles())
                try:
                    changed, failures = pipeline.mark_all_email_status(target)
                finally:
                    pipeline.shutdown()
                self._contacts_refresh_fn()
                self._emit_finished(action, failures == 0, f'Marked {changed} row(s) as {target}; sync failures: {failures}.')
                return
            if action == 'erase_jobs':
                dedup_path = self._dedup_path(cfg)
                if excel_path.exists():
                    excel_path.unlink()
                for p in (dedup_path, Path(str(dedup_path) + '-wal'), Path(str(dedup_path) + '-shm')):
                    if p.exists():
                        try:
                            p.unlink()
                        except OSError:
                            pass
                self._emit_snapshot(tables={'contacts': [], 'cooldowns': []})
                self._emit_finished(action, True, 'Erased outreach Excel and dedup database.')
        except Exception as exc:
            self._emit_finished(action, False, f'Operation failed: {exc}')

    # ── Logs, Support & ATS Bank Feedback ────────────────────────────────────

    def _handle_logs(self, action: str, payload: dict) -> None:
        logs_dir = self.root / 'logs'
        if action == 'logs_folder':
            logs_dir.mkdir(parents=True, exist_ok=True)
            if sys.platform == 'win32':
                os.startfile(str(logs_dir))
            elif sys.platform == 'darwin':
                subprocess.Popen(['open', str(logs_dir)])
            else:
                subprocess.Popen(['xdg-open', str(logs_dir)])
            self._emit_finished(action, True, 'Opened log folder.')
            return
        if action == 'logs_refresh':
            self._contacts_refresh_fn()
            if not logs_dir.is_dir():
                self._emit_finished(action, True, 'Refreshed outreach workspace state.')
                return
            files = [p for p in logs_dir.iterdir() if p.is_file() and p.name.startswith('nvoids_')]
            if not files:
                self._emit_finished(action, True, 'Refreshed outreach workspace state (no Nvoids log files recorded yet).')
                return
            latest = max(files, key=lambda p: p.stat().st_mtime)
            from utils.log_view import read_log_tail
            from core.qt_outreach_batch import _redact_log_text
            content = read_log_tail(str(latest))
            for line in content.splitlines()[-100:]:
                if line.strip():
                    self._emit_event('INFO', _redact_log_text(line))
            self._emit_finished(action, True, f'Loaded tail of {latest.name}.')
            return
        if action == 'support_report':
            from core.support_report import write_support_report
            dest = Path(payload.get('destination') or (self.root / 'data' / 'career_ops_support_report.json'))
            dest.parent.mkdir(parents=True, exist_ok=True)
            write_support_report(dest, root=self.root)
            self._emit_finished(action, True, f'Saved redacted support report to {dest.name}.')

    def _handle_bank_feedback(self, action: str, payload: dict) -> None:
        selected = payload.get('selected', [])
        if not selected:
            self._emit_finished(action, False, 'Select a profile row from the bank comparison first.')
            return
        row = selected[0]
        file_path = row.get('file_path')
        if not file_path or not Path(file_path).is_file():
            self._emit_finished(action, False, 'Selected row has no verified local résumé file.')
            return
        try:
            from core.ats_resume_bank import BANK
            from core.resume_selection_feedback import FEEDBACK
            doc = BANK.read(file_path)
            FEEDBACK.record(row.get('role_family') or 'general', doc['file_hash'], accepted=(action == 'bank_prefer'))
            self._emit_finished(action, True, f"Recorded explicit feedback for '{row.get('name', '')}'.")
        except Exception as exc:
            self._emit_finished(action, False, f'Could not record feedback: {exc}')

    def _handle_review(self, action: str, payload: dict) -> None:
        if action == 'review_refresh':
            try:
                from core.qt_records import nvoids_review_items
                rows = nvoids_review_items(self.root)
                self._emit_snapshot(tables={'dialog_review': rows})
                self._emit_finished(action, True, f'{len(rows)} outreach item(s) need review.')
            except Exception as exc:
                self._emit_finished(action, False, f'Could not load review items: {exc}')
            return

        selected = payload.get('selected', [])
        fields = payload.get('fields') if isinstance(payload.get('fields'), dict) else {}
        resume_override = str(fields.get('review_resume_override') or '').strip()
        if resume_override in {'', 'Keep existing / Auto-Match'}:
            resume_override = ''
        verified_mailbox = bool(fields.get('review_verified'))

        if action == 'review_verify':
            if not selected:
                self._emit_finished(action, False, 'Select a held row first to verify.')
                return
            try:
                from core.qt_records import verify_review_fix
                res = verify_review_fix(
                    self.root, 'nvoids', selected[0],
                    resume_override=resume_override,
                    verified_site=verified_mailbox,
                )
                self._emit_snapshot(review_verify_result=res)
                self._emit_finished(action, bool(res.get('ok')), f"Verify: {res.get('pill')}")
            except Exception as exc:
                self._emit_finished(action, False, f'Verification failed: {exc}')
            return

        if not self._batch_idle_fn():
            self._emit_finished(action, False, 'Stop active Nvoids workers before resolving held items.')
            return

        if not selected:
            self._emit_finished(action, False, 'Select held row(s) to resolve first.')
            return
        resolution = str(payload.get('resolution') or fields.get('review_resolution') or '').strip().lower()
        if resolution not in {'requeue', 'mark_drafted', 'mark_sent', 'skip'}:
            self._emit_finished(action, False, 'Choose a valid resolution action.')
            return
        review_note = str(fields.get('review_note') or '').strip()
        learn_review = bool(fields.get('review_learn', True))

        keys = [str(r.get('id') or '').strip() for r in selected if r.get('id')]
        if not keys:
            self._emit_finished(action, False, 'Selected item has no unique Dedup Hash.')
            return

        if resolution == 'requeue':
            has_unconfirmed = any(
                str(r.get('recorded_status') or '').strip().lower().startswith('unconfirmed:')
                or str(r.get('outcome') or '').strip() == 'Outcome unclear'
                for r in selected
            )
            if has_unconfirmed and not verified_mailbox:
                self._emit_finished(
                    action, False,
                    'Check your mailbox Drafts/Sent first and tick "I verified mailbox/site" before re-queuing Unconfirmed items.',
                )
                return
            if resume_override:
                valid_names = {str(p.get('name') or '').strip() for p in self._read_profiles()}
                if resume_override not in valid_names:
                    self._emit_finished(action, False, f"Résumé profile '{resume_override}' was not found.")
                    return

        try:
            cfg = self._read_settings()
            excel_path = self._excel_path(cfg)
            from core.outreach.excel_store import OutreachExcelStore
            from core.state_store import StateStore
            from core.qt_records import nvoids_review_items, outreach_summary_counts

            store = OutreachExcelStore(str(excel_path))
            state = StateStore(str(self.root / Path(cfg.get('state_db_path', 'data/bot_state.db'))))
            try:
                run_id = state.start_run('outreach_review', {'resolution': resolution})
                if resolution in {'mark_drafted', 'mark_sent'}:
                    if not verified_mailbox:
                        self._emit_finished(action, False, 'Confirm in your mailbox first and tick the verification checkbox.')
                        return
                    target = 'draft' if resolution == 'mark_drafted' else 'sent'
                    st_text = 'Draft' if target == 'draft' else 'Sent'
                    es_text = 'Drafted' if target == 'draft' else 'Yes'
                    updated_rows = store.resolve_email_records(keys, status=st_text, email_sent=es_text, draft_sent=target)
                    from core.outreach.dedup_engine import DedupEngine
                    dedup = DedupEngine(str(self._dedup_path(cfg)), cooldown_hours=int(cfg.get('cooldown_hours', 48) or 48))
                    try:
                        for rec in updated_rows:
                            key = str(rec.get('Dedup Hash') or '')
                            state.put_outreach(key, key, run_id, target, rec, str(rec.get('Subject', '')), '')
                            state.finalize_outreach(key, target)
                            state.audit('manual_review_resolution', run_id, key, {'resolution': target, 'note': review_note})
                            dedup.log_sent_job(
                                str(rec.get('Recruiter Email', '')), str(rec.get('Company', '')),
                                str(rec.get('Job Title', '')), str(rec.get('Location', '')),
                                str(rec.get('URL', rec.get('Job URL', ''))),
                            )
                            dedup.log_content_sent(str(rec.get('Recruiter Email', '')), str(rec.get('Job Title', '')), str(rec.get('Description', '')))
                    finally:
                        dedup.close()
                    msg = f'Marked {len(updated_rows)} item(s) as {st_text}.'
                elif resolution == 'requeue':
                    updated_rows = store.resolve_email_records(
                        keys,
                        status='Pending Sending',
                        email_sent='No',
                        resume_used=resume_override or None,
                        resume_selection='User reviewed' if resume_override else None,
                    )
                    with state.transaction() as conn:
                        for key in keys:
                            conn.execute(
                                "UPDATE outreach_messages SET status='pending_retry', error='', updated_at=datetime('now') WHERE message_key=?",
                                (key,),
                            )
                            conn.execute(
                                "UPDATE outbox_reservations SET status='released', updated_at=datetime('now') WHERE message_key=? AND status IN ('reserved','unconfirmed','needs_review')",
                                (key,),
                            )
                            conn.execute(
                                "UPDATE work_items SET phase='pending', updated=CURRENT_TIMESTAMP WHERE bot='nvoids' AND item_key=?",
                                (key,),
                            )
                    for key in keys:
                        state.audit('manual_review_requeue', run_id, key, {'resume_override': resume_override, 'note': review_note})
                    msg = f'Re-queued {len(updated_rows)} item(s) to Pending Sending.' + (f' (Résumé: {resume_override})' if resume_override else '')
                else:
                    updated_rows = store.resolve_email_records(keys, status='Skipped (Reviewed)', email_sent='No')
                    with state.transaction() as conn:
                        for key in keys:
                            conn.execute(
                                "UPDATE outreach_messages SET status='skipped', error=?, updated_at=datetime('now') WHERE message_key=?",
                                (review_note or 'Skipped after user review', key),
                            )
                            conn.execute(
                                "UPDATE outbox_reservations SET status='skipped', updated_at=datetime('now') WHERE message_key=?",
                                (key,),
                            )
                            conn.execute(
                                "UPDATE work_items SET phase='cancelled', updated=CURRENT_TIMESTAMP WHERE bot='nvoids' AND item_key=?",
                                (key,),
                            )
                    for key in keys:
                        state.audit('manual_review_skip', run_id, key, {'note': review_note})
                    msg = f'Dismissed {len(updated_rows)} item(s) from review.'
                state.end_run(run_id, 'completed')
            finally:
                state.close()

            if learn_review and resolution in {'requeue', 'mark_drafted', 'mark_sent'}:
                from core.qt_records import record_review_learning
                learned_names = record_review_learning(self.root, self._read_profiles(), resume_override, selected)
                if learned_names:
                    msg += f" Saved learning for next jobs ({', '.join(learned_names)})."

            rows = nvoids_review_items(self.root)
            counts = outreach_summary_counts(self.root)
            self._emit_snapshot(tables={'dialog_review': rows}, counters=counts)
            self._contacts_refresh_fn()
            self._emit_event('INFO', msg)
            self._emit_finished(action, True, msg)
        except Exception as exc:
            self._emit_finished(action, False, f'Could not resolve held items: {exc}')
