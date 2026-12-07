"""GUI-independent controller for all Dice workspace operations and concurrent runs."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import uuid

from utils.config_manager import ConfigManager, invalidate_config_cache
from utils.power_utils import allow_sleep, prevent_sleep
from utils.process_lock import ProcessLock, instance_lock
from core.run_telemetry import RunTelemetryTracker
from core.run_checkpoint import dice_checkpoint_payload


_DICE_CONFIG_FIELDS = (
    'search_queries', 'include_keywords', 'exclude_keywords',
    'filter_employment_type', 'filter_posted_date', 'filter_work_setting',
    'filter_radius', 'filter_easy_apply', 'filter_location', 'filter_will_sponsor',
    'filter_salary_min', 'headless_mode', 'batch_excel_saves', 'keep_screen_awake',
    'job_application_limit', 'semantic_enabled', 'profile_name_boost_mode',
    'minimum_ats_fit', 'gen_score_cap', 'unique_score_cap',
    'auto_answer_questions', 'review_before_submit', 'question_matching_enabled',
    'question_groq_ambiguity', 'allow_ai_generated_application_answers',
    'resume_selection_mode', 'ats_bank_minimum', 'ats_bank_coverage',
    'ats_readability_minimum', 'ats_confidence_minimum', 'hybrid_legacy_weight',
    'ats_bank_margin', 'apply_best_available_resume', 'fallback_to_legacy_keywords',
    'auto_scan_enabled',
    'key_rotation_mode', 'continuous_mode',
)

_RETRYABLE_REASONS = (
    'Apply button not found or timed out',
    'Wizard completed max steps but Submit button was never found',
    'Wizard finished all steps but Submit button was never clicked',
    'Failed to click the Apply button',
    'Wizard error',
    'Exception during application',
)

_TERMINAL_SIGNALS = (
    'already applied', 'skipped by user', 'excluded keyword', 'lacks c2c',
    'full-time without c2c', 'w2-only', 'low ats match', 'low ats fit score',
    'ats fit score', 'score below threshold', 'employment type mismatch',
    'skipped (c2c', 'skipped (excluded',
)


def weekly_scan_due(config, now=None):
    if not config.get('auto_scan_enabled') or not config.get('resume_profiles'):
        return False
    try:
        last = datetime.fromisoformat(config.get('last_auto_scan_timestamp', ''))
        return ((now or datetime.now(last.tzinfo)) - last).days >= 7
    except (TypeError, ValueError):
        return True


def _as_list(value) -> list[str]:
    import re
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    return [v.strip() for v in re.split(r'[\n,]+', str(value or '')) if v.strip()]


def _mask_secret(value: str) -> str:
    raw = str(value or '').strip()
    if len(raw) <= 8:
        return '****' if raw else ''
    return f'{raw[:4]}…{raw[-4:]}'


def _extract_location_from_resume_file(file_path: str) -> tuple[str | None, str]:
    if not file_path or not os.path.exists(file_path):
        return None, 'File Missing / Not Found'
    try:
        import re
        from core.file_utils import extract_text_from_file
        text = extract_text_from_file(file_path)
        if not text or not text.strip():
            return None, 'Unreadable Text or Empty File'
        header_text = text[:2500]
        us_states = r'(?:AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY)'
        pattern = rf'\b([A-Z][a-zA-Z\s\.\-]{{2,25}}),\s*({us_states})\b(?:\s+(\d{{5}}(?:-\d{{4}})?))?'
        skip_words = {
            'university', 'college', 'institute', 'school', 'company', 'inc', 'llc',
            'corporation', 'january', 'february', 'march', 'april', 'may', 'june',
            'july', 'august', 'september', 'october', 'november', 'december',
            'software', 'platforms',
        }
        found = []
        for city, state, zip_code in re.findall(pattern, header_text):
            city = city.strip()
            if any(w in city.lower() for w in skip_words):
                continue
            loc = f'{city}, {state}' + (f' {zip_code.strip()}' if zip_code else '')
            if loc not in found:
                found.append(loc)
        if found:
            return found[0], f"Found: {', '.join(found)}"
        return None, 'No location pattern detected in resume header'
    except Exception as exc:
        return None, f'Error parsing resume text: {exc}'


class DiceController:
    """Thread-safe controller owning Dice configuration, review, and automation."""

    def __init__(
        self,
        config_file: str | Path,
        *,
        driver_factory=None,
        login_fn=None,
        fetch_fn=None,
        apply_fn=None,
        cred_loader=None,
    ):
        self.config_file = Path(config_file).resolve()
        self.config_dir = self.config_file.parent
        self.root = self.config_dir.parent
        self.bridge = None
        self._lock = threading.RLock()
        self._initialized = False
        self._running = False
        self._paused = False
        self._stop_requested = False
        self._skip_requested = False
        self._closing = False
        self._scan_stop = threading.Event()
        self._status = 'offline'
        self._worker: threading.Thread | None = None
        self._task_busy: set[str] = set()
        self._tls = threading.local()
        self._driver = None
        self._run_log_handle = None
        self._pending_review: dict | None = None
        self._last_suggested_profile_id = None
        self._last_scan_results: list[dict] = []
        self._suggestions_page = 0
        self._suggestions_total = 0
        self._suggestions_filters = ('', 'Pending')
        self._question_candidates: dict = {}
        self._question_records: dict = {}
        self._verified_key_status: dict[str, str] = {}
        self._driver_factory = driver_factory
        self._login_fn = login_fn
        self._fetch_fn = fetch_fn
        self._apply_fn = apply_fn
        self._cred_loader = cred_loader
        self._telemetry = RunTelemetryTracker()

    def idle(self) -> bool:
        with self._lock:
            return (
                not self._running
                and self._worker is None
                and not self._task_busy
                and self._pending_review is None
            )

    def _emit_event(self, level: str, message: str) -> None:
        ts = datetime.now().strftime('%H:%M:%S')
        lvl = level.upper()
        msg = str(message)
        with self._lock:
            fh = self._run_log_handle
            if fh is not None:
                try:
                    fh.write(f'{ts} [{lvl}] {msg}\n')
                    fh.flush()
                except Exception:
                    pass
        if self.bridge is None:
            return
        self.bridge.event.emit('dice', {
            'time': ts,
            'level': lvl,
            'message': msg,
        })

    def _emit_snapshot(self, **patch) -> None:
        if self.bridge is None:
            return
        self.bridge.snapshot.emit('dice', patch)

    def _emit_finished(self, action: str, ok: bool, message: str) -> None:
        buf = getattr(self._tls, 'finished_buf', None)
        if buf is not None:
            buf.append((action, bool(ok), str(message)))
            return
        if self.bridge is None:
            return
        self.bridge.request_finished.emit('dice', {
            'action': action,
            'ok': bool(ok),
            'message': str(message),
        })

    def _read_config(self) -> dict:
        if not self.config_file.is_file():
            raise FileNotFoundError(f'Missing configuration file: {self.config_file}')
        raw = json.loads(self.config_file.read_text(encoding='utf-8'))
        if not isinstance(raw, dict):
            raise ValueError('settings.json must be a JSON object')
        from core.credential_store import transform_config_secrets, unprotect_secret
        from core.ats_resume_bank import apply_auto_mode_defaults
        return apply_auto_mode_defaults(transform_config_secrets(raw, unprotect_secret))

    def _save_config_update(self, updater) -> dict:
        self.config_dir.mkdir(parents=True, exist_ok=True)
        manager = ConfigManager(str(self.config_dir))
        if self.config_file.is_file():
            try:
                raw = json.loads(self.config_file.read_text(encoding='utf-8'))
                if isinstance(raw, dict):
                    from core.credential_store import transform_config_secrets, unprotect_secret
                    merged = dict(manager.config)
                    merged.update(transform_config_secrets(raw, unprotect_secret))
                    manager.config = merged
            except Exception:
                pass
        updater(manager.config)
        if not manager.save_config():
            raise OSError('Could not save Dice settings')
        invalidate_config_cache()
        return deepcopy(manager.config)

    @staticmethod
    def _visible_fields(config: dict) -> dict:
        fields = {k: config[k] for k in _DICE_CONFIG_FIELDS if k in config}
        fields.setdefault('bot_speed', float(config.get('bot_speed', 1.0)))
        fields.setdefault('opacity_percent', float(config.get('opacity_percent', 100.0)))
        fields.setdefault('transparent_mode', bool(config.get('transparent_mode', False)))
        fields.setdefault('always_on_top', bool(config.get('always_on_top', False)))
        fields.setdefault('continuous_mode', bool(config.get('continuous_mode', False)))
        if config.get('last_auto_scan_timestamp'):
            fields['last_auto_scan_timestamp'] = str(config['last_auto_scan_timestamp'])
        for k, default in (
            ('resume_selection_mode', 'combined'),
            ('ats_bank_minimum', 60.0),
            ('ats_bank_coverage', 80.0),
            ('ats_readability_minimum', 55.0),
            ('ats_confidence_minimum', 60.0),
            ('hybrid_legacy_weight', 20.0),
            ('ats_bank_margin', 3.0),
            ('fallback_to_legacy_keywords', True),
        ):
            fields.setdefault(k, default)
        return fields

    @staticmethod
    def _profile_rows(config: dict) -> list[dict]:
        allowed = (
            'id', 'name', 'enabled', 'role_family', 'boost_mode',
            'file_path', 'keywords', 'unique_keywords', 'must_have',
        )
        profiles = config.get('resume_profiles', [])
        if not isinstance(profiles, list):
            return []
        return [
            {k: item[k] for k in allowed if k in item}
            for item in profiles if isinstance(item, dict)
        ]

    @staticmethod
    def _answer_rows(config: dict) -> list[dict]:
        answers = config.get('application_answers', {})
        if not isinstance(answers, dict):
            return []
        return [
            {'id': str(k), 'pattern': str(k), 'answer': str(v), 'source': 'Explicit settings'}
            for k, v in sorted(answers.items())
        ]

    def _key_rows(self, config: dict) -> list[dict]:
        rows = []
        seen_vals = set()
        for idx, entry in enumerate(config.get('api_keys_list', []) or []):
            if not isinstance(entry, dict):
                continue
            key_val = str(entry.get('key', '')).strip()
            if key_val:
                seen_vals.add(key_val)
            masked = _mask_secret(key_val)
            rows.append({
                'id': str(idx),
                'provider': str(entry.get('provider', 'Groq')),
                'name': str(entry.get('name', f'Key {idx + 1}')),
                'masked': masked,
                'status': self._verified_key_status.get(masked) or ('Configured' if key_val else 'Empty'),
            })
        try:
            if self.root.resolve() == Path(__file__).resolve().parent.parent:
                from core.groq_config import get_groq_key
                shared_groq = str(get_groq_key(str(self.config_dir)) or '').strip()
                if shared_groq and shared_groq not in seen_vals:
                    seen_vals.add(shared_groq)
                    masked = _mask_secret(shared_groq)
                    rows.append({
                        'id': 'shared_groq',
                        'provider': 'Groq',
                        'name': 'Shared store / env',
                        'masked': masked,
                        'status': self._verified_key_status.get(masked) or 'Configured',
                    })
                shared_gemini = str(
                    config.get('gemini_api_key', '')
                    or os.getenv('GEMINI_API_KEY', '')
                    or os.getenv('GOOGLE_API_KEY', '')
                ).strip()
                if shared_gemini and shared_gemini not in seen_vals:
                    masked = _mask_secret(shared_gemini)
                    rows.append({
                        'id': 'shared_gemini',
                        'provider': 'Gemini',
                        'name': 'Saved / env Gemini key',
                        'masked': masked,
                        'status': self._verified_key_status.get(masked) or 'Configured',
                    })
        except Exception:
            pass
        return rows

    def _training_rows(self, config: dict) -> list[dict]:
        db_path = self.root / 'data' / 'learning_v3.db'
        stats = {}
        if db_path.is_file():
            from core.learning_engine import LearningEngine
            engine = LearningEngine(str(db_path), read_only=True)
            try:
                stats = engine.get_stats()
            finally:
                engine.close()
        rows = []
        for profile in config.get('resume_profiles', []) or []:
            if not isinstance(profile, dict):
                continue
            pid = profile.get('id')
            st = stats.get(pid, stats.get(str(pid), {}))
            manual = int(st.get('manual', 0))
            auto = int(st.get('auto', 0))
            rows.append({
                'id': str(pid),
                'name': str(profile.get('name', 'Unknown')),
                'samples': manual + auto,
                'feedback': f'{manual} manual · {auto} auto',
                'updated': str(st.get('last_updated') or ('Trained' if manual + auto else '—')),
            })
        return rows

    @staticmethod
    def _inference_rows() -> list[dict]:
        from core.llm_client import get_inference_rows
        return get_inference_rows()

    def initialize(self, bridge) -> None:
        self.bridge = bridge
        self._run_async('profiles_refresh', self._load_initial_state)

    def _load_initial_state(self, *, emit_finished: bool = True) -> None:
        try:
            config = self._read_config()
            profiles = self._profile_rows(config)
            tables = {
                'profiles': profiles,
                'answers': self._answer_rows(config),
                'keys': self._key_rows(config),
                'training': self._training_rows(config),
                'inference': self._inference_rows(),
            }
            with self._lock:
                first_load = not self._initialized
                self._initialized = True
                if not self._running:
                    self._status = 'ready'
                status = self._status
            self._emit_snapshot(
                status=status,
                fields=self._visible_fields(config),
                tables=tables,
            )
            self._emit_event('INFO', f'Loaded {len(profiles)} Dice résumé profile(s).')
            if emit_finished:
                self._emit_finished('profiles_refresh', True, f'Loaded {len(profiles)} saved résumé profiles.')
            if first_load and weekly_scan_due(config) and not self._closing:
                self._run_async('scan_weekly', lambda: self._handle_scanner_action('scan_weekly', {}))
        except (OSError, ValueError, TypeError) as exc:
            with self._lock:
                self._initialized = True
                if not self._running:
                    self._status = 'ready'
            self._emit_snapshot(status='ready')
            if emit_finished:
                self._emit_finished('profiles_refresh', False, f'Could not read saved Dice settings: {exc}')

    def capabilities(self) -> set[str]:
        with self._lock:
            if not self._initialized:
                return set()
            actions = {
                'profiles_refresh', 'save_search', 'save_settings',
                'profile_save', 'profile_delete', 'profile_autofill',
                'profile_audit', 'profile_relink', 'matcher_test', 'matcher_save_suggestions',
                'bank_prefer', 'bank_reject',
                'outcomes_refresh', 'export_applied', 'export_not_applied', 'export_excluded',
                'answer_save', 'answer_delete',
                'questions_refresh', 'question_save', 'question_find',
                'question_approve', 'question_reject', 'question_reconfirm',
                'train_sample', 'training_analyze', 'training_ai_advice', 'training_approve',
                'training_reject', 'training_refresh', 'training_reset', 'learning_reset',
                'key_add', 'key_remove', 'key_test', 'scan_selected', 'scan_all', 'scan_weekly',
                'scan_raw', 'scan_save', 'inference_refresh',
                'suggestions_refresh', 'suggestions_review', 'suggestions_dismiss',
                'suggestions_restore',
                'logs_refresh', 'logs_folder', 'support_report',
                'review_refresh', 'review_verify',
            }
            if self._suggestions_page > 0:
                actions.add('suggestions_previous')
            if (self._suggestions_page + 1) * 100 < self._suggestions_total:
                actions.add('suggestions_next')
            if self._running:
                if self._paused:
                    actions.update({'resume', 'stop'})
                else:
                    actions.update({'pause', 'skip', 'stop'})
                if self._pending_review is not None:
                    actions.add('review_response')
            else:
                actions.update({'start', 'retry_selected', 'retry_answered', 'review_resolve'})
            return actions

    def request(self, action: str, payload: dict) -> None:
        if action not in self.capabilities():
            raise ValueError(f'Dice action unavailable: {action}')
        if action == 'start':
            self._start_run(payload, retry_jobs=None)
        elif action == 'pause':
            with self._lock:
                self._paused = True
                self._status = 'paused'
                self._telemetry.set_status('paused')
                tel = self._telemetry.payload()
            self._emit_snapshot(status='paused', **({'run_telemetry': tel} if tel else {}))
            self._emit_event('INFO', 'Dice run paused.')
        elif action == 'resume':
            with self._lock:
                self._paused = False
                self._status = 'running'
                self._telemetry.set_status('running')
                tel = self._telemetry.payload()
            self._emit_snapshot(status='running', **({'run_telemetry': tel} if tel else {}))
            self._emit_event('INFO', 'Dice run resumed.')
        elif action == 'skip':
            with self._lock:
                self._skip_requested = True
            self._emit_event('INFO', 'Skip requested for current Dice job.')
        elif action == 'stop':
            with self._lock:
                self._stop_requested = True
                self._paused = False
                self._scan_stop.set()
                self._status = 'stopping'
                self._telemetry.set_status('stopping')
                tel = self._telemetry.payload()
                if self._pending_review is not None:
                    self._pending_review['approved'] = False
                    self._pending_review['event'].set()
            self._emit_snapshot(status='stopping', **({'run_telemetry': tel} if tel else {}))
            self._emit_event('WARNING', 'Stop requested for Dice run.')
        elif action == 'review_response':
            self._handle_review_response(payload)
        elif action == 'retry_selected':
            self._retry_selected(payload)
        elif action == 'retry_answered':
            self._retry_answered()
        elif action == 'profiles_refresh':
            self._run_async(action, self._load_initial_state)
        elif action in ('save_search', 'save_settings'):
            self._run_async(action, lambda: self._save_fields(action, payload))
        elif action in ('profile_save', 'profile_delete', 'profile_autofill', 'profile_audit', 'profile_relink'):
            self._run_async(action, lambda: self._handle_profile_action(action, payload))
        elif action in ('matcher_test', 'matcher_save_suggestions'):
            self._run_async(action, lambda: self._handle_matcher_action(action, payload))
        elif action in ('bank_prefer', 'bank_reject'):
            self._run_async(action, lambda: self._handle_bank_feedback(action, payload))
        elif action in ('export_applied', 'export_not_applied', 'export_excluded'):
            self._run_async(action, lambda: self._open_export(action))
        elif action in ('answer_save', 'answer_delete'):
            self._run_async(action, lambda: self._handle_answer_action(action, payload))
        elif action in (
            'questions_refresh', 'question_save', 'question_find',
            'question_approve', 'question_reject', 'question_reconfirm',
        ):
            self._run_async(action, lambda: self._handle_question_action(action, payload))
        elif action in (
            'train_sample', 'training_analyze', 'training_ai_advice', 'training_approve', 'training_reject',
            'training_refresh', 'training_reset', 'learning_reset',
        ):
            self._run_async(action, lambda: self._handle_training_action(action, payload))
        elif action in (
            'key_add', 'key_remove', 'key_test', 'scan_selected', 'scan_all', 'scan_weekly',
            'scan_raw', 'scan_save', 'inference_refresh',
        ):
            self._run_async(action, lambda: self._handle_scanner_action(action, payload))
        elif action in (
            'suggestions_refresh', 'suggestions_previous', 'suggestions_next',
            'suggestions_review', 'suggestions_dismiss', 'suggestions_restore',
        ):
            self._run_async(action, lambda: self._handle_suggestions_action(action, payload))
        elif action in ('logs_refresh', 'logs_folder', 'support_report'):
            self._run_async(action, lambda: self._handle_logs_action(action, payload))
        elif action in ('review_refresh', 'review_verify', 'review_resolve'):
            self._run_async(action, lambda: self._handle_review_items_action(action, payload))
        else:
            raise ValueError(f'Unsupported Dice action: {action}')

    def cancel_background_tasks(self) -> None:
        """Signal non-critical background scanner tasks to stop cleanly without persisting partial state."""
        with self._lock:
            self._closing = True
            self._scan_stop.set()

    def _run_async(self, task_name: str, fn) -> None:
        with self._lock:
            if task_name in self._task_busy:
                raise ValueError(f'{task_name} is already running')
            self._task_busy.add(task_name)

        def runner():
            buffered = []
            self._tls.finished_buf = buffered
            try:
                fn()
            finally:
                self._tls.finished_buf = None
                with self._lock:
                    self._task_busy.discard(task_name)
                self._emit_snapshot()
                for act, ok, msg in buffered:
                    self._emit_finished(act, ok, msg)

        try:
            threading.Thread(target=runner, name=f'Dice-{task_name}', daemon=True).start()
        except BaseException:
            with self._lock:
                self._task_busy.discard(task_name)
            raise

    # ── Settings & profiles ──────────────────────────────────────────────────

    def _save_fields(self, action: str, payload: dict) -> None:
        try:
            speed = payload.get('bot_speed')
            if speed is not None:
                self._apply_dice_speed(float(speed))
            updated = self._save_config_update(lambda cfg: self._merge_settings(cfg, payload))
            self._emit_snapshot(fields=self._visible_fields(updated))
            self._emit_event('INFO', 'Dice settings saved.')
            self._emit_finished(action, True, 'Dice settings saved.')
        except Exception as exc:
            self._emit_finished(action, False, f'Could not save Dice settings: {exc}')

    @staticmethod
    def _merge_settings(cfg: dict, payload: dict) -> None:
        list_keys = {'search_queries', 'include_keywords', 'exclude_keywords'}
        bool_keys = {
            'filter_easy_apply', 'filter_will_sponsor', 'headless_mode',
            'batch_excel_saves', 'keep_screen_awake', 'semantic_enabled',
            'auto_answer_questions', 'review_before_submit', 'question_matching_enabled',
            'question_groq_ambiguity', 'allow_ai_generated_application_answers',
            'apply_best_available_resume', 'fallback_to_legacy_keywords',
            'auto_scan_enabled', 'continuous_mode',
            'always_on_top', 'transparent_mode',
        }
        percent_keys = {
            'minimum_ats_fit',
            'ats_bank_minimum', 'ats_bank_coverage', 'ats_readability_minimum',
            'ats_confidence_minimum', 'hybrid_legacy_weight', 'ats_bank_margin',
        }
        float_keys = percent_keys | {
            'gen_score_cap', 'unique_score_cap',
            'bot_speed', 'opacity_percent',
        }
        for key in _DICE_CONFIG_FIELDS + ('bot_speed', 'opacity_percent', 'transparent_mode', 'always_on_top'):
            if key not in payload:
                continue
            val = payload[key]
            if key in list_keys:
                cfg[key] = _as_list(val)
            elif key in bool_keys:
                cfg[key] = bool(val)
            elif key == 'job_application_limit':
                cfg[key] = max(0, int(val))
            elif key in float_keys:
                fval = float(val)
                if not math.isfinite(fval):
                    raise ValueError(f'{key} must be a finite number.')
                if key in percent_keys and not 0.0 <= fval <= 100.0:
                    raise ValueError(f'{key} must be between 0 and 100.')
                cfg[key] = fval
            elif key == 'resume_selection_mode':
                mode = str(val or 'combined').strip().lower()
                if mode not in ('combined', 'ats', 'existing'):
                    raise ValueError('Invalid résumé selection mode.')
                cfg[key] = mode
            else:
                cfg[key] = '' if val is None else str(val).strip()
        if 'hybrid_legacy_weight' in payload:
            cfg['ats_engine_version'] = 2

    @staticmethod
    def _apply_dice_speed(speed: float) -> None:
        val = max(0.05, float(speed))
        ms = sys.modules.get('core.main_script')
        if ms is not None:
            ms.GLOBAL_SPEED_MULTIPLIER = val
        from utils.timing import set_speed_multiplier
        set_speed_multiplier(val)

    def _handle_profile_action(self, action: str, payload: dict) -> None:
        if action == 'profile_save':
            fields = payload.get('fields', payload)
            selected = payload.get('selected', [])
            name = str(fields.get('profile_name', '')).strip()
            file_path = str(fields.get('file_path', '')).strip()
            if not name or not file_path:
                self._emit_finished(action, False, 'Provide both profile name and résumé file path.')
                return
            if not os.path.exists(file_path):
                self._emit_finished(action, False, f'Résumé file not found: {file_path}')
                return
            sel_id = selected[0].get('id') if selected else None
            role_family = str(fields.get('role_family', 'auto')).strip().lower()
            if role_family == 'auto':
                role_family = ''
            boost = str(fields.get('boost_mode', 'off')).strip().lower()
            entry = {
                'name': name,
                'file_path': str(Path(file_path).resolve()),
                'unique_keywords': _as_list(fields.get('unique_keywords', '')),
                'keywords': _as_list(fields.get('keywords', '')),
                'must_have': _as_list(fields.get('must_have', '')),
                'boost_mode': boost if boost in {'off', 'low', 'high', 'exact'} else 'off',
                'role_family': role_family,
            }

            def updater(cfg):
                profiles = list(cfg.get('resume_profiles', []) or [])
                target = None
                if sel_id is not None:
                    for p in profiles:
                        if str(p.get('id')) == str(sel_id):
                            target = p
                            break
                if target is not None:
                    for p in profiles:
                        if p.get('name') == name and str(p.get('id')) != str(sel_id):
                            raise ValueError(f"Another profile named '{name}' already exists.")
                    target.update(entry)
                else:
                    for p in profiles:
                        if p.get('name') == name:
                            raise ValueError(f"A profile named '{name}' already exists.")
                    max_id = 0
                    for p in profiles:
                        try:
                            max_id = max(max_id, int(p.get('id', 0)))
                        except (TypeError, ValueError):
                            pass
                    entry['id'] = max_id + 1
                    profiles.append(entry)
                cfg['resume_profiles'] = profiles

            try:
                updated = self._save_config_update(updater)
                self._emit_snapshot(tables={'profiles': self._profile_rows(updated)})
                self._emit_event('INFO', f"Saved résumé profile '{name}'.")
                self._emit_finished(action, True, f"Saved profile '{name}'.")
            except Exception as exc:
                self._emit_finished(action, False, str(exc))

        elif action == 'profile_delete':
            selected = payload.get('selected', [])
            if not selected:
                self._emit_finished(action, False, 'Select a résumé profile to delete.')
                return
            sel_id = selected[0].get('id')
            sel_name = selected[0].get('name')

            def updater(cfg):
                profiles = list(cfg.get('resume_profiles', []) or [])
                if sel_id is not None and str(sel_id).strip() != '':
                    remaining = [p for p in profiles if str(p.get('id')) != str(sel_id)]
                else:
                    remaining = [p for p in profiles if not sel_name or p.get('name') != sel_name]
                if len(remaining) == len(profiles):
                    raise ValueError('Selected profile not found.')
                cfg['resume_profiles'] = remaining

            try:
                updated = self._save_config_update(updater)
                db_path = self.root / 'data' / 'learning_v3.db'
                if db_path.is_file() and sel_id is not None:
                    from core.learning_engine import LearningEngine
                    le = LearningEngine(str(db_path))
                    try:
                        le.delete_profile_history(sel_id)
                    finally:
                        le.close()
                self._emit_snapshot(tables={
                    'profiles': self._profile_rows(updated),
                    'training': self._training_rows(updated),
                })
                self._emit_event('INFO', f"Deleted profile '{sel_name or sel_id}'.")
                self._emit_finished(action, True, 'Profile deleted.')
            except Exception as exc:
                self._emit_finished(action, False, str(exc))

        elif action == 'profile_autofill':
            fields = payload.get('fields', payload)
            file_path = str(fields.get('file_path', '')).strip()
            if not file_path or not os.path.exists(file_path):
                self._emit_finished(action, False, 'Select a valid résumé file first.')
                return
            from core.llm_client import collect_api_keys
            config = self._read_config()
            keys = collect_api_keys(config, self.config_dir)
            if not keys:
                self._emit_finished(action, False, 'Add a Groq or Gemini API key in AI & Keys first.')
                return
            try:
                from core.file_utils import extract_text_from_file
                from core.groq_resume_scorer import GroqResumeScorer
                text = extract_text_from_file(file_path)
                if not text:
                    raise ValueError('Could not extract text from the résumé file.')
                data = GroqResumeScorer.auto_extract_profile(keys, text, lambda m: self._emit_event('INFO', m))
                if not data:
                    raise ValueError('AI could not extract profile fields.')
                patch_fields = {}
                if data.get('name'):
                    patch_fields['profile_name'] = str(data['name'])
                if data.get('unique_keywords'):
                    patch_fields['unique_keywords'] = ', '.join(data['unique_keywords'])
                if data.get('keywords'):
                    patch_fields['keywords'] = ', '.join(data['keywords'])
                if patch_fields:
                    self._emit_snapshot(fields=patch_fields, force_fields=list(patch_fields.keys()))
                self._emit_finished(action, True, 'AI auto-fill complete. Review and click Save profile.')
            except Exception as exc:
                self._emit_finished(action, False, f'Auto-fill failed: {exc}')

        elif action == 'profile_audit':
            try:
                config = self._read_config()
                search_loc = str(config.get('filter_location', '')).strip()
                rows = []
                for p in config.get('resume_profiles', []) or []:
                    fp = str(p.get('file_path', '')).strip()
                    if not fp or not os.path.exists(fp):
                        f_stat = 'Missing file'
                    elif os.path.basename(fp).startswith('~$'):
                        f_stat = 'Temp/lock file'
                    else:
                        f_stat = 'Valid file'
                    uni = p.get('unique_keywords') or []
                    gen = p.get('keywords') or []
                    if not uni and not gen:
                        kw_stat = 'No keywords'
                    elif not uni or not gen:
                        kw_stat = f'{len(uni)} priority / {len(gen)} general'
                    else:
                        kw_stat = f'{len(uni)} priority, {len(gen)} general'
                    loc, _ = _extract_location_from_resume_file(fp)
                    if f_stat != 'Valid file':
                        loc_stat = 'Unchecked'
                    elif loc and search_loc and search_loc.lower() not in loc.lower():
                        loc_stat = f'{loc} (differs from {search_loc})'
                    else:
                        loc_stat = loc or 'No header location'
                    rows.append({
                        'id': p.get('id'),
                        'name': p.get('name', 'Unnamed'),
                        'file_status': f_stat,
                        'location_status': loc_stat,
                        'keyword_status': kw_stat,
                        'file_path': fp,
                    })
                self._emit_snapshot(tables={'dialog_audit': rows})
                self._emit_finished(action, True, f'Audited {len(rows)} résumé profile(s).')
            except Exception as exc:
                self._emit_finished(action, False, f'Audit failed: {exc}')

        elif action == 'profile_relink':
            selected = payload.get('selected', [])
            fields = payload.get('fields', {})
            new_path = str(fields.get('file_path', '')).strip()
            if not selected:
                self._emit_finished(action, False, 'Select a profile row first.')
                return
            if not new_path or not os.path.exists(new_path):
                self._emit_finished(action, False, 'Provide a valid replacement file path first.')
                return
            sel_id = selected[0].get('id')
            sel_name = selected[0].get('name')
            norm = str(Path(new_path).resolve())

            def updater(cfg):
                for p in cfg.get('resume_profiles', []) or []:
                    if str(p.get('id')) == str(sel_id) or p.get('name') == sel_name:
                        p['file_path'] = norm
                        return
                raise ValueError('Profile not found.')

            try:
                updated = self._save_config_update(updater)
                self._emit_snapshot(tables={'profiles': self._profile_rows(updated)})
                self._handle_profile_action('profile_audit', {})
                self._emit_finished(action, True, f"Re-linked file for '{sel_name}'.")
            except Exception as exc:
                self._emit_finished(action, False, str(exc))

    def _handle_matcher_action(self, action: str, payload: dict) -> None:
        fields = payload.get('fields', {})
        if action == 'matcher_test':
            jd = str(fields.get('jd', '')).strip()
            if not jd:
                self._emit_finished(action, False, 'Paste a job description to run the match test.')
                return
            try:
                config = self._read_config()
                profiles = config.get('resume_profiles', []) or []
                from core.matcher import ResumeMatcher
                le = None
                db_path = self.root / 'data' / 'learning_v3.db'
                if db_path.is_file():
                    from core.learning_engine import LearningEngine
                    le = LearningEngine(str(db_path), read_only=True)
                try:
                    matcher = ResumeMatcher(
                        profiles,
                        learning_engine=le,
                        gen_score_cap=float(config.get('gen_score_cap', 12.0)),
                        unique_score_cap=float(config.get('unique_score_cap', 30.0)),
                    )
                    ranked = matcher.score_profiles(
                        jd, job_title='Simulator Test',
                        name_boost_mode=str(config.get('profile_name_boost_mode', 'off')),
                        full_bank=True,
                    )
                finally:
                    if le is not None:
                        le.close()
                rows = []
                for idx, r in enumerate(ranked, 1):
                    rows.append({
                        'id': str(r.get('id', idx)),
                        'rank': idx,
                        'name': r.get('name', ''),
                        'score': round(float(r.get('score', 0.0)), 1),
                        'coverage': f"{r.get('coverage', 0)}%",
                        'must_have': 'Pass' if r.get('must_have_ok', True) else 'Missing',
                        'missed': r.get('missed_keywords', []),
                    })
                self._emit_snapshot(tables={'dialog_matcher': rows})
                self._emit_finished(action, True, f'Ranked {len(rows)} profile(s).')
            except Exception as exc:
                self._emit_finished(action, False, f'Match test failed: {exc}')

        elif action == 'matcher_save_suggestions':
            selected = payload.get('selected', [])
            if not selected:
                self._emit_finished(action, False, 'Select a ranked result row to save suggestions.')
                return
            row = selected[0]
            missed = row.get('missed') or []
            if not missed:
                self._emit_finished(action, False, 'No missed keywords recorded on selected row.')
                return
            from core.keyword_suggestions import KeywordSuggestions
            ks = KeywordSuggestions(self.root / 'data' / 'keyword_suggestions.db')
            ks.save(missed, row.get('name', ''), 'Match simulator', '', 'Simulator gap; verify against résumé')
            self._emit_finished(action, True, f"Saved {len(missed)} suggestion(s) for '{row.get('name', '')}'.")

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
            role_family = row.get('role_family') or 'general'
            accepted = action == 'bank_prefer'
            FEEDBACK.record(role_family, doc['file_hash'], accepted=accepted)
            self._emit_finished(
                action, True,
                f"Recorded explicit {'preference' if accepted else 'rejection'} for '{row.get('name', '')}'.",
            )
        except Exception as exc:
            self._emit_finished(action, False, f'Could not record feedback: {exc}')

    # ── Outcomes & Exports ───────────────────────────────────────────────────

    def _flush_exports(self, state):
        """Project the durable pending outcomes into the two legacy workbooks."""
        import pandas as pd
        from utils.workbook_io import write_frame

        allowed = {self.root / name for name in ('applied_jobs.xlsx', 'not_applied_jobs.xlsx')}
        batches = {}
        remaining = 0
        for task in state.pending_exports('dice'):
            try:
                data = json.loads(task['record_json'])
                target = Path(data['path']).resolve()
                if target not in allowed or not data['record'].get('Job URL'):
                    raise ValueError('Unexpected Dice export path or missing job URL')
                batches.setdefault(target, []).append((task['item_key'], data['record']))
            except (ValueError, KeyError, TypeError):
                remaining += 1
        for target, items in batches.items():
            try:
                with ProcessLock(target, timeout=2):
                    old = pd.read_excel(target, engine='openpyxl') if target.is_file() else pd.DataFrame()
                    if not old.empty and 'Job URL' not in old:
                        raise ValueError('Workbook has no Job URL column')
                    new = pd.DataFrame([record for _, record in items])
                    key = lambda col: col.fillna('').astype(str).str.strip().str.casefold().str.rstrip('/')
                    if 'Job URL' in old:
                        old = old.loc[~key(old['Job URL']).isin(key(new['Job URL']))]
                    write_frame(pd.concat((old, new), ignore_index=True), target)
                for task_key, _ in items:
                    state.finish_export(task_key)
            except Exception:
                remaining += len(items)
        return remaining

    def _open_export(self, action: str) -> None:
        mapping = {
            'export_applied': self.root / 'applied_jobs.xlsx',
            'export_not_applied': self.root / 'not_applied_jobs.xlsx',
            'export_excluded': self.root / 'excluded_jobs.xlsx',
        }
        target = mapping[action]
        if action != 'export_excluded' and (self.root / 'data' / 'bot_state.db').is_file():
            if self._running:
                self._emit_finished(action, False, 'Wait for the Dice run to finish before opening this workbook.')
                return
            try:
                from core.state_store import StateStore
                with instance_lock('dice', self.root / 'data'):
                    state = StateStore(str(self.root / 'data' / 'bot_state.db'))
                    try:
                        remaining = self._flush_exports(state)
                    finally:
                        state.close()
                if remaining:
                    self._emit_finished(action, False, 'Some exports are pending. Close Excel and try again; application outcomes are already saved.')
                    return
            except (OSError, TimeoutError):
                self._emit_finished(action, False, 'Dice data is in use. Try opening the workbook again after the other run finishes.')
                return
        if not target.is_file():
            self._emit_finished(action, False, f'{target.name} does not exist yet.')
            return
        try:
            if sys.platform == 'win32':
                os.startfile(str(target))
            elif sys.platform == 'darwin':
                subprocess.Popen(['open', str(target)])
            else:
                subprocess.Popen(['xdg-open', str(target)])
            self._emit_finished(action, True, f'Opened {target.name}.')
        except Exception as exc:
            self._emit_finished(action, False, f'Could not open {target.name}: {exc}')

    # ── Explicit answers & unanswered question review ────────────────────────

    def _handle_answer_action(self, action: str, payload: dict) -> None:
        if action == 'answer_save':
            pattern = str(payload.get('question_pattern', '')).strip().lower()
            answer = str(payload.get('answer_text', '')).strip()
            if not pattern or not answer:
                self._emit_finished(action, False, 'Enter both a question pattern and your truthful answer.')
                return
            try:
                updated = self._save_config_update(
                    lambda cfg: cfg.setdefault('application_answers', {}).update({pattern: answer})
                )
                self._emit_snapshot(tables={'answers': self._answer_rows(updated)})
                self._emit_finished(action, True, f"Saved answer for '{pattern}'.")
            except Exception as exc:
                self._emit_finished(action, False, str(exc))
        elif action == 'answer_delete':
            selected = payload.get('selected', [])
            if not selected:
                self._emit_finished(action, False, 'Select an answer mapping to delete.')
                return
            patterns = [str(r.get('pattern', r.get('id', ''))) for r in selected]

            def updater(cfg):
                answers = dict(cfg.get('application_answers', {}) or {})
                for p in patterns:
                    answers.pop(p, None)
                cfg['application_answers'] = answers

            try:
                updated = self._save_config_update(updater)
                self._emit_snapshot(tables={'answers': self._answer_rows(updated)})
                self._emit_finished(action, True, f'Deleted {len(patterns)} answer mapping(s).')
            except Exception as exc:
                self._emit_finished(action, False, str(exc))

    def _handle_question_action(self, action: str, payload: dict) -> None:
        from core.question_memory import QuestionMemory
        memory = QuestionMemory(self.root / 'data' / 'dice_questions.db')
        selected = payload.get('selected', [])
        fields = payload.get('fields', {})

        if action == 'questions_refresh':
            rows = self._question_table_rows(memory)
            self._emit_snapshot(tables={'dialog_questions': rows})
            self._emit_finished(action, True, f'Loaded {len(rows)} recorded question(s).')
            return

        if not selected:
            self._emit_finished(action, False, 'Select a question row first.')
            return
        row_id = selected[0].get('id')
        record = self._question_records.get(row_id) or selected[0]
        q_text = str(record.get('question', ''))
        details = json.loads(record.get('details_json') or '{}')

        try:
            if action == 'question_save':
                answer = str(fields.get('answer', '')).strip()
                memory.save(q_text, details, answer)
                msg = f"Saved answer for '{q_text[:50]}'."
            elif action == 'question_find':
                config = self._read_config()
                from core.llm_client import collect_api_keys
                from core.groq_resume_scorer import GroqResumeScorer
                from core.question_matching import QuestionMatcher
                keys = collect_api_keys(config, self.config_dir)
                scorer = GroqResumeScorer(api_keys=keys, key_mode=str(config.get('key_rotation_mode', 'random')))
                matcher = QuestionMatcher(memory, scorer if config.get('question_groq_ambiguity', True) else None)
                res = matcher.find(q_text, details)
                self._question_candidates[record.get('pattern', q_text.lower())] = res
                msg = f"{res.get('source', 'Matcher')}: {res.get('reason', 'No candidate found.')}"
            elif action == 'question_approve':
                cand = self._question_candidates.get(record.get('pattern', q_text.lower()))
                if not cand or not cand.get('candidate_id'):
                    raise ValueError('Run Find candidates first to choose an approved version.')
                memory.approve(q_text, details, cand['candidate_id'])
                msg = 'Approved question association.'
            elif action == 'question_reject':
                self._question_candidates.pop(record.get('pattern', q_text.lower()), None)
                msg = 'Rejected candidate suggestion.'
            elif action == 'question_reconfirm':
                count = memory.require_reconfirmation(q_text, details)
                msg = f'Marked {count} associated question(s) for reconfirmation.'
            else:
                msg = 'Done.'
            rows = self._question_table_rows(memory)
            self._emit_snapshot(tables={'dialog_questions': rows})
            self._emit_finished(action, True, msg)
        except Exception as exc:
            self._emit_finished(action, False, str(exc))

    def _question_table_rows(self, memory) -> list[dict]:
        from core.question_categories import question_category
        records = memory.review_records()
        self._question_records = {}
        rows = []
        for r in records:
            details = json.loads(r.get('details_json') or '{}')
            approved = r.get('_approved')
            rid = str(r.get('pattern', r.get('question', '')))
            self._question_records[rid] = r
            rows.append({
                'id': rid,
                'category': question_category(r.get('question', '')),
                'question': r.get('question', ''),
                'status': 'Approved' if approved else str(r.get('status', 'pending')).title(),
                'choices': ', '.join(details.get('options') or []) or 'Free text',
                'seen': r.get('occurrences', 1),
                'details_json': r.get('details_json') or '{}',
                'pattern': r.get('pattern', ''),
            })
        return rows

    # ── AI Training ──────────────────────────────────────────────────────────

    def _handle_training_action(self, action: str, payload: dict) -> None:
        db_path = self.root / 'data' / 'learning_v3.db'
        try:
            config = self._read_config()
            profiles = config.get('resume_profiles', []) or []
            if action == 'training_refresh':
                self._emit_snapshot(tables={'training': self._training_rows(config)})
                self._emit_finished(action, True, 'Training statistics refreshed.')
                return
            if action == 'learning_reset':
                from core.learning_engine import LearningEngine
                le = LearningEngine(str(db_path))
                try:
                    for p in profiles:
                        le.delete_profile_history(p.get('id'))
                finally:
                    le.close()
                self._emit_snapshot(tables={'training': self._training_rows(config)})
                self._emit_finished(action, True, 'Cleared all AI learning history.')
                return
            if action == 'training_reset':
                selected = payload.get('selected', [])
                if not selected:
                    self._emit_finished(action, False, 'Select a profile row to reset.')
                    return
                pid = selected[0].get('id')
                from core.learning_engine import LearningEngine
                le = LearningEngine(str(db_path))
                try:
                    le.delete_profile_history(pid)
                finally:
                    le.close()
                self._emit_snapshot(tables={'training': self._training_rows(config)})
                self._emit_finished(action, True, f"Reset training data for '{selected[0].get('name', pid)}'.")
                return

            fields = payload.get('fields', payload) if isinstance(payload.get('fields'), dict) else payload
            jd = str(fields.get('training_jd', payload.get('training_jd', ''))).strip()
            target_pid = str(fields.get('target_profile_id', payload.get('target_profile_id', ''))).strip()
            if action == 'training_ai_advice':
                if not jd:
                    self._emit_finished(action, False, 'Paste a job description first.')
                    return
                if not profiles:
                    self._emit_finished(action, False, 'Add at least one résumé profile first.')
                    return
                from core.llm_client import analyze_jd_fit, collect_api_keys
                keys = collect_api_keys(config, self.config_dir)
                if not keys:
                    self._emit_finished(action, False, 'Add a Gemini or Groq API key in AI & Keys first.')
                    return
                chosen = next(
                    (x for x in profiles if target_pid and (str(x.get('id')) == target_pid or x.get('name') == target_pid)),
                    None,
                )
                if chosen is None:
                    from core.matcher import ResumeMatcher
                    ranked = ResumeMatcher(profiles).score_profiles(
                        jd, job_title='Target Role',
                        name_boost_mode=str(config.get('profile_name_boost_mode', 'off')),
                        full_bank=True,
                    )
                    if ranked:
                        best_id = ranked[0].get('id')
                        chosen = next((x for x in profiles if str(x.get('id')) == str(best_id)), profiles[0])
                    else:
                        chosen = profiles[0]
                resume_text = ''
                fp = str(chosen.get('file_path', '')).strip()
                if fp and os.path.exists(fp):
                    try:
                        from core.file_utils import extract_text_from_file
                        resume_text = extract_text_from_file(fp) or ''
                    except Exception:
                        resume_text = ''
                kws = list(chosen.get('unique_keywords') or []) + list(chosen.get('keywords') or [])
                advice = analyze_jd_fit(
                    keys,
                    job_title=str(chosen.get('name', 'Target Role')),
                    job_description=jd,
                    profile_name=str(chosen.get('name', 'Selected Profile')),
                    profile_keywords=kws,
                    resume_text=resume_text,
                    key_mode=str(config.get('key_rotation_mode', 'random')),
                    log_callback=lambda m: self._emit_event('INFO', m),
                )
                lines = [
                    f"Provider: {advice['provider']} ({advice['model']})   |   Profile: {chosen.get('name', '')}   |   Fit: {advice['fit_score']}/100",
                    '',
                    f"Summary: {advice['fit_summary'] or '—'}",
                    '',
                    'Matching Strengths:',
                    *([f"  • {s}" for s in advice['strengths']] or ['  • None highlighted']),
                    '',
                    'Skill Gaps (Verify Against Real Experience Only):',
                    *([f"  • {s}" for s in advice['skill_gaps']] or ['  • None identified']),
                    '',
                    'Interview / Outreach Talking Points:',
                    *([f"  • {s}" for s in advice['talking_points']] or ['  • —']),
                ]
                if advice['caution_notes']:
                    lines.extend(['', 'Cautions / Blockers:', *[f"  • {s}" for s in advice['caution_notes']]])
                patch = {
                    'target_profile_id': str(chosen.get('id', '')),
                    'training_ai_advice': '\n'.join(lines),
                }
                self._emit_snapshot(
                    fields=patch,
                    force_fields=['target_profile_id', 'training_ai_advice'],
                    tables={'inference': self._inference_rows()},
                )
                self._emit_finished(
                    action, True,
                    f"AI Fit Advisor ({advice['provider']} · {advice['model']}): {advice['fit_score']}/100 for '{chosen.get('name', '')}'."
                )
                return
            if action in ('train_sample', 'training_analyze'):
                if not jd:
                    self._emit_finished(action, False, 'Paste a job description first.')
                    return
                if not profiles:
                    self._emit_finished(action, False, 'Add at least one résumé profile first.')
                    return
                from core.learning_engine import LearningEngine
                from core.matcher import ResumeMatcher
                le = LearningEngine(str(db_path))
                try:
                    if action == 'train_sample':
                        p = next((x for x in profiles if str(x.get('id')) == target_pid or x.get('name') == target_pid), profiles[0])
                        le.record_success(p.get('id'), f"Manual Training: {p.get('name')}", jd, source='manual')
                        self._emit_snapshot(tables={'training': self._training_rows(config)})
                        self._emit_finished(action, True, f"Trained profile '{p.get('name')}' on sample.")
                    else:
                        matcher = ResumeMatcher(profiles, learning_engine=le)
                        ranked = matcher.score_profiles(
                            jd, job_title='Target Role',
                            name_boost_mode=str(config.get('profile_name_boost_mode', 'off')),
                            full_bank=True,
                        )
                        if not ranked:
                            self._emit_finished(action, False, 'No matching keywords found in profiles.')
                            return
                        best = ranked[0]
                        if target_pid:
                            best = next((r for r in ranked if str(r.get('id')) == target_pid or r.get('name') == target_pid), best)
                        self._last_suggested_profile_id = best.get('id')
                        self._emit_snapshot(fields={'target_profile_id': str(best.get('id', ''))}, force_fields=['target_profile_id'])
                        self._emit_finished(action, True, f"Suggested '{best.get('name')}' (coverage {best.get('coverage', 0)}%). Click Approve match to save.")
                finally:
                    le.close()
            elif action == 'training_approve':
                if self._last_suggested_profile_id is None and not target_pid:
                    self._emit_finished(action, False, 'Run Analyze JD first or enter a target profile ID.')
                    return
                pid = self._last_suggested_profile_id if self._last_suggested_profile_id is not None else target_pid
                p = next((x for x in profiles if str(x.get('id')) == str(pid)), None)
                from core.learning_engine import LearningEngine
                le = LearningEngine(str(db_path))
                try:
                    le.record_success(p.get('id') if p else pid, f"Approved Match: {p.get('name') if p else pid}", jd, source='manual')
                finally:
                    le.close()
                self._last_suggested_profile_id = None
                self._emit_snapshot(tables={'training': self._training_rows(config)})
                self._emit_finished(action, True, 'Approved match recorded in AI memory.')
            elif action == 'training_reject':
                self._last_suggested_profile_id = None
                self._emit_finished(action, True, 'Suggestion rejected.')
        except Exception as exc:
            self._emit_finished(action, False, f'Training action failed: {exc}')

    # ── AI & Keys & Keyword Scanner ──────────────────────────────────────────

    def _handle_scanner_action(self, action: str, payload: dict) -> None:
        try:
            if action == 'inference_refresh':
                self._emit_snapshot(tables={'inference': self._inference_rows()})
                self._emit_finished(action, True, 'Inference activity refreshed.')
                return
            if action == 'key_add':
                provider = str(payload.get('provider', 'groq')).strip().capitalize()
                name = str(payload.get('key_name', '')).strip() or f'{provider} Key'
                api_key = str(payload.get('api_key', '')).strip()
                if not api_key:
                    self._emit_finished(action, False, 'Enter an API key first.')
                    return

                def updater(cfg):
                    keys = list(cfg.get('api_keys_list', []) or [])
                    keys.append({'provider': provider, 'name': name, 'key': api_key})
                    cfg['api_keys_list'] = keys

                updated = self._save_config_update(updater)
                self._emit_snapshot(tables={'keys': self._key_rows(updated)})
                self._emit_finished(action, True, f'Saved {provider} key securely.')
                return
            if action == 'key_remove':
                selected = payload.get('selected', [])
                if not selected:
                    self._emit_finished(action, False, 'Select an API key row to remove.')
                    return
                indices = {int(r['id']) for r in selected if str(r.get('id', '')).isdigit()}

                def updater(cfg):
                    keys = list(cfg.get('api_keys_list', []) or [])
                    cfg['api_keys_list'] = [k for i, k in enumerate(keys) if i not in indices]

                updated = self._save_config_update(updater)
                self._emit_snapshot(tables={'keys': self._key_rows(updated)})
                self._emit_finished(action, True, 'Removed selected API key.')
                return

            config = self._read_config()
            if action == 'key_test':
                from core.llm_client import collect_api_keys, mask_key, verify_api_key
                fields = payload.get('fields', payload) if isinstance(payload.get('fields'), dict) else {}
                entered_key = str(fields.get('api_key', payload.get('api_key', ''))).strip()
                entered_provider = str(fields.get('provider', payload.get('provider', ''))).strip()
                selected = payload.get('selected', [])
                targets: list[tuple[str, str]] = []
                if selected:
                    entries = list(config.get('api_keys_list', []) or [])
                    for row in selected:
                        rid = str(row.get('id', ''))
                        if rid.isdigit() and 0 <= int(rid) < len(entries):
                            e = entries[int(rid)]
                            k = str(e.get('key', '')).strip()
                            if k:
                                targets.append((k, str(e.get('provider', ''))))
                        elif rid == 'shared_groq':
                            from core.groq_config import get_groq_key
                            gk = get_groq_key(str(self.config_dir))
                            if gk:
                                targets.append((gk, 'groq'))
                        elif rid == 'shared_gemini':
                            gm = str(config.get('gemini_api_key', '') or os.getenv('GEMINI_API_KEY', '') or os.getenv('GOOGLE_API_KEY', '')).strip()
                            if gm:
                                targets.append((gm, 'gemini'))
                elif entered_key:
                    targets.append((entered_key, entered_provider))
                else:
                    for k in collect_api_keys(config, self.config_dir):
                        targets.append((k, ''))

                if not targets:
                    self._emit_finished(action, False, 'No API key selected, entered, or configured to verify.')
                    return

                results = [verify_api_key(k, p) for k, p in targets]
                for res in results:
                    if res.get('masked'):
                        self._verified_key_status[res['masked']] = res['status']
                self._emit_snapshot(tables={
                    'keys': self._key_rows(config),
                    'inference': self._inference_rows(),
                })
                ok_count = sum(1 for r in results if r['ok'])
                summary = ' | '.join(r['message'] for r in results[:3])
                self._emit_finished(action, ok_count > 0 and ok_count == len(results), summary)
                return

            profiles = config.get('resume_profiles', []) or []
            from core.llm_client import collect_api_keys
            from core.groq_resume_scorer import GroqResumeScorer
            from core.resume_keyword_scanner import ResumeKeywordScanner

            keys = collect_api_keys(config, self.config_dir)

            if action == 'scan_raw':
                self._emit_snapshot(tables={'scan_results': self._last_scan_results})
                self._emit_finished(action, True, f'Showing {len(self._last_scan_results)} scan result(s).')
                return
            if action == 'scan_save':
                if not self._last_scan_results:
                    self._emit_finished(action, False, 'Run a résumé scan first.')
                    return
                from core.keyword_suggestions import KeywordSuggestions
                ks = KeywordSuggestions(self.root / 'data' / 'keyword_suggestions.db')
                by_profile = {}
                for r in self._last_scan_results:
                    by_profile.setdefault(r['profile'], []).append(r['keyword'])
                for prof, kws in by_profile.items():
                    ks.save(kws, prof, 'Résumé scan', '', 'Scan suggestion; verify against the résumé')
                self._emit_finished(action, True, f'Saved {len(self._last_scan_results)} keyword suggestion(s).')
                return

            if not keys:
                msg = 'Add a Groq or Gemini API key first.'
                self._emit_snapshot(scan_meta={'state': 'Key required', 'kind': 'amber', 'detail': msg})
                self._emit_event('WARNING', msg)
                self._emit_finished(action, False, msg)
                return
            with self._lock:
                if self._closing:
                    self._emit_snapshot(scan_meta={'state': 'Cancelled', 'kind': 'amber', 'detail': 'Résumé scan cancelled before completion.'})
                    self._emit_event('INFO', f'{action} cancelled before completion.')
                    self._emit_finished(action, False, 'Résumé scan cancelled before completion.')
                    return
                self._scan_stop.clear()
            scorer = GroqResumeScorer(api_keys=keys, key_mode=str(config.get('key_rotation_mode', 'random')))
            scanner = ResumeKeywordScanner(scorer)

            if action == 'scan_selected':
                target = str(payload.get('scan_profile_id', '')).strip()
                targets = [
                    p for p in profiles
                    if not target or str(p.get('id')) == target or str(p.get('name')) == target
                ]
                if not targets:
                    msg = 'No matching résumé profile found.'
                    self._emit_snapshot(scan_meta={'state': 'No profile', 'kind': 'amber', 'detail': msg})
                    self._emit_finished(action, False, msg)
                    return
                targets = targets[:1]
            elif action == 'scan_weekly':
                targets = [p for p in profiles if p.get('enabled', True) is not False]
            else:
                targets = [p for p in profiles if p.get('enabled', True) is not False]

            if not targets:
                msg = 'Add at least one résumé profile before scanning.'
                self._emit_snapshot(scan_meta={'state': 'No profiles', 'kind': 'amber', 'detail': msg})
                self._emit_finished(action, False, msg)
                return

            start_detail = f"Starting {action.replace('_', ' ')} across {len(targets)} résumé profile(s)…"
            self._emit_snapshot(scan_meta={'state': f'Scanning 0/{len(targets)}', 'kind': 'blue', 'detail': start_detail})
            self._emit_event('INFO', start_detail)

            def _scan_cancelled() -> bool:
                with self._lock:
                    return self._closing or self._scan_stop.is_set()

            results = []
            for idx, p in enumerate(targets, 1):
                if _scan_cancelled():
                    self._emit_snapshot(scan_meta={'state': 'Cancelled', 'kind': 'amber', 'detail': 'Résumé scan cancelled before completion.'})
                    self._emit_event('INFO', f'{action} cancelled before completion.')
                    self._emit_finished(action, False, 'Résumé scan cancelled before completion.')
                    return
                pname = str(p.get('name') or f"Profile {p.get('id', idx)}")
                self._emit_snapshot(scan_meta={'state': f'Scanning {idx}/{len(targets)}', 'kind': 'blue', 'detail': f"Scanning '{pname}'…"})
                self._emit_event('INFO', f"Scanning résumé [{idx}/{len(targets)}]: {pname}")
                fp = str(p.get('file_path', '')).strip()
                if not fp or not os.path.exists(fp):
                    self._emit_event('WARNING', f"Skipped résumé '{pname}': local file not found.")
                    continue
                res = scanner.scan_resume(fp)
                if _scan_cancelled():
                    self._emit_snapshot(scan_meta={'state': 'Cancelled', 'kind': 'amber', 'detail': 'Résumé scan cancelled before completion.'})
                    self._emit_event('INFO', f'{action} cancelled before completion.')
                    self._emit_finished(action, False, 'Résumé scan cancelled before completion.')
                    return
                extracted = (res.get('unique') or []) + (res.get('general') or [])
                existing = {str(k).lower() for k in (p.get('unique_keywords') or []) + (p.get('keywords') or [])}
                added_here = 0
                for kw in extracted:
                    if str(kw).lower() not in existing:
                        results.append({'profile': pname, 'keyword': str(kw), 'reason': 'Extracted from résumé'})
                        added_here += 1
                self._emit_event('INFO', f"Scanned '{pname}': {len(extracted)} keyword(s) extracted, {added_here} new.")
            if self._scan_stop.is_set() or self._closing:
                self._emit_snapshot(scan_meta={'state': 'Cancelled', 'kind': 'amber', 'detail': 'Résumé scan cancelled before completion.'})
                self._emit_event('INFO', f'{action} cancelled before completion.')
                self._emit_finished(action, False, 'Résumé scan cancelled before completion.')
                return
            self._last_scan_results = results
            patch = {
                'tables': {
                    'scan_results': results,
                    'inference': self._inference_rows(),
                },
            }
            if action == 'scan_weekly':
                from core.keyword_suggestions import KeywordSuggestions
                ks = KeywordSuggestions(self.root / 'data' / 'keyword_suggestions.db')
                by_profile = {}
                for r in results:
                    by_profile.setdefault(r['profile'], []).append(r['keyword'])
                for prof, kws in by_profile.items():
                    ks.save(kws, prof, 'Weekly scan', '', 'Scan suggestion; verify against the résumé')
                now_ts = datetime.now().isoformat()
                self._save_config_update(lambda cfg: cfg.__setitem__('last_auto_scan_timestamp', now_ts))
                patch['fields'] = {'last_auto_scan_timestamp': now_ts}
                s_rows, s_total = ks.page(search=self._suggestions_filters[0], status=self._suggestions_filters[1], page=self._suggestions_page)
                self._suggestions_total = s_total
                patch['tables']['suggestions'] = s_rows
            done_msg = f'Scan finished: {len(results)} new keyword(s) found across {len(targets)} résumé(s).'
            patch['scan_meta'] = {'state': f'Done · {len(results)} new', 'kind': 'green', 'detail': done_msg}
            self._emit_snapshot(**patch)
            self._emit_event('CONFIRMED' if results else 'INFO', done_msg)
            self._emit_finished(action, True, done_msg)
        except Exception as exc:
            self._emit_snapshot(scan_meta={'state': 'Failed', 'kind': 'red', 'detail': f'Scanner error: {exc}'})
            self._emit_event('ERROR', f'Scanner error: {exc}')
            self._emit_finished(action, False, f'Scanner error: {exc}')

    # ── Keyword Suggestions ──────────────────────────────────────────────────

    def _handle_suggestions_action(self, action: str, payload: dict) -> None:
        from core.keyword_suggestions import KeywordSuggestions
        ks = KeywordSuggestions(self.root / 'data' / 'keyword_suggestions.db')
        try:
            if action in ('suggestions_review', 'suggestions_dismiss', 'suggestions_restore'):
                selected = payload.get('selected', [])
                ids = [r['id'] for r in selected if 'id' in r]
                if not ids:
                    self._emit_finished(action, False, 'Select suggestion row(s) first.')
                    return
                target_status = {
                    'suggestions_review': 'Reviewed',
                    'suggestions_dismiss': 'Dismissed',
                    'suggestions_restore': 'Pending',
                }[action]
                ks.mark(ids, target_status)

            fields = payload.get('fields', payload)
            query = str(fields.get('suggestions_query', '')).strip()
            raw_status = str(fields.get('suggestion_status', 'pending')).strip().lower()
            status_map = {'pending': 'Pending', 'reviewed': 'Reviewed', 'dismissed': 'Dismissed', 'all': 'All'}
            status = status_map.get(raw_status, 'Pending')
            filters = (query, status)
            with self._lock:
                if action == 'suggestions_next' and filters == self._suggestions_filters:
                    page = self._suggestions_page + 1
                elif action == 'suggestions_previous' and filters == self._suggestions_filters:
                    page = max(0, self._suggestions_page - 1)
                else:
                    page = 0
            rows, total = ks.page(search=query, status=status, page=page)
            if not rows and page > 0:
                page = 0
                rows, total = ks.page(search=query, status=status, page=0)
            with self._lock:
                self._suggestions_page = page
                self._suggestions_total = total
                self._suggestions_filters = filters
            self._emit_snapshot(tables={'suggestions': rows})
            self._emit_finished(action, True, f'Loaded {len(rows)} of {total} suggestion(s).')
        except Exception as exc:
            self._emit_finished(action, False, f'Suggestions error: {exc}')

    # ── Logs & Support Report ────────────────────────────────────────────────

    def _handle_logs_action(self, action: str, payload: dict) -> None:
        logs_dir = self.root / 'logs'
        if action == 'logs_folder':
            logs_dir.mkdir(parents=True, exist_ok=True)
            try:
                if sys.platform == 'win32':
                    os.startfile(str(logs_dir))
                elif sys.platform == 'darwin':
                    subprocess.Popen(['open', str(logs_dir)])
                else:
                    subprocess.Popen(['xdg-open', str(logs_dir)])
                self._emit_finished(action, True, 'Opened log folder.')
            except Exception as exc:
                self._emit_finished(action, False, f'Could not open log folder: {exc}')
            return
        if action == 'logs_refresh':
            if not logs_dir.is_dir():
                self._emit_finished(action, False, 'No logs directory found yet.')
                return
            files = [p for p in logs_dir.iterdir() if p.is_file() and p.name.startswith('app_')]
            if not files:
                self._emit_finished(action, False, 'No Dice log files recorded yet.')
                return
            latest = max(files, key=lambda p: p.stat().st_mtime)
            from utils.log_view import read_log_tail
            content = read_log_tail(str(latest))
            for line in content.splitlines()[-100:]:
                if line.strip():
                    self._emit_event('INFO', line)
            self._emit_finished(action, True, f'Loaded tail of {latest.name}.')
            return
        if action == 'support_report':
            from core.support_report import write_support_report
            dest = Path((payload or {}).get('destination') or (self.root / 'data' / 'career_ops_support_report.json'))
            dest.parent.mkdir(parents=True, exist_ok=True)
            write_support_report(dest, root=self.root)
            self._emit_finished(action, True, f'Saved redacted support report to {dest.name}.')

    def _handle_review_items_action(self, action: str, payload: dict) -> None:
        from core.qt_records import dice_outcomes, dice_review_items, record_review_learning, verify_review_fix
        if action == 'review_refresh':
            try:
                rows = dice_review_items(self.root)
                self._emit_snapshot(tables={'dialog_review': rows})
                self._emit_finished(action, True, f'{len(rows)} Dice item(s) need review.')
            except Exception as exc:
                self._emit_finished(action, False, f'Could not load Dice review items: {exc}')
            return

        selected = (payload or {}).get('selected', [])
        fields = (payload or {}).get('fields') if isinstance((payload or {}).get('fields'), dict) else {}
        resume_override = str(fields.get('review_resume_override') or '').strip()
        if resume_override in {'', 'Keep existing / Auto-select'}:
            resume_override = ''
        q_pattern = str(fields.get('review_question_pattern') or '').strip()
        q_answer = str(fields.get('review_answer') or '').strip()
        verified_site = bool(fields.get('review_verified'))

        if action == 'review_verify':
            if not selected:
                self._emit_finished(action, False, 'Select a held row first to verify.')
                return
            try:
                res = verify_review_fix(
                    self.root, 'dice', selected[0],
                    resume_override=resume_override,
                    question_pattern=q_pattern,
                    answer_text=q_answer,
                    verified_site=verified_site,
                )
                self._emit_snapshot(review_verify_result=res)
                self._emit_finished(action, bool(res.get('ok')), f"Verify: {res.get('pill')}")
            except Exception as exc:
                self._emit_finished(action, False, f'Verification failed: {exc}')
            return

        with self._lock:
            if self._running:
                self._emit_finished(action, False, 'Stop the active Dice run before resolving held items.')
                return

        if not selected:
            self._emit_finished(action, False, 'Select held row(s) to resolve first.')
            return
        resolution = str(payload.get('resolution') or fields.get('review_resolution') or '').strip().lower()
        if resolution not in {'retry', 'mark_applied', 'skip'}:
            self._emit_finished(action, False, 'Choose a valid resolution action.')
            return
        review_note = str(fields.get('review_note') or '').strip()
        learn_review = bool(fields.get('review_learn', True))

        config = self._read_config()
        profiles = config.get('resume_profiles', []) or []
        saved_answer_msg = ''
        if resolution in {'retry', 'mark_applied'} and q_pattern and q_answer:
            pat = q_pattern.lower()
            def ans_updater(cfg):
                ans = dict(cfg.get('application_answers', {}) or {})
                ans[pat] = q_answer
                cfg['application_answers'] = ans
            updated_cfg = self._save_config_update(ans_updater)
            try:
                from core.question_queue import QuestionQueue
                QuestionQueue(self.root / 'data' / 'dice_questions.db').resolve(pat)
            except Exception:
                pass
            self._emit_snapshot(tables={'answers': self._answer_rows(updated_cfg)})
            saved_answer_msg = f" Saved answer for '{pat}'."

        learned_names: list[str] = []
        if learn_review and resolution in {'retry', 'mark_applied'}:
            learned_names = record_review_learning(self.root, profiles, resume_override, selected)
            if learned_names:
                self._emit_snapshot(tables={'training': self._training_rows(config)})

        if resolution == 'retry':
            from core.state_store import StateStore
            state = StateStore(str(self.root / 'data' / 'bot_state.db'))
            try:
                jobs = []
                for rec in selected:
                    url = str(rec.get('job_url') or rec.get('id') or '').strip()
                    if not url:
                        raise ValueError('Selected item has no recorded job URL.')
                    outcome_cf = str(rec.get('outcome') or '').strip().lower().replace(' ', '_')
                    if outcome_cf == 'unconfirmed':
                        raise ValueError('Submission may have occurred; check Dice first and choose Mark Applied or Skip.')
                    block = state.dice_action_block(url, allow_answered_blocked=True, allow_upload_hold=True)
                    if block and outcome_cf != 'needs_review':
                        raise ValueError(block)
                    # Pre-submit needs_review items (e.g. ATS/JD hold) may be safely re-evaluated when external_action_started never began.
                    norm = url.lower().rstrip('/')
                    cp = state._conn.execute(
                        "SELECT phase FROM work_items WHERE bot='dice' AND lower(rtrim(item_key, '/'))=? ORDER BY updated DESC, rowid DESC LIMIT 1",
                        (norm,),
                    ).fetchone()
                    if cp and str(cp['phase'] or '').lower() == 'external_action_started':
                        raise ValueError('Submission already started; check Dice first and choose Mark Applied or Skip.')
                    jobs.append({'Job URL': url, 'Job Title': rec.get('title', ''), 'Company': rec.get('company', '')})
            except Exception as exc:
                self._emit_finished(action, False, str(exc))
                return
            finally:
                state.close()
            if saved_answer_msg or learned_names:
                extra = f" Learned: {', '.join(learned_names)}." if learned_names else ''
                self._emit_event('INFO', f'Applied review updates before retry.{saved_answer_msg}{extra}')
            self._start_run({}, retry_jobs=jobs)
            return

        if resolution == 'mark_applied' and not verified_site:
            self._emit_finished(action, False, 'Check Dice Applied Jobs first and tick "I verified mailbox/site" before marking Applied.')
            return

        from core.state_store import StateStore
        state = StateStore(str(self.root / 'data' / 'bot_state.db'))
        try:
            run_id = state.start_run('dice_review', {'resolution': resolution})
            for rec in selected:
                url = str(rec.get('job_url') or rec.get('id') or '').strip()
                if not url:
                    continue
                if resolution == 'mark_applied':
                    state.record_application_attempt(url, run_id, 'applied', review_note or 'Verified applied on Dice after review', '')
                    state.checkpoint('dice', url, run_id, 'confirmed', {'manual_review': 'applied', 'note': review_note})
                    state.audit('manual_review_applied', run_id, url, {'note': review_note, 'learned': learned_names})
                else:
                    state.record_application_attempt(url, run_id, 'skipped', review_note or 'Skipped after user review', '')
                    state.checkpoint('dice', url, run_id, 'confirmed', {'manual_review': 'skipped', 'note': review_note})
                    state.audit('manual_review_skip', run_id, url, {'note': review_note})
            state.end_run(run_id, 'completed')
        finally:
            state.close()

        review_rows = dice_review_items(self.root)
        outcome_rows = dice_outcomes(self.root, 'all')
        self._emit_snapshot(tables={'dialog_review': review_rows, 'outcomes': outcome_rows})
        verb = 'Marked Applied' if resolution == 'mark_applied' else 'Skipped'
        extra = f" Saved learning ({', '.join(learned_names)})." if learned_names else ''
        msg = f'{verb}: {len(selected)} item(s) updated.{saved_answer_msg}{extra}'
        self._emit_event('INFO', msg)
        self._emit_finished(action, True, msg)

    # ── Run loop & review & retry ────────────────────────────────────────────

    def _check_pause(self):
        while True:
            with self._lock:
                if self._stop_requested:
                    return 'stop'
                if self._skip_requested:
                    return 'skip'
                paused = self._paused
            if not paused:
                return False
            time.sleep(0.25)

    def _handle_review_response(self, payload: dict) -> None:
        req_id = payload.get('request_id')
        approved = payload.get('approved') is True
        with self._lock:
            pending = self._pending_review
            if not pending or req_id != pending.get('request_id'):
                raise ValueError('Stale or missing review request')
            if time.monotonic() > pending['expires_at']:
                pending['approved'] = False
                pending['event'].set()
                raise ValueError('Review request expired')
            pending['approved'] = approved
            pending['event'].set()

    def _request_submission_review(self, job_title: str, fields: list) -> bool:
        if self.bridge is None:
            return False
        req_id = uuid.uuid4().hex
        ev = threading.Event()
        details_lines = [
            f"{str(f.get('question') or 'Field')}: {str(f.get('answer') or 'Blank')}"
            for f in (fields or [])
        ]
        pending = {
            'request_id': req_id,
            'event': ev,
            'approved': False,
            'expires_at': time.monotonic() + 300.0,
        }
        with self._lock:
            if self._stop_requested:
                return False
            self._pending_review = pending
            self._status = 'needs_review'
            self._telemetry.set_status('needs_review')
            tel = self._telemetry.payload()
        self._emit_snapshot(status='needs_review', **({'run_telemetry': tel} if tel else {}))
        self.bridge.review.emit('dice', {
            'request_id': req_id,
            'title': f'Review visible Dice fields for: {job_title}',
            'message': 'These values were read from the active form. No application has been submitted yet.',
            'details': '\n'.join(details_lines) or 'No fields captured.',
        })
        try:
            while not ev.wait(0.2):
                with self._lock:
                    if self._stop_requested or time.monotonic() > pending['expires_at']:
                        return False
            return bool(pending['approved'])
        finally:
            with self._lock:
                if self._pending_review is pending:
                    self._pending_review = None
                if self._running and not self._stop_requested:
                    self._status = 'paused' if self._paused else 'running'
                    self._telemetry.set_status(self._status)
                    tel_after = self._telemetry.payload()
                    self._emit_snapshot(status=self._status, **({'run_telemetry': tel_after} if tel_after else {}))

    def _retry_selected(self, payload: dict) -> None:
        selected = payload.get('selected', [])
        if not selected:
            self._emit_finished('retry_selected', False, 'Select outcome row(s) to retry.')
            return
        from core.state_store import StateStore
        state = StateStore(str(self.root / 'data' / 'bot_state.db'))
        try:
            jobs = []
            for rec in selected:
                url = rec.get('job_url') or rec.get('url') or ''
                if not url:
                    # Resolve by attempt ID if table row only carried id
                    aid = rec.get('id')
                    if aid:
                        row = state._conn.execute(
                            'SELECT j.url, j.title, j.company FROM application_attempts a '
                            'JOIN jobs j ON j.job_key=a.job_key WHERE a.id=?',
                            (str(aid),),
                        ).fetchone()
                        if row:
                            url = row['url'] or ''
                            rec = dict(rec, title=row['title'], company=row['company'])
                if not url:
                    raise ValueError('Selected outcome has no recorded job URL.')
                block = state.dice_action_block(url, allow_answered_blocked=True, allow_upload_hold=True)
                if block:
                    raise ValueError(block)
                jobs.append({
                    'Job URL': url,
                    'Job Title': rec.get('title', ''),
                    'Company': rec.get('company', ''),
                })
        except Exception as exc:
            self._emit_finished('retry_selected', False, str(exc))
            return
        finally:
            state.close()
        self._start_run(payload.get('fields', {}), retry_jobs=jobs)

    def _retry_answered(self) -> None:
        from core.question_queue import QuestionQueue
        from core.state_store import StateStore
        affected = QuestionQueue(self.root / 'data' / 'dice_questions.db').affected_jobs()
        if not affected:
            self._emit_finished('retry_answered', False, 'No jobs are waiting on answered questions.')
            return
        state = StateStore(str(self.root / 'data' / 'bot_state.db'))
        jobs = []
        try:
            for rec in affected:
                url = rec.get('job_url')
                if not url:
                    continue
                if state.dice_action_block(url, allow_answered_blocked=True):
                    continue
                jobs.append({'Job URL': url, 'Job Title': rec.get('job_title', ''), 'Company': ''})
        finally:
            state.close()
        if not jobs:
            self._emit_finished('retry_answered', False, 'No eligible answered jobs remain to retry.')
            return
        self._start_run({}, retry_jobs=jobs)

    def _start_run(self, payload: dict, retry_jobs: list[dict] | None) -> None:
        with self._lock:
            if self._running or self._worker is not None:
                raise ValueError('Dice run already active')
            try:
                config = self._read_config()
            except Exception as exc:
                self._emit_finished('start', False, f'Could not read Dice settings: {exc}')
                return
            snapshot = deepcopy(config)
            self._merge_settings(snapshot, payload or {})
            queries = _as_list(snapshot.get('search_queries', []))
            if not retry_jobs and not queries:
                self._emit_finished('start', False, 'Enter at least one job title query before starting.')
                return
            username, password = self._resolve_credentials()
            if not username or not password:
                self._emit_finished('start', False, 'Save your Dice username and password in Settings first.')
                return
            self._running = True
            self._paused = False
            self._stop_requested = False
            self._skip_requested = False
            self._status = 'preparing'
            telemetry_id = self._telemetry.start_new_run('preparing')
            self._worker = threading.Thread(
                target=self._run_worker,
                args=(snapshot, username, password, retry_jobs, telemetry_id),
                name='Dice-run',
                daemon=True,
            )
            self._emit_snapshot(
                status='preparing',
                run_telemetry=self._telemetry.payload(telemetry_id),
                counters={'found': 0, 'applied': 0, 'review': 0, 'failed': 0, 'skipped': 0, 'remaining': None},
                progress=0,
                progress_text='Starting…',
                current_role='—',
                resume='—',
                eta='—',
            )
            try:
                self._worker.start()
            except BaseException:
                self._running = False
                self._worker = None
                self._status = 'failed'
                self._telemetry.set_status('failed', telemetry_id)
                self._emit_snapshot(status='failed', run_telemetry=self._telemetry.payload(telemetry_id))
                raise

    def _resolve_credentials(self) -> tuple[str, str]:
        if self._cred_loader is not None:
            return self._cred_loader()
        from core.credential_store import load_dice_credentials
        user, pwd = load_dice_credentials()
        if user and pwd:
            return user, pwd
        return os.getenv('DICE_USERNAME', '').strip(), os.getenv('DICE_PASSWORD', '')

    def _run_worker(self, cfg: dict, username: str, password: str, retry_jobs: list[dict] | None, telemetry_id: str | None = None) -> None:
        final_status = 'failed'
        final_msg = 'Dice run stopped or failed.'
        driver = None
        state = None
        learning_engine = None
        run_id = ''
        acquired = False
        awake = False
        lease = instance_lock('dice', self.root / 'data')
        try:
            try:
                logs_dir = self.root / 'logs'
                logs_dir.mkdir(parents=True, exist_ok=True)
                log_path = logs_dir / f'app_{datetime.now().strftime("%Y%m%d_%H%M%S")}.log'
                with self._lock:
                    self._run_log_handle = open(log_path, 'a', encoding='utf-8')
            except Exception:
                pass
            lease.__enter__()
            acquired = True
            if cfg.get('keep_screen_awake', True):
                awake = prevent_sleep()
            from core.application_outcome import classify_application_outcome, DICE_UPLOAD_HOLD
            from core.keyword_suggestions import KeywordSuggestions
            from core.learning_engine import LearningEngine
            from core.matcher import ResumeMatcher
            from core.state_store import StateStore
            from utils.workbook_io import write_frame
            import pandas as pd

            state = StateStore(str(self.root / 'data' / 'bot_state.db'))
            db_learning = self.root / 'data' / 'learning_v3.db'
            learning_engine = LearningEngine(str(db_learning))
            ks = KeywordSuggestions(self.root / 'data' / 'keyword_suggestions.db')

            if self._driver_factory is None:
                from core.main_script import get_web_driver
                driver_factory = lambda: get_web_driver(headless=bool(cfg.get('headless_mode', False)))
            else:
                driver_factory = self._driver_factory
            if self._login_fn is None:
                from core.dice_login import login_to_dice
                login_fn = login_to_dice
            else:
                login_fn = self._login_fn
            if self._fetch_fn is None:
                from core.main_script import fetch_jobs_with_requests
                fetch_fn = fetch_jobs_with_requests
            else:
                fetch_fn = self._fetch_fn
            if self._apply_fn is None:
                from core.main_script import apply_to_job_url
                apply_fn = apply_to_job_url
            else:
                apply_fn = self._apply_fn
            self._apply_dice_speed(float(cfg.get('bot_speed', 1.0)))

            with self._lock:
                if self._stop_requested:
                    final_status, final_msg = 'stopped', 'Stopped before starting browser.'
                    return
                self._status = 'running'
                self._telemetry.set_status('running', telemetry_id)
            self._emit_snapshot(status='running', run_telemetry=self._telemetry.payload(telemetry_id))
            self._emit_event('INFO', 'Launching Dice browser session…')
            driver = driver_factory()
            driver._resume_upload_log = lambda message: self._emit_event('INFO', message)
            driver._dice_fetch_log = lambda level, message: self._emit_event(level, message)
            with self._lock:
                self._driver = driver

            if not login_fn(driver, (username, password)):
                final_status, final_msg = 'failed', 'Dice login failed. Verify your credentials.'
                self._emit_event('ERROR', final_msg)
                return
            self._emit_event('INFO', 'Dice login confirmed.')

            profiles = deepcopy(cfg.get('resume_profiles', []) or [])
            resume_files = {}
            for prof in profiles:
                fp = str(prof.get('file_path', '')).strip()
                if fp and Path(fp).is_file():
                    resume_files[fp] = hashlib.sha256(Path(fp).read_bytes()).hexdigest()

            def checkpoint(job_rec: dict, phase: str) -> None:
                if phase == 'failed':
                    prev = [r for r in state.unfinished('dice') if r['item_key'] == job_rec['Job URL'] and r['run_id'] == run_id]
                    if any(r['phase'] in {'external_action_started', 'needs_review'} for r in prev):
                        phase = 'needs_review'
                state.checkpoint('dice', job_rec['Job URL'], run_id, phase,
                                 dice_checkpoint_payload(job_rec, resume_files, driver))

            def record_gap(job_title, company, profile_name, extracted_kws, matched_kws, missed_kws):
                ks.save(missed_kws, profile_name, str(job_title), str(company), 'Job description gap; not evidence of a skill')

            cycle_idx = 0
            while True:
                if cycle_idx > 0:
                    telemetry_id = self._telemetry.start_new_run('running')
                    self._emit_snapshot(status='running', run_telemetry=self._telemetry.payload(telemetry_id))
                cycle_idx += 1
                run_id = state.start_run('dice', {'queries': cfg.get('search_queries', [])})
                all_jobs = {}
                excluded_jobs = []
                skipped_keys = set()
                if retry_jobs:
                    all_jobs = {j['Job URL']: dict(j) for j in retry_jobs}
                else:
                    queries = list(cfg.get('search_queries', []) or [])
                    for q in queries:
                        if self._check_pause() == 'stop':
                            final_status, final_msg = 'stopped', 'Stopped during search.'
                            return
                        self._emit_event('INFO', f"Searching Dice for '{q}'…")
                        jobs, excluded = fetch_fn(
                            driver, q,
                            cfg.get('include_keywords', []),
                            cfg.get('exclude_keywords', []),
                            pause_check=self._check_pause,
                            emp_type=cfg.get('filter_employment_type', 'ALL'),
                            posted_date=cfg.get('filter_posted_date', 'THREE'),
                            work_setting=cfg.get('filter_work_setting', 'ALL'),
                            easy_apply=bool(cfg.get('filter_easy_apply', False)),
                            location=cfg.get('filter_location', ''),
                            radius=cfg.get('filter_radius', '30'),
                            will_sponsor=bool(cfg.get('filter_will_sponsor', False)),
                            salary_min=cfg.get('filter_salary_min', ''),
                        )
                        added_for_q = 0
                        for job in jobs:
                            raw_url = str(job.get('Job URL') or '')
                            norm_key = raw_url.strip().lower().rstrip('/') or str(job.get('Job Title') or '')
                            if norm_key and norm_key not in all_jobs:
                                all_jobs[norm_key] = job
                                added_for_q += 1
                        excluded_jobs.extend(excluded)
                        self._emit_event(
                            'INFO',
                            f"Search '{q}': {added_for_q} candidate job(s) gathered, {len(excluded)} excluded (unique total: {len(all_jobs)}).",
                        )
                        self._emit_snapshot(counters={'found': len(all_jobs)})

                if self._stop_requested:
                    final_status, final_msg = 'stopped', 'Stopped after search.'
                    return

                if excluded_jobs:
                    try:
                        write_frame(pd.DataFrame(excluded_jobs), self.root / 'excluded_jobs.xlsx')
                    except Exception as exc:
                        self._emit_event('WARNING', f'Could not write excluded_jobs.xlsx: {exc}')

                already_applied = set()
                applied_xlsx = self.root / 'applied_jobs.xlsx'
                not_applied_xlsx = self.root / 'not_applied_jobs.xlsx'
                if applied_xlsx.is_file():
                    try:
                        df_a = pd.read_excel(applied_xlsx)
                        already_applied.update(str(u).lower().rstrip('/') for u in df_a['Job URL'].dropna())
                    except Exception:
                        pass
                if not_applied_xlsx.is_file():
                    try:
                        df_n = pd.read_excel(not_applied_xlsx)
                        if 'Job URL' in df_n.columns and 'Skip Reason' in df_n.columns:
                            mask = df_n['Skip Reason'].astype(str).str.lower().apply(
                                lambda r: any(sig in r for sig in _TERMINAL_SIGNALS)
                            )
                            already_applied.update(str(u).lower().rstrip('/') for u in df_n.loc[mask, 'Job URL'].dropna())
                    except Exception:
                        pass

                jobs_to_apply = []
                for job in all_jobs.values():
                    url = str(job.get('Job URL') or '')
                    norm = url.lower().rstrip('/')
                    if norm in already_applied or state.dice_action_block(
                            url, allow_answered_blocked=bool(retry_jobs), allow_upload_hold=bool(retry_jobs)):
                        skipped_keys.add(norm or job.get('Job Title', ''))
                        continue
                    jobs_to_apply.append(job)

                limit = int(cfg.get('job_application_limit', 0) or 0)
                if limit > 0 and len(jobs_to_apply) > limit:
                    jobs_to_apply = jobs_to_apply[:limit]

                for pending in jobs_to_apply:
                    checkpoint(pending, 'pending')

                total = len(jobs_to_apply)
                self._emit_event(
                    'INFO',
                    f'Queued {total} job(s) to process ({len(skipped_keys)} skipped as already applied/blocked).',
                )
                applied_count = review_count = failed_count = 0
                consecutive_upload_holds = 0
                skipped_count = len(skipped_keys)
                outcome_rows = []
                self._telemetry.set_total(total, telemetry_id)
                self._emit_snapshot(
                    counters={
                        'found': total,
                        'applied': 0,
                        'review': 0,
                        'failed': 0,
                        'skipped': skipped_count,
                        'remaining': total,
                    },
                    progress=0,
                    progress_text=f'0 / {total}' if total else '0 jobs',
                    run_telemetry=self._telemetry.payload(telemetry_id),
                )

                sem_matcher = None
                mode = cfg.get('resume_selection_mode', 'combined')
                if cfg.get('semantic_enabled', True) and mode in {'combined', 'existing'}:
                    try:
                        from core.semantic_matcher import get_shared_semantic_matcher
                        self._emit_event('INFO', 'Preparing shared local ONNX semantic resume index…')
                        sem_matcher = get_shared_semantic_matcher(profiles)
                    except Exception as sem_exc:
                        self._emit_event('WARNING', f'Semantic matcher unavailable ({sem_exc}); continuing with document + keyword scoring.')
                        sem_matcher = None

                groq_scorer = None
                if mode == 'existing' or (cfg.get('auto_answer_questions') and (
                        cfg.get('question_groq_ambiguity') or cfg.get('allow_ai_generated_application_answers'))):
                    from core.llm_client import collect_api_keys
                    from core.groq_resume_scorer import GroqResumeScorer
                    keys = collect_api_keys(cfg, self.config_dir)
                    if keys:
                        groq_scorer = GroqResumeScorer(api_keys=keys, key_mode=str(cfg.get('key_rotation_mode', 'random')))
                matcher = ResumeMatcher(
                    profiles,
                    semantic_matcher=sem_matcher,
                    learning_engine=learning_engine,
                    groq_scorer=groq_scorer if mode == 'existing' else None,
                    gen_score_cap=float(cfg.get('gen_score_cap', 12.0)),
                    unique_score_cap=float(cfg.get('unique_score_cap', 30.0)),
                )
                matcher.resume_selection_settings = {
                    k: cfg[k] for k in (
                        'resume_selection_mode', 'ats_bank_minimum', 'ats_bank_coverage',
                        'ats_readability_minimum', 'ats_confidence_minimum',
                        'hybrid_legacy_weight', 'ats_bank_margin', 'apply_best_available_resume',
                        'fallback_to_legacy_keywords',
                        'profile_name_boost_mode', 'minimum_ats_fit', 'semantic_enabled',
                        'ats_auto_mode', 'ats_revised_parser', 'ats_semantic_weight',
                        'ats_engine_version',
                    ) if k in cfg
                }

                times = []
                for idx, job in enumerate(jobs_to_apply):
                    if self._check_pause() == 'stop':
                        final_status, final_msg = 'stopped', 'Dice run stopped by user.'
                        return
                    unit_t0 = self._telemetry.begin_unit(telemetry_id)
                    title = job.get('Job Title', 'Unknown')
                    company_name = str(job.get('Company', '') or '').strip()
                    pct = int((idx / total) * 100) if total else 0
                    self._emit_snapshot(
                        current_role=title,
                        resume='Scoring…',
                        progress=pct,
                        progress_text=f'{idx} / {total} ({pct}%)',
                    )
                    self._emit_event(
                        'INFO',
                        f"[{idx + 1}/{total}] Inspecting: {title}" + (f" ({company_name})" if company_name else ''),
                    )
                    driver._resume_selected_log = lambda profile_name, reason, job_title=title: (
                        self._emit_snapshot(resume=profile_name or '—'),
                        self._emit_event('MATCH', f"Selected résumé for {job_title}: {profile_name} ({reason})"),
                    )
                    prof_name = ''
                    submit_started = False
                    checkpoint_failed = False
                    persistence_pending = True

                    def before_submit():
                        nonlocal submit_started, checkpoint_failed
                        with self._lock:
                            if self._stop_requested or self._skip_requested:
                                raise InterruptedError('Stopped before Dice Submit.')
                            try:
                                checkpoint(job, 'external_action_started')
                            except Exception:
                                checkpoint_failed = True
                                raise
                            submit_started = True

                    try:
                        checkpoint(job, 'preparing')
                        driver._before_submit = before_submit
                        driver._review_before_submit = (
                            self._request_submission_review if cfg.get('review_before_submit') else None
                        )
                        for attempt in range(2):
                            res = apply_fn(
                                driver, job['Job URL'], profiles, job_title=title,
                                learning_engine=learning_engine, groq_scorer=groq_scorer,
                                pause_check=self._check_pause, headless_mode=bool(cfg.get('headless_mode', False)),
                                exclude_keywords=cfg.get('exclude_keywords', []), skill_gap_callback=record_gap,
                                matcher=matcher, employment_type=cfg.get('filter_employment_type', 'ALL'),
                            )
                            if checkpoint_failed:
                                raise RuntimeError('Could not checkpoint Dice Submit.')
                            applied_status, prof_name, match_reason, skip_reason, desc_text, prof_id = res
                            outcome = classify_application_outcome(applied_status, skip_reason)
                            if (attempt or submit_started or outcome.value != 'failed'
                                    or not any(reason in (skip_reason or '') for reason in _RETRYABLE_REASONS)
                                    or self._check_pause() or state.dice_action_block(job['Job URL'])):
                                break
                            state.upsert_job(job['Job URL'], 'dice', job)
                            state.record_application_attempt(job['Job URL'], run_id, 'failed', skip_reason)
                            self._emit_event('INFO', 'Retrying one transient failure before Submit.')
                        job['Application Status'] = outcome.value
                        job.update({
                            'Applied': applied_status,
                            'Resume Profile': prof_name,
                            'Match Reason': match_reason,
                            'Skip Reason': skip_reason or '',
                        })
                        if self._skip_requested:
                            with self._lock:
                                self._skip_requested = False
                        if submit_started and not applied_status and outcome.value != 'unconfirmed':
                            outcome_val = 'unconfirmed'
                            job['Skip Reason'] = 'Submission unconfirmed: verify this application in Dice before retrying.'
                        else:
                            outcome_val = outcome.value
                        job['Application Status'] = outcome_val

                        state.upsert_job(job['Job URL'], 'dice', job)
                        state.record_application_attempt(
                            job['Job URL'], run_id, outcome_val,
                            job['Skip Reason'], str(prof_id or ''),
                            export_record=dict(job),
                            export_path=self.root / ('applied_jobs.xlsx' if job['Applied'] else 'not_applied_jobs.xlsx'),
                        )
                        checkpoint(
                            job,
                            'confirmed' if outcome_val in {'applied', 'already_applied', 'skipped'}
                            else ('failed' if outcome_val == 'failed' else 'needs_review'),
                        )
                        persistence_pending = False
                        if not cfg.get('batch_excel_saves', True) and self._flush_exports(state):
                            self._emit_event('WARNING', 'Excel export pending; the outcome is already recorded.')
                        if job['Applied']:
                            applied_count += 1
                            if prof_id and learning_engine:
                                try:
                                    learning_engine.record_success(prof_id, title, desc_text, source='auto')
                                except Exception:
                                    self._emit_event('WARNING', 'Application recorded; matching history could not be updated.')
                            self._emit_event('CONFIRMED', f"Applied: {title} ({prof_name})")
                        elif outcome_val in {'blocked', 'needs_review', 'unconfirmed'}:
                            review_count += 1
                            self._emit_event('REVIEW', f"Needs review: {title} — {job['Skip Reason']}")
                        elif outcome_val in {'already_applied', 'skipped'}:
                            norm_skip = str(job.get('Job URL') or '').strip().lower().rstrip('/') or title
                            skipped_keys.add(norm_skip)
                            skipped_count = len(skipped_keys)
                            self._emit_event('INFO', f"Skipped: {title} — {job['Skip Reason']}")
                        else:
                            failed_count += 1
                            self._emit_event('ERROR', f"Failed: {title} — {job['Skip Reason']}")

                        outcome_rows.insert(0, {
                            'id': job['Job URL'],
                            'job_url': job['Job URL'],
                            'title': title,
                            'company': job.get('Company', ''),
                            'location': job.get('Location', ''),
                            'outcome': outcome_val,
                            'resume': prof_name or '—',
                            'ats_score': match_reason or '',
                        })
                        outcome_rows = outcome_rows[:100]
                    except Exception as exc:
                        if persistence_pending:
                            final_status = 'failed'
                            final_msg = 'Dice stopped because an attempt did not finish safely. Review the recorded outcome before retrying.'
                            self._emit_event('ERROR', final_msg)
                            return
                        failed_count += 1
                        self._emit_event('ERROR', f"Error applying to {title}: {exc}")

                    self._telemetry.complete_unit(job.get('Job URL') or f'job-{idx}', unit_t0, telemetry_id)
                    tel = self._telemetry.payload(telemetry_id)
                    processed_now = tel['processed'] if tel else (idx + 1)
                    remaining = max(0, total - processed_now)
                    rem_secs = tel.get('remaining_seconds') if tel else None
                    eta_str = '—'
                    if rem_secs is not None and rem_secs > 0:
                        secs = int(rem_secs)
                        eta_str = f'{secs // 60}m {secs % 60}s' if secs >= 60 else f'{secs}s'
                    done_pct = int(round(100 * processed_now / total)) if total else 100
                    self._emit_snapshot(
                        resume=prof_name or '—',
                        eta=eta_str,
                        progress=done_pct,
                        progress_text=f'{processed_now} / {total} ({done_pct}%)',
                        counters={
                            'applied': applied_count,
                            'review': review_count,
                            'failed': failed_count,
                            'skipped': skipped_count,
                            'remaining': remaining,
                        },
                        tables={'outcomes': list(outcome_rows)},
                        **({'run_telemetry': tel} if tel else {}),
                    )
                    if not submit_started and job.get('Skip Reason', '').startswith(DICE_UPLOAD_HOLD):
                        consecutive_upload_holds += 1
                        if applied_count == 0 or consecutive_upload_holds >= 2:
                            final_status = 'needs_review'
                            final_msg = 'Dice stopped before Submit. ' + job['Skip Reason'] + '. Review the file and retry the selected job.'
                            self._emit_event('REVIEW', final_msg)
                            return
                        self._emit_event(
                            'REVIEW',
                            f"{title}: isolated pre-submit hold ({job['Skip Reason']}); continuing remaining jobs.",
                        )
                    else:
                        consecutive_upload_holds = 0

                if self._stop_requested:
                    final_status = 'stopped'
                    final_msg = f'Stopped: {applied_count} applied, {review_count} review, {skipped_count} skipped, {failed_count} failed.'
                    return
                self._telemetry.set_status('completed', telemetry_id)
                tel_done = self._telemetry.payload(telemetry_id)
                self._emit_snapshot(
                    progress=100,
                    progress_text=f'{total} / {total} (100%)',
                    eta='Completed',
                    **({'run_telemetry': tel_done} if tel_done else {}),
                )
                if retry_jobs or not cfg.get('continuous_mode'):
                    final_status = 'completed'
                    final_msg = f'Completed: {applied_count} applied, {review_count} review, {skipped_count} skipped, {failed_count} failed.'
                    break
                self._emit_event('INFO', 'Continuous mode active; waiting 30s before next cycle…')
                for _ in range(60):
                    if self._stop_requested:
                        final_status, final_msg = 'stopped', 'Dice continuous run stopped.'
                        return
                    time.sleep(0.5)
        except TimeoutError:
            final_status = 'failed'
            final_msg = ('Dice operation timed out; check the recorded outcome before retrying.' if acquired
                         else 'Dice is already in use by another instance.')
            self._emit_event('ERROR', final_msg)
        except Exception as exc:
            final_status = 'failed'
            final_msg = f'Dice run error: {exc}'
            self._emit_event('ERROR', final_msg)
        finally:
            if awake:
                allow_sleep()
            if state is not None:
                try:
                    if self._flush_exports(state):
                        self._emit_event('WARNING', 'Excel export pending. Close Excel and open the outcome workbook again to retry the export.')
                    if run_id:
                        rem = [r for r in state.unfinished('dice') if r['run_id'] == run_id]
                        state.end_run(run_id, 'interrupted' if rem else 'completed')
                    state.close()
                except Exception:
                    pass
            if learning_engine is not None:
                try:
                    learning_engine.close()
                except Exception:
                    pass
            if driver is not None:
                try:
                    driver.quit()
                except Exception:
                    pass
            if acquired:
                lease.__exit__(None, None, None)
            with self._lock:
                if self._run_log_handle is not None:
                    try:
                        self._run_log_handle.close()
                    except Exception:
                        pass
                    self._run_log_handle = None
                self._driver = None
                self._running = False
                self._paused = False
                self._stop_requested = False
                self._skip_requested = False
                self._worker = None
                self._status = final_status
                self._telemetry.set_status(final_status, telemetry_id)
                final_tel = self._telemetry.payload(telemetry_id)
            self._emit_snapshot(status=final_status, **({'run_telemetry': final_tel} if final_tel else {}))
            self._emit_finished('start', final_status == 'completed', final_msg)
