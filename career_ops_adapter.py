"""Unified asynchronous adapter connecting Career-Ops PySide6 UI to Dice and Nvoids controllers."""
from __future__ import annotations

import threading
from pathlib import Path

from core.qt_dice_account import DiceAccount
from core.qt_dice_controller import DiceController
from core.qt_outreach_actions import OutreachActionsController
from core.qt_outreach_batch import DraftBatch


class CareerOpsAdapter:
    """Coordinate independent Dice and Nvoids controllers behind the Bridge signal contract."""

    def __init__(self, config_file=None):
        self.config_file = Path(config_file) if config_file else Path(__file__).resolve().parent / 'config' / 'settings.json'
        self.bridge = None
        self._lock = threading.Lock()
        self._working = False
        self._initialized = False
        self._bank_busy = set()
        self._record_busy = set()
        self._contacts_page = 0
        self._contacts_total = 0
        self._contacts_filters = None
        self._has_saved_dice_creds = False

        self._account = DiceAccount(self.config_file.resolve().parent.parent)
        self._batch = DraftBatch(self.config_file, allow_send=True, allow_autopilot=True)
        self._dice = DiceController(self.config_file)
        self._outreach = OutreachActionsController(
            self.config_file,
            batch_idle_fn=lambda: self._batch.idle(),
            batch_refresh_fn=lambda: self._batch.refresh(),
            contacts_refresh_fn=self._trigger_contacts_refresh,
        )

    def initial_theme_mode(self) -> str:
        """Read saved presentation theme preference ('dark', 'light', or 'system')."""
        import json as _json
        for candidate in (self.config_file, self.config_file.with_name('outreach_settings.json')):
            try:
                if candidate.is_file():
                    data = _json.loads(candidate.read_text(encoding='utf-8'))
                    if isinstance(data, dict):
                        mode = str(data.get('theme_mode', '')).strip().lower()
                        if mode in ('dark', 'light'):
                            return mode
            except Exception:
                pass
        return 'system'

    def save_theme_mode(self, mode: str) -> None:
        """Persist presentation-only theme preference to existing JSON settings files."""
        normalized = str(mode or 'system').strip().lower()
        if normalized not in ('dark', 'light', 'system'):
            return
        with self._lock:
            try:
                if self.config_file.is_file():
                    with self._dice._lock:
                        self._dice._save_config_update(lambda cfg: cfg.__setitem__('theme_mode', normalized))
            except Exception:
                pass
            try:
                if self._outreach.outreach_file.is_file():
                    self._outreach._save_settings_update(lambda cfg: cfg.__setitem__('theme_mode', normalized))
            except Exception:
                pass

    def bind(self, bridge):
        self.bridge = bridge
        with self._lock:
            if self._working:
                return
            self._working = True
        try:
            threading.Thread(target=self._initialize_all, name='career-ops-init', daemon=True).start()
        except BaseException:
            with self._lock:
                self._working = False
            raise

    def _initialize_all(self):
        ok = True
        msg = 'Workspace ready.'
        try:
            self._dice.bridge = self.bridge
            self._dice._load_initial_state(emit_finished=False)
            profiles = self._dice._profile_rows(self._dice._read_config())
            msg = f'Loaded {len(profiles)} saved résumé profiles.'
        except Exception:
            ok = False
            msg = 'Could not read saved résumé profiles. Check the existing Dice settings.'
        try:
            self._batch.initialize(self.bridge)
            self._outreach.initialize(self.bridge)
        except Exception:
            self.bridge.request_finished.emit('nvoids', {'ok': False,
                'message': 'Could not load Nvoids settings. Check the saved outreach configuration.'})
        # Load fast SQLite Dice outcomes and suggestions before signaling ready;
        # defer multi-MB outreach workbook parsing to a tracked background
        # thread so the UI unlocks immediately without stalling on Excel I/O.
        root = self.config_file.resolve().parent.parent
        try:
            from core.qt_dice_account import account_status_summary
            from core.qt_records import dice_outcomes
            dice_rows = dice_outcomes(root, 'all')
            acct_stat = account_status_summary(root)
            with self._lock:
                self._has_saved_dice_creds = bool(acct_stat.get('configured'))
            dice_patch = {
                'tables': {'outcomes': dice_rows},
                'account_status': acct_stat,
            }
            sug_db = root / 'data' / 'keyword_suggestions.db'
            if sug_db.is_file():
                from core.keyword_suggestions import KeywordSuggestions
                s_rows, s_total = KeywordSuggestions(sug_db).page(search='', status='Pending', page=0)
                with self._dice._lock:
                    self._dice._suggestions_page = 0
                    self._dice._suggestions_total = s_total
                    self._dice._suggestions_filters = ('', 'Pending')
                dice_patch['tables']['suggestions'] = s_rows
            self.bridge.snapshot.emit('dice', dice_patch)
        except Exception:
            pass
        contacts_async = self._has_outreach_workbook(root)
        with self._lock:
            self._contacts_page, self._contacts_filters, self._contacts_total = 0, ('', 'All', False), 0
            if contacts_async:
                self._record_busy.add('nvoids')
            self._initialized = True
            self._working = False
        if not contacts_async:
            self.bridge.snapshot.emit('nvoids', {'tables': {'contacts': []}})
        else:
            try:
                threading.Thread(
                    target=self._records,
                    args=('nvoids', 'contacts_refresh', {
                        'contacts_query': '',
                        'email_status_filter': 'All',
                        'phone_filter': 'All Jobs',
                        'outcome_filter': 'all',
                    }),
                    name='nvoids-initial-contacts',
                    daemon=True,
                ).start()
            except BaseException:
                with self._lock:
                    self._record_busy.discard('nvoids')
                raise
        self.bridge.snapshot.emit('dice', {})
        self.bridge.snapshot.emit('nvoids', {})
        self.bridge.request_finished.emit('dice', {'action': 'profiles_refresh', 'ok': ok, 'message': msg})

    @staticmethod
    def _has_outreach_workbook(root: Path) -> bool:
        try:
            import json as _json
            settings_file = root / 'config' / 'outreach_settings.json'
            config = _json.loads(settings_file.read_text(encoding='utf-8')) if settings_file.exists() else {}
            excel_path = root / Path(config.get('outreach_excel_path', 'data/outreach_jobs.xlsx'))
            return excel_path.is_file()
        except Exception:
            return False

    def _trigger_contacts_refresh(self):
        try:
            if 'contacts_refresh' in self.capabilities('nvoids'):
                with self._lock:
                    search, status, calling = self._contacts_filters or ('', 'All', False)
                self.request('nvoids', 'contacts_refresh', {
                    'contacts_query': search, 'email_status_filter': status,
                    'phone_filter': 'Needs Calling' if calling else 'All Jobs',
                })
        except Exception:
            pass

    def capabilities(self, bot):
        with self._lock:
            initialized = self._initialized
            bank_busy = bot in self._bank_busy
            record_busy = bot in self._record_busy
            contacts_page = self._contacts_page
            contacts_total = self._contacts_total

        if not initialized:
            return set()

        if bot == 'dice':
            actions = set(self._dice.capabilities())
            if self._account.idle():
                actions.update({'test_login', 'save_credentials'})
                if self._has_saved_dice_creds or self._account._saved_ok:
                    actions.add('test_saved_login')
            if not bank_busy:
                actions.update({'bank_compare', 'bank_check'})
            if not record_busy:
                actions.add('outcomes_refresh')
            return actions

        if bot == 'nvoids':
            actions = set(self._batch.capabilities()) | set(self._outreach.capabilities())
            if not self._outreach.mail_session_idle():
                actions.difference_update({'collect', 'draft', 'autopilot'})
            if not bank_busy:
                actions.update({'bank_compare', 'bank_check'})
            if not record_busy:
                actions.add('contacts_refresh')
                if contacts_page > 0:
                    actions.add('contacts_previous')
                if (contacts_page + 1) * 50 < contacts_total:
                    actions.add('contacts_next')
            return actions

        return set()

    def request(self, bot, action, payload):
        if not isinstance(payload, dict) or action not in self.capabilities(bot):
            raise ValueError('Action is not available.')

        if bot == 'dice' and action in ('test_login', 'save_credentials', 'test_saved_login'):
            self._account.request(self.bridge, action, payload)
        elif action in ('bank_check', 'bank_compare'):
            fields = payload.get('fields', {})
            if not isinstance(fields, dict):
                raise ValueError('Invalid comparison input')
            title, jd = fields.get('job_title', ''), fields.get('jd', '')
            if not isinstance(title, str) or not isinstance(jd, str) or (action == 'bank_compare' and not jd.strip()):
                raise ValueError('A job description is required')
            with self._lock:
                if bot in self._bank_busy:
                    raise ValueError('Comparison already in progress')
                self._bank_busy.add(bot)
            try:
                threading.Thread(
                    target=self._bank_work, args=(bot, action, title, jd),
                    name=f'{bot}-bank-review', daemon=True,
                ).start()
            except BaseException:
                with self._lock:
                    self._bank_busy.discard(bot)
                raise
        elif action in ('outcomes_refresh', 'contacts_refresh', 'contacts_previous', 'contacts_next'):
            fields = {
                k: str(payload.get(k, default))
                for k, default in (
                    ('contacts_query', ''),
                    ('email_status_filter', 'All'),
                    ('phone_filter', 'All Jobs'),
                    ('outcome_filter', 'all'),
                )
            }
            with self._lock:
                if bot in self._record_busy:
                    raise ValueError('Refresh already running')
                self._record_busy.add(bot)
            try:
                threading.Thread(
                    target=self._records, args=(bot, action, fields),
                    name=f'{bot}-history', daemon=True,
                ).start()
            except BaseException:
                with self._lock:
                    self._record_busy.discard(bot)
                raise
        elif bot == 'dice':
            self._dice.request(action, payload)
        elif bot == 'nvoids':
            if action in ('collect', 'draft', 'autopilot', 'pause', 'resume', 'skip', 'stop'):
                self._batch.request(action, payload)
            else:
                self._outreach.request(action, payload)

    def request_shutdown(self, wait_timeout: float = 1.5) -> bool:
        """Request cooperative stop of non-critical background scanner tasks before closing."""
        import time as _time
        self._dice.cancel_background_tasks()
        if self.can_close():
            return True
        with self._lock:
            primary_busy = (
                bool(self._bank_busy)
                or bool(self._record_busy)
                or not self._batch.idle()
                or not self._account.idle()
                or not self._outreach.idle()
                or bool(self._dice._running)
                or self._dice._pending_review is not None
            )
        if primary_busy or wait_timeout <= 0:
            return self.can_close()
        deadline = _time.monotonic() + float(wait_timeout)
        while _time.monotonic() < deadline:
            if self.can_close():
                return True
            _time.sleep(0.02)
        return self.can_close()

    def can_close(self):
        idle = (
            self._batch.idle()
            and self._account.idle()
            and self._dice.idle()
            and self._outreach.idle()
        )
        with self._lock:
            return not self._working and not self._bank_busy and not self._record_busy and idle

    def _records(self, bot, action, fields):
        root = self.config_file.resolve().parent.parent
        patch = {}
        try:
            from core.qt_records import dice_outcomes, outreach_contacts
            if bot == 'dice':
                rows = dice_outcomes(root, fields['outcome_filter'])
                patch = {'tables': {'outcomes': rows}}
                message = f'{len(rows)} most recent matching application attempts loaded (limit 100).'
            else:
                filters = fields['contacts_query'], fields['email_status_filter'], fields['phone_filter'] == 'Needs Calling'
                with self._lock:
                    cur_page = self._contacts_page
                    cur_filters = self._contacts_filters
                page = (
                    0 if filters != cur_filters or action == 'contacts_refresh'
                    else max(0, cur_page + (1 if action == 'contacts_next' else -1))
                )
                rows, total = outreach_contacts(root, filters, page)
                if not rows and page:
                    page = 0
                    rows, total = outreach_contacts(root, filters, page)
                with self._lock:
                    self._contacts_page, self._contacts_filters, self._contacts_total = page, filters, total
                patch = {'tables': {'contacts': rows}, 'contacts_meta': {'page': page, 'total': total, 'showing': len(rows)}}
                if action == 'contacts_refresh':
                    try:
                        from core.qt_records import outreach_summary_counts
                        counts = outreach_summary_counts(root)
                        patch['outreach_summary_counts'] = counts
                        if page == 0 and filters == ('', 'All', False):
                            patch['counters'] = counts
                            patch['counter_scope'] = 'saved'
                    except Exception:
                        patch['outreach_summary_counts'] = {}
                message = f'Page {page + 1}: {len(rows)} of {total} matching contacts.'
            ok = True
        except Exception:
            message, ok = 'Could not read the saved records. Check the local file and try again.', False
        with self._lock:
            self._record_busy.discard(bot)
        if self.bridge is not None:
            self.bridge.snapshot.emit(bot, patch)
            self.bridge.request_finished.emit(bot, {'action': action, 'ok': ok, 'message': message})

    def _bank_work(self, bot, action, title, jd):
        try:
            from core.qt_resume_comparison import compare_saved_bank
            rows, message = compare_saved_bank(self.config_file, bot, title, jd, action == 'bank_check')
            ok = True
        except Exception:
            rows, message, ok = [], 'Bank review failed. Verify the saved settings and registered files.', False
        with self._lock:
            self._bank_busy.discard(bot)
        patch = {'tables': {'dialog_bank': rows}}
        if action == 'bank_compare':
            patch['bank_input'] = (title, jd)
        if self.bridge is not None:
            self.bridge.snapshot.emit(bot, patch)
            self.bridge.request_finished.emit(bot, {'action': action, 'message': message, 'ok': ok})
