"""Dice workspace UI builders for Career-Ops (owned Dice Preferences Center & pages).

Isolates Dice page layout and interactive UI refinements from shared/Nvoids code
in career_ops_ui.py while preserving all WorkspacePage field, table, action, and
telemetry contracts.
"""
from __future__ import annotations

import os
from pathlib import Path
from PySide6.QtCore import Qt, QEvent, QObject, QPoint, QRect, QSize, QSortFilterProxyModel, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QTextCursor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QStyle,
    QStyleOptionViewItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from core.approved_ui_shared import (
    Records as _ApprovedRecords,
    StatusDelegate as _ApprovedStatusDelegate,
    basename as _approved_basename,
    text as _approved_text,
)

# Settings fields owned by the Dice Preferences Center Save/Discard workflow.
DICE_SETTINGS_KEYS: tuple[str, ...] = (
    'headless_mode', 'keep_screen_awake', 'batch_excel_saves', 'continuous_mode',
    'job_application_limit', 'bot_speed',
    'resume_selection_mode', 'ats_bank_minimum', 'ats_bank_coverage',
    'ats_readability_minimum', 'ats_confidence_minimum', 'hybrid_legacy_weight',
    'ats_bank_margin', 'apply_best_available_resume', 'fallback_to_legacy_keywords',
    'semantic_enabled', 'profile_name_boost_mode', 'minimum_ats_fit',
    'gen_score_cap', 'unique_score_cap',
    'review_before_submit', 'auto_answer_questions', 'question_matching_enabled',
    'question_groq_ambiguity', 'allow_ai_generated_application_answers',
    'key_rotation_mode', 'auto_scan_enabled',
)

DICE_SETTINGS_CATEGORIES: dict[str, tuple[str, ...]] = {
    'Account & connection': (),
    'Browser behavior': ('headless_mode', 'keep_screen_awake', 'batch_excel_saves', 'continuous_mode'),
    'Automation & limits': ('job_application_limit', 'bot_speed'),
    'Résumé selection & matching': (
        'resume_selection_mode', 'ats_bank_minimum', 'ats_bank_coverage',
        'ats_readability_minimum', 'ats_confidence_minimum', 'hybrid_legacy_weight',
        'ats_bank_margin', 'apply_best_available_resume', 'fallback_to_legacy_keywords',
        'semantic_enabled', 'profile_name_boost_mode', 'minimum_ats_fit',
        'gen_score_cap', 'unique_score_cap',
    ),
    'Application safety & questions': (
        'review_before_submit', 'auto_answer_questions', 'question_matching_enabled',
        'question_groq_ambiguity', 'allow_ai_generated_application_answers',
    ),
    'Advanced settings & maintenance': ('key_rotation_mode', 'auto_scan_enabled'),
}

DICE_SETTINGS_DEFAULTS: dict[str, object] = {
    'headless_mode': False,
    'keep_screen_awake': True,
    'batch_excel_saves': True,
    'continuous_mode': False,
    'job_application_limit': 0,
    'bot_speed': 1.0,
    'resume_selection_mode': 'combined',
    'ats_bank_minimum': 60.0,
    'ats_bank_coverage': 80.0,
    'ats_readability_minimum': 55.0,
    'ats_confidence_minimum': 60.0,
    'hybrid_legacy_weight': 20.0,
    'ats_bank_margin': 3.0,
    'apply_best_available_resume': False,
    'fallback_to_legacy_keywords': True,
    'semantic_enabled': True,
    'profile_name_boost_mode': 'off',
    'minimum_ats_fit': 25.0,
    'gen_score_cap': 12.0,
    'unique_score_cap': 30.0,
    'review_before_submit': True,
    'auto_answer_questions': False,
    'question_matching_enabled': True,
    'question_groq_ambiguity': True,
    'allow_ai_generated_application_answers': False,
    'key_rotation_mode': 'random',
    'auto_scan_enabled': True,
}


def _ui():
    import career_ops_ui as ui
    return ui


def _divider(theme: dict) -> QFrame:
    line = QFrame()
    line.setFixedHeight(1)
    line.setStyleSheet(f'background:{theme["line"]};border:0;')
    return line


def _build_control(page, key: str, typ: str = 'text', choices=None, *, suffix: str = ''):
    """Create a compact control registered in page.fields[key] with dirty tracking."""
    if typ == 'bool':
        w = QCheckBox('Enabled')
        w.setCursor(Qt.CursorShape.PointingHandCursor)
        w.toggled.connect(lambda *_, k=key: page._set_dirty(k))
    elif typ == 'choice':
        w = QComboBox()
        w.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        w.setMinimumContentsLength(14)
        w.setMinimumWidth(195)
        w.setMaximumWidth(295)
        for option in choices or []:
            a, b = option if isinstance(option, tuple) else (option, option)
            w.addItem(a, b)
        w.currentIndexChanged.connect(lambda *_, k=key: page._set_dirty(k))
    elif typ in ('int', 'percent', 'float'):
        w = QSpinBox() if typ == 'int' else QDoubleSpinBox()
        w.setRange(0, 100 if typ == 'percent' else 1000000)
        w.setMinimumWidth(115)
        w.setMaximumWidth(155)
        if typ != 'int':
            w.setDecimals(1)
        if suffix or typ == 'percent':
            w.setSuffix(suffix or '%')
        w.valueChanged.connect(lambda *_, k=key: page._set_dirty(k))
    else:
        w = QLineEdit()
        w.setMinimumWidth(190)
        w.setMaximumWidth(280)
        if typ == 'secret':
            w.setEchoMode(QLineEdit.EchoMode.Password)
        w.textChanged.connect(lambda *_, k=key: page._set_dirty(k))
    page.fields[key] = w
    return w


def _add_pref_row(
    page,
    parent_layout: QVBoxLayout,
    key: str,
    title: str,
    desc: str,
    typ: str = 'text',
    choices=None,
    *,
    suffix: str = '',
    divider: bool = True,
):
    """Add a compact left-label / right-control preference row."""
    ui = _ui()
    row_w = QWidget()
    row_l = QHBoxLayout(row_w)
    row_l.setContentsMargins(0, 6, 0, 6)
    row_l.setSpacing(14)

    left_w, left_l = ui.box(True, 2)
    lbl = ui.txt(title)
    lbl.setStyleSheet(f'font-weight:600;color:{page.t["text"]};')
    lbl.setWordWrap(True)
    left_l.addWidget(lbl)
    if desc:
        d = ui.txt(desc, 'hint')
        d.setWordWrap(True)
        left_l.addWidget(d)
    row_l.addWidget(left_w, 1)

    ctrl = _build_control(page, key, typ, choices, suffix=suffix)
    row_l.addWidget(ctrl, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    parent_layout.addWidget(row_w)
    if divider:
        parent_layout.addWidget(_divider(page.t))
    return row_w, ctrl


def _build_subtabs(page, parent_layout: QVBoxLayout, specs: list[tuple[str, str]]):
    """Create a horizontal switch strip paired with a QStackedWidget."""
    ui = _ui()
    bar, bar_l = ui.box(False, 8)
    stack = QStackedWidget()
    buttons = []

    def activate(idx: int):
        stack.setCurrentIndex(idx)
        for i, b in enumerate(buttons):
            b.setChecked(i == idx)

    for i, (label, ic) in enumerate(specs):
        b = QPushButton(label.replace('&', '&&'))
        b.setObjectName('switch')
        b.setCheckable(True)
        b.setChecked(i == 0)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        b.setIcon(ui.icon(ic, page.t['text'], 16, page.t['disabled']))
        b.setIconSize(QSize(16, 16))
        b.clicked.connect(lambda _=False, idx=i: activate(idx))
        bar_l.addWidget(b)
        buttons.append(b)
    bar_l.addStretch(1)
    parent_layout.addWidget(bar)
    parent_layout.addWidget(stack, 1)
    return stack, buttons, activate


# ── Page 1: Apply Jobs ───────────────────────────────────────────────────────


def build_dice_apply_jobs(page) -> None:
    """Build the Dice Apply Jobs dashboard preserving Champagne Gold telemetry & controls."""
    ui = _ui()
    startb = page.btn('Start Applying', 'start', 'play', 'primary')
    startb.setMinimumHeight(44)
    startb.setMinimumWidth(148)
    page.run_buttons['start'] = startb

    hero, hero_l = ui.box(False, 14)
    page.adaptive_layouts.append(hero_l)
    hero_left, hero_left_l = ui.box(True, 10)
    hero_l.addWidget(hero_left, 1)
    page.body.addWidget(hero)
    page.heading(
        'Dice — Apply Jobs',
        'Configure your search, automate applications and monitor results in real time.',
        'cube',
        [startb],
        target=hero_left_l,
    )
    page.metrics_row(
        [
            ('found', 'Processed', 'layers', 'accent'),
            ('applied', 'Applied', 'check', 'green'),
            ('failed', 'Failed', 'x', 'red'),
            ('skipped', 'Skipped', 'skip', 'amber'),
            ('remaining', 'Remaining', 'clock', 'neutral'),
        ],
        target=hero_left_l,
    )
    page.dock = ui.ProgressDock(page)
    hero_l.addWidget(page.dock, 0, Qt.AlignmentFlag.AlignVCenter)

    page.state_label = ui.txt('Offline' if not page.app.preview else 'Ready')
    top, tl = ui.box(False, 14)
    page.adaptive_layouts.append(tl)
    left, ll = page.panel('Search & Filters', 'filter')
    right, rl = page.panel('Run Controls', 'play', [page.state_label])
    tl.addWidget(left, 55)
    page.body.addWidget(top)

    ll.addWidget(page.field('search_queries', 'Job titles / queries', 'chips'))
    page.form(ll, [('include_keywords', 'Include keywords', 'text'), ('exclude_keywords', 'Exclude keywords', 'text')])
    page.form(
        ll,
        [
            ('filter_employment_type', 'Employment', 'choice', ui.EMP),
            ('filter_posted_date', 'Posted date', 'choice', ui.DATES),
            ('filter_work_setting', 'Work setting', 'choice', ui.WORK),
        ],
        3,
    )
    page.form(
        ll,
        [
            ('filter_location', 'Location', 'text'),
            ('filter_radius', 'Radius (miles)', 'choice', ['10', '20', '30', '50', '75', '100']),
            ('filter_salary_min', 'Minimum salary', 'text'),
        ],
        3,
    )
    page.row(
        ll,
        page.field('filter_easy_apply', 'Easy Apply only', 'bool'),
        page.field('filter_will_sponsor', 'Will sponsor visa', 'bool'),
        page.btn('Save Search', 'save_search', 'save', 'primary'),
    )

    page.current = ui.txt('—')
    page.resume = ui.txt('—')
    page.eta = ui.txt('—')
    page.metrics['review'] = ui.txt('—')
    page.metrics['review'].setStyleSheet(f'color:{page.t["amber"]};font-weight:600;')
    for k, v in (
        ('Current role', page.current),
        ('Selected résumé', page.resume),
        ('Estimated time', page.eta),
        ('Needs review', page.metrics['review']),
    ):
        w, l = ui.box(False, 8)
        a = ui.txt(k, 'muted')
        a.setMinimumWidth(140)
        l.addWidget(a)
        v.setWordWrap(True)
        l.addWidget(v, 1)
        rl.addWidget(w)

    page._hydrating = True
    try:
        page.form(
            rl,
            [
                (
                    'bot_speed',
                    'Bot speed',
                    'choice',
                    [(f'{n}× {label}', n) for n, label in ((0.5, 'Relaxed'), (1.0, 'Normal'), (1.5, 'Moderate'), (2.0, 'Fast'), (3.0, 'Turbo'))],
                ),
                ('opacity_percent', 'Opacity (%)', 'percent'),
            ],
        )
        page.fields['opacity_percent'].setMinimum(10)
        page.fields['opacity_percent'].setValue(100)
    finally:
        page._hydrating = False

    page.progress = QProgressBar()
    page.progress.setRange(0, 100)
    page.progress.setValue(0)
    page.progress.setTextVisible(False)
    page.progress.setFixedHeight(9)
    page.progress_text = ui.txt('—', 'muted')
    pw, pl = ui.box(False, 12)
    pl.addWidget(page.progress, 1)
    pl.addWidget(page.progress_text)
    rl.addWidget(pw)

    page.form(
        rl,
        [
            ('continuous_mode', 'Continuous mode', 'bool'),
            ('always_on_top', 'Always on top', 'bool'),
            ('transparent_mode', 'Transparent mode', 'bool'),
            ('keep_screen_awake', 'Keep screen awake', 'bool'),
        ],
    )
    ll.addStretch()
    rl.addStretch()
    page.fields['always_on_top'].toggled.connect(lambda v: page.app.apply_window_preferences(always_on_top=v))
    page.fields['transparent_mode'].toggled.connect(lambda v: page.app.apply_window_preferences(transparent_mode=v))
    page.fields['opacity_percent'].valueChanged.connect(lambda v: page.app.apply_window_preferences(opacity_percent=v))

    lower, lo = ui.box(False, 14)
    page.adaptive_layouts.append(lo)
    r = ui.Records(ui.DICE_COLS, page.t, False)
    page.tables['outcomes'] = r
    r.setMinimumHeight(145)
    r.search.setMaximumWidth(200)
    r.search.setPlaceholderText('Search jobs…')
    more = page.btn('…', local=lambda: page.show_job_menu(more, r))
    more.setFixedWidth(40)
    more.setToolTip('Open full Job Outcomes, export Excel workbooks, or retry selected')
    jobs, jl = page.panel('Jobs', 'database', [r.search, more])
    jl.addWidget(r, 1)

    page.live_badge = ui.txt('Idle', 'muted')
    logs, lg = page.panel(
        'Live Activity',
        'pulse',
        [page.live_badge, page.btn('View Full Logs', local=lambda: page.app.navigate('dice', 'Logs'))],
    )
    page.log(lg)
    tl.addWidget(logs, 45)
    lo.addWidget(jobs, 55)

    summary, sl = page.panel('Run Summary', 'chart')
    page.summary_label = ui.txt('Progress unavailable', 'muted')
    sl.addWidget(page.summary_label)
    page.summary_bar = QProgressBar()
    page.summary_bar.setRange(0, 100)
    page.summary_bar.setTextVisible(False)
    page.summary_bar.setFixedHeight(11)
    sl.addWidget(page.summary_bar)

    page.summary_details = {}
    metric_strip, ms = ui.box(False, 8)
    for key, label, color in (
        ('applied', 'Applied', 'green'),
        ('failed', 'Failed', 'red'),
        ('skipped', 'Skipped', 'amber'),
        ('review', 'Review', 'amber'),
        ('remaining', 'Remaining', 'text'),
    ):
        cell, cl = ui.box(True, 3)
        cl.addWidget(ui.txt(label, 'muted'))
        value = ui.txt('—')
        fg = page.t.get('metricpurple' if color == 'accent' else color, page.t['text'])
        value.setStyleSheet(f'color:{fg};font-weight:700;font-size:17px;')
        cl.addWidget(value)
        ms.addWidget(cell, 1)
        page.summary_details[key] = value
    sl.addWidget(metric_strip)

    page.summary_job = ui.txt('Current role: —', 'muted')
    page.summary_job.setWordWrap(True)
    page.summary_resume = ui.txt('Selected résumé: —', 'muted')
    page.summary_resume.setWordWrap(True)
    page.summary_guard = ui.txt('', 'hint')
    page.summary_guard.setWordWrap(True)
    sl.addWidget(page.summary_job)
    sl.addWidget(page.summary_resume)
    sl.addWidget(page.summary_guard)

    pref = page.btn('Run controls & speed', ic='settings', local=lambda: right.setVisible(not right.isVisible()))
    rev_btn = page.btn('Review held items…', ic='alert', local=lambda: page.dialog('review'))
    cfg_btn = page.btn('Preferences…', local=lambda: page.app.navigate('dice', 'Settings'))
    page.row(sl, pref, rev_btn, cfg_btn)
    sl.addStretch()

    lo.addWidget(summary, 45)
    page.body.addWidget(lower, 1)
    page.body.addWidget(right)
    right.hide()

    def _sync_guard(_patch=None):
        f = page.app.state['dice'].get('fields', {})
        b = 'Headless browser' if f.get('headless_mode') else 'Visible Chrome'
        g = 'Review before submit ON' if f.get('review_before_submit') else 'Direct submit (unreviewed)'
        lim = f.get('job_application_limit', 0)
        ls = 'unlimited' if not lim else f'limit {lim}'
        mode = str(f.get('resume_selection_mode') or 'combined')
        page.summary_guard.setText(f'Safeguards: {b}  ·  {g}  ·  Mode {mode}  ·  Run {ls}')

    page._handlers['guard'] = _sync_guard
    _sync_guard()
    page.set_run_state('offline' if not page.app.preview else 'ready')


# ── Page 2: Settings (Professional Preferences Center) ───────────────────────


def build_dice_settings(page) -> None:
    """Build Dice Settings as a clean Preferences Center with category rail and Save/Discard."""
    ui = _ui()

    # Keep track of active category across theme switches cleanly.
    if not hasattr(page.app, '_dice_settings_cat'):
        page.app._dice_settings_cat = 0

    center = QSplitter(Qt.Orientation.Horizontal)
    center.setChildrenCollapsible(False)

    # Left category rail
    rail, rail_l = page.panel('Categories', 'settings')
    rail.setMinimumWidth(305)
    cat_buttons: list[tuple[str, QPushButton]] = []
    cat_stack = QStackedWidget()
    cat_stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)

    def _refresh_stack_height():
        idx = cat_stack.currentIndex()
        w = cat_stack.widget(idx)
        if w is not None:
            cat_stack.setMaximumHeight(max(210, w.sizeHint().height() + 14))
            cat_stack.updateGeometry()

    def select_category(idx: int):
        idx = max(0, min(len(cat_buttons) - 1, idx))
        page.app._dice_settings_cat = idx
        cat_stack.setCurrentIndex(idx)
        for i, (_, btn) in enumerate(cat_buttons):
            btn.setChecked(i == idx)
        for i in range(cat_stack.count()):
            sp = QSizePolicy.Policy.Maximum if i == idx else QSizePolicy.Policy.Ignored
            cat_stack.widget(i).setSizePolicy(QSizePolicy.Policy.Expanding, sp)
        _refresh_stack_height()

    cat_specs = [
        ('Account & connection', 'shield', 'Credentials vault status and live Dice sign-in checks'),
        ('Browser behavior', 'settings', 'Chrome visibility, sleep prevention, exports, and cycling'),
        ('Automation & limits', 'clock', 'Per-run application limits and form pacing speed'),
        ('Résumé selection & matching', 'layers', 'Mode-aware ATS evidence gates, semantic, and keyword caps'),
        ('Application safety & questions', 'check', 'Pre-submit verification, auto-answer policy, and explicit answers'),
        ('Advanced settings & maintenance', 'spark', 'AI key rotation, weekly scan schedule, support report, and reset'),
    ]

    for i, (cat_name, ic, _desc) in enumerate(cat_specs):
        b = QPushButton(cat_name.replace('&', '&&'))
        b.setObjectName('nav')
        b.setCheckable(True)
        b.setChecked(i == page.app._dice_settings_cat)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setIcon(ui.icon(ic, page.t['text'], 17, page.t['disabled']))
        b.setIconSize(QSize(17, 17))
        b.clicked.connect(lambda _=False, idx=i: select_category(idx))
        rail_l.addWidget(b)
        cat_buttons.append((cat_name, b))
    rail_l.addStretch(1)

    right_col, right_l = ui.box(True, 10)
    right_l.addWidget(cat_stack)

    def _category_pane(cat_title: str, cat_desc: str, ic: str, tools=None):
        pane, pl = page.panel(cat_title, ic, tools)
        sub = ui.txt(cat_desc, 'hint')
        sub.setWordWrap(True)
        pl.addWidget(sub)
        pl.addWidget(_divider(page.t))
        return pane, pl

    # ── Category 0: Account & connection ──
    acct_pill = ui.pill_label('Checking vault…', 'neutral', page.t)
    conn_pill = ui.pill_label('Unverified', 'neutral', page.t)
    p0, p0_l = _category_pane(
        'Account & connection',
        'Credentials live in your OS credential vault. Passwords are never pre-filled into editable fields.',
        'shield',
        [acct_pill, conn_pill],
    )
    acct_summary = ui.txt('Checking saved Dice account status…', 'fieldlabel')
    acct_summary.setWordWrap(True)
    p0_l.addWidget(acct_summary)

    toggle_cred_btn = page.btn('Update credentials…', ic='key')
    p0_l.addWidget(_divider(page.t))
    page.row(
        p0_l,
        page.btn('Test saved login', 'test_saved_login', 'check'),
        toggle_cred_btn,
    )

    cred_editor = QFrame()
    cred_editor.setObjectName('metricCard')
    cred_l = ui.layout_for(cred_editor, True, (12, 10, 12, 10), 8)
    cred_hint = ui.txt(
        'Enter your Dice email and password below to verify a new login or replace what is saved in your OS vault.',
        'hint',
    )
    cred_hint.setWordWrap(True)
    cred_l.addWidget(cred_hint)
    page.form(
        cred_l,
        [
            ('username', 'Dice username / email', 'text', None, 'Used only when testing manual entry or replacing saved credentials.'),
            ('password', 'New or current password', 'secret', None, 'Stored only in OS vault when you click Save credentials.'),
        ],
    )
    cancel_cred_btn = page.btn('Hide editor', ic='x')
    page.row(
        cred_l,
        page.btn('Test entered login', 'test_login', 'check'),
        page.btn('Save credentials', 'save_credentials', 'save', 'primary'),
        cancel_cred_btn,
    )
    cred_editor.hide()
    p0_l.addWidget(cred_editor)
    p0_l.addStretch(1)

    def _set_cred_visible(visible: bool):
        cred_editor.setVisible(visible)
        toggle_cred_btn.setText('Hide credential editor' if visible else 'Update credentials…')
        if not visible:
            page.fields['username'].clear()
            page.fields['password'].clear()
        select_category(page.app._dice_settings_cat)

    toggle_cred_btn.clicked.connect(lambda: _set_cred_visible(not cred_editor.isVisible()))
    cancel_cred_btn.clicked.connect(lambda: _set_cred_visible(False))
    page._collapse_cred_editor = lambda: _set_cred_visible(False)

    def sync_account(_patch=None):
        st = page.app.state['dice'].get('account_status', {})
        if page.app.preview:
            ui.set_pill_style(acct_pill, 'Preview mode', 'neutral', page.t)
            ui.set_pill_style(conn_pill, 'Disabled in preview', 'neutral', page.t)
            page.fields['username'].setPlaceholderText('fixture.user@example.invalid')
            page.fields['password'].setPlaceholderText('••••••••••••')
            acct_summary.setText('Active fixture account: fixture.user@example.invalid · Password: •••••••••••• (Preview only)')
            return
        if not st:
            ui.set_pill_style(acct_pill, 'Checking vault…', 'neutral', page.t)
            return
        if st.get('configured'):
            lbl = st.get('account_label') or 'Stored account'
            vault = st.get('vault') or 'OS vault'
            ui.set_pill_style(acct_pill, f'Configured · {lbl} ({vault})', 'green', page.t)
            page.fields['username'].setPlaceholderText(f'{lbl}  (saved in {vault})')
            page.fields['password'].setPlaceholderText(f'••••••••••••  (saved in {vault})')
            acct_summary.setText(
                f'Active saved credentials: Username {lbl} · Password •••••••••••• ({vault}). '
                'Click Test saved login to verify, or click Update credentials… only to replace.'
            )
        else:
            ui.set_pill_style(acct_pill, 'Not configured', 'amber', page.t)
            page.fields['username'].setPlaceholderText('Enter Dice username / email')
            page.fields['password'].setPlaceholderText('Enter Dice password')
            acct_summary.setText(
                'No Dice login saved in your OS credential vault yet. '
                'Click Update credentials… to enter and save your account.'
            )
        cs = str(st.get('connection_state') or 'Unverified')
        ck = 'green' if cs == 'Connected' else ('red' if 'required' in cs.lower() else ('blue' if 'Configured' in cs else 'neutral'))
        ui.set_pill_style(conn_pill, cs, ck, page.t)

    page._handlers['account'] = sync_account
    cat_stack.addWidget(p0)

    # ── Category 1: Browser behavior ──
    p1, p1_l = _category_pane(
        'Browser behavior',
        'Control how Selenium Chrome launches, power management, Excel export timing, and continuous runs.',
        'settings',
    )
    _add_pref_row(page, p1_l, 'headless_mode', 'Headless browser mode', 'Hide the Chrome window during runs. Keep off when monitoring visual Easy Apply steps.', 'bool')
    _add_pref_row(page, p1_l, 'keep_screen_awake', 'Keep screen awake during runs', 'Prevent the computer from sleeping while an automation cycle is active.', 'bool')
    _add_pref_row(page, p1_l, 'batch_excel_saves', 'Batch Excel workbook saves', 'Defer .xlsx writes until run completion for speed; SQLite still checkpoints every job immediately.', 'bool')
    _add_pref_row(page, p1_l, 'continuous_mode', 'Continuous search cycles', 'Wait 30 seconds after finishing a queue and automatically start the next search cycle.', 'bool', divider=False)
    p1_l.addStretch(1)
    cat_stack.addWidget(p1)

    # ── Category 2: Automation & limits ──
    p2, p2_l = _category_pane(
        'Automation & limits',
        'Set cycle caps and interaction speed to balance throughput against site responsiveness.',
        'clock',
    )
    _add_pref_row(page, p2_l, 'job_application_limit', 'Per-run job inspection limit', 'Maximum number of newly queued jobs to process per search cycle. Set 0 for unlimited.', 'int')
    _add_pref_row(
        page,
        p2_l,
        'bot_speed',
        'Interaction speed multiplier',
        'Controls adaptive waits between clicks and Easy Apply steps. Higher values run faster.',
        'choice',
        [(f'{n}× {lbl}', n) for n, lbl in ((0.5, 'Relaxed'), (1.0, 'Normal'), (1.5, 'Moderate'), (2.0, 'Fast'), (3.0, 'Turbo'))],
        divider=False,
    )
    p2_hint = ui.txt('Live window opacity and Always-on-Top toggles remain accessible from Apply Jobs -> Run controls & speed.', 'hint')
    p2_hint.setWordWrap(True)
    p2_l.addWidget(p2_hint)
    p2_l.addStretch(1)
    cat_stack.addWidget(p2)

    # ── Category 3: Résumé selection & matching (mode-organized) ──
    mode_pill = ui.pill_label('Combined', 'blue', page.t)
    p3, p3_l = _category_pane(
        'Résumé selection & matching',
        'Matching gates adapt to the active Selection Mode. Inactive-mode thresholds are collapsed below without losing saved values.',
        'layers',
        [
            mode_pill,
            page.btn('Check bank files', local=lambda: page.dialog('bank', check=True)),
            page.btn('Compare / Test JD', local=lambda: page.dialog('bank')),
        ],
    )
    _add_pref_row(
        page,
        p3_l,
        'resume_selection_mode',
        'Selection mode',
        'Combined (recommended) blends document ATS evidence, ONNX semantics, and profile keywords. ATS bank enforces strict evidence only.',
        'choice',
        [('Combined (ATS + Semantic)', 'combined'), ('ATS bank (strict evidence)', 'ats'), ('Existing matcher (keywords + semantic)', 'existing')],
        divider=False,
    )
    mode_banner = ui.txt('', 'hint')
    mode_banner.setWordWrap(True)
    p3_l.addWidget(mode_banner)

    # Group A: ATS Bank Evidence Gates
    ats_box = QFrame()
    ats_box.setObjectName('metricCard')
    ats_l = ui.layout_for(ats_box, True, (12, 10, 12, 10), 4)
    ats_hdr, ats_hl = ui.box(False, 8)
    ats_title = ui.txt('ATS Document Evidence & Gates', 'section')
    ats_state_pill = ui.pill_label('Active', 'green', page.t)
    ats_toggle = page.btn('Collapse', local=lambda: None)
    ats_hl.addWidget(ats_title, 1)
    ats_hl.addWidget(ats_state_pill)
    ats_hl.addWidget(ats_toggle)
    ats_l.addWidget(ats_hdr)
    ats_body = QWidget()
    ats_bl = ui.layout_for(ats_body, True, (0, 4, 0, 0), 2)
    _add_pref_row(page, ats_bl, 'ats_bank_minimum', 'Minimum ATS alignment', 'Minimum document alignment % required for an ATS-eligible résumé.', 'percent')
    _add_pref_row(page, ats_bl, 'ats_bank_coverage', 'Assessed requirement coverage', 'Minimum share of extracted job requirements verified in the résumé text.', 'percent')
    _add_pref_row(page, ats_bl, 'ats_readability_minimum', 'Readability floor', 'Rejects corrupted or poorly extracted PDF/DOCX text below this readability %.', 'percent')
    _add_pref_row(page, ats_bl, 'ats_confidence_minimum', 'Selection confidence floor', 'Minimum confidence score required before auto-selecting without review.', 'percent')
    _add_pref_row(page, ats_bl, 'ats_bank_margin', 'Close-score tie margin', 'Margin % inside which top-ranked candidates may use learning/recency tie-breaks.', 'percent')
    _add_pref_row(page, ats_bl, 'apply_best_available_resume', 'Allow best readable ATS match', 'Relax strict scoring/coverage floors if needed (must-have, clearance, and upload gates remain enforced).', 'bool')
    _add_pref_row(page, ats_bl, 'fallback_to_legacy_keywords', 'Fall back to legacy keyword matching if ATS holds', 'When strict ATS gates hold a job, retry ranking with legacy profile keywords before holding for review.', 'bool', divider=False)
    ats_l.addWidget(ats_body)
    p3_l.addWidget(ats_box)

    # Group B: Hybrid Blend & Legacy Keyword Matcher
    leg_box = QFrame()
    leg_box.setObjectName('metricCard')
    leg_l = ui.layout_for(leg_box, True, (12, 10, 12, 10), 4)
    leg_hdr, leg_hl = ui.box(False, 8)
    leg_title = ui.txt('Hybrid Blend, Semantic & Legacy Keyword Caps', 'section')
    leg_state_pill = ui.pill_label('Active blend', 'blue', page.t)
    leg_toggle = page.btn('Collapse', local=lambda: None)
    leg_hl.addWidget(leg_title, 1)
    leg_hl.addWidget(leg_state_pill)
    leg_hl.addWidget(leg_toggle)
    leg_l.addWidget(leg_hdr)
    leg_body = QWidget()
    leg_bl = ui.layout_for(leg_body, True, (0, 4, 0, 0), 2)
    hybrid_row, _ = _add_pref_row(page, leg_bl, 'hybrid_legacy_weight', 'Legacy keyword blend weight', 'Weight given to profile keyword scoring inside Combined mode (recommended 20%).', 'percent')
    _add_pref_row(page, leg_bl, 'semantic_enabled', 'Semantic matching (local ONNX)', 'Compute chunked FastEmbed ONNX similarity locally across your résumé bank.', 'bool')
    _add_pref_row(page, leg_bl, 'profile_name_boost_mode', 'Global profile name boost', 'Extra affinity boost when a job title closely matches a profile name.', 'choice', ['off', 'low', 'high', 'exact'])
    _add_pref_row(page, leg_bl, 'minimum_ats_fit', 'Legacy matcher minimum fit', 'Floor % used by keyword matching and best-available fallbacks.', 'percent')
    _add_pref_row(page, leg_bl, 'gen_score_cap', 'General keyword score cap', 'Maximum contribution from general keywords when scoring profiles.', 'float')
    _add_pref_row(page, leg_bl, 'unique_score_cap', 'Priority keyword score cap', 'Maximum contribution from unique/priority keywords when scoring profiles.', 'float', divider=False)
    leg_l.addWidget(leg_body)
    p3_l.addWidget(leg_box)
    p3_l.addStretch(1)

    _user_toggled = {'ats': None, 'leg': None}

    def _toggle_group(which: str, body: QWidget, btn: QPushButton):
        nxt = not body.isVisible()
        _user_toggled[which] = nxt
        body.setVisible(nxt)
        btn.setText('Collapse' if nxt else 'Expand')
        _refresh_stack_height()

    ats_toggle.clicked.connect(lambda: _toggle_group('ats', ats_body, ats_toggle))
    leg_toggle.clicked.connect(lambda: _toggle_group('leg', leg_body, leg_toggle))

    def sync_matching_mode(_patch=None):
        mode = str(page.fields['resume_selection_mode'].currentData() or 'combined').strip().lower()
        labels = {'combined': ('Combined mode', 'blue'), 'ats': ('Strict ATS bank', 'green'), 'existing': ('Existing matcher', 'amber')}
        lbl_txt, lbl_kind = labels.get(mode, ('Combined mode', 'blue'))
        ui.set_pill_style(mode_pill, lbl_txt, lbl_kind, page.t)
        if mode == 'combined':
            mode_banner.setText('Combined mode actively uses ATS Document Evidence & Gates PLUS Hybrid Blend / ONNX Semantic / Legacy Keyword fallbacks.')
            ui.set_pill_style(ats_state_pill, 'Primary gates', 'green', page.t)
            ui.set_pill_style(leg_state_pill, 'Active blend', 'blue', page.t)
            hybrid_row.show()
            ats_show, leg_show = True, True
        elif mode == 'ats':
            mode_banner.setText('ATS bank mode enforces strict document evidence gates only. Legacy caps below stay preserved and are used only if legacy fallback triggers.')
            ui.set_pill_style(ats_state_pill, 'Strict active', 'green', page.t)
            ui.set_pill_style(leg_state_pill, 'Fallback only', 'neutral', page.t)
            hybrid_row.hide()
            ats_show, leg_show = True, False
        else:
            mode_banner.setText('Existing matcher mode scores profile keywords + ONNX semantics directly. Strict ATS bank thresholds remain saved but inactive.')
            ui.set_pill_style(ats_state_pill, 'Inactive in this mode', 'neutral', page.t)
            ui.set_pill_style(leg_state_pill, 'Primary scorer', 'green', page.t)
            hybrid_row.hide()
            ats_show, leg_show = False, True
        if _user_toggled['ats'] is None:
            ats_body.setVisible(ats_show)
            ats_toggle.setText('Collapse' if ats_show else 'Expand')
        if _user_toggled['leg'] is None:
            leg_body.setVisible(leg_show)
            leg_toggle.setText('Collapse' if leg_show else 'Expand')
        _refresh_stack_height()

    page.fields['resume_selection_mode'].currentIndexChanged.connect(lambda *_: sync_matching_mode())
    page._handlers['settings_matching_mode'] = sync_matching_mode
    cat_stack.addWidget(p3)

    # ── Category 4: Application safety & questions ──
    p4, p4_l = _category_pane(
        'Application safety & questions',
        'Pre-submit verification guardrails and truthful explicit question-answering behavior.',
        'check',
        [page.btn('Review unanswered questions…', local=lambda: page.dialog('questions'))],
    )
    _add_pref_row(page, p4_l, 'review_before_submit', 'Review visible form before Submit (recommended)', 'Pause and ask for explicit approval on captured Easy Apply form values before clicking Submit.', 'bool')
    _add_pref_row(page, p4_l, 'auto_answer_questions', 'Enable explicitly configured answers', 'Automatically fill Easy Apply fields matching your explicit answer dictionary below.', 'bool')
    _add_pref_row(page, p4_l, 'question_matching_enabled', 'Match stored question variations', 'Match similar question wording against previously approved truthful question aliases.', 'bool')
    _add_pref_row(page, p4_l, 'question_groq_ambiguity', 'Use AI (Groq / Gemini) for question matching', 'Disambiguate non-sensitive form options against your stored answers without inventing facts.', 'bool')
    _add_pref_row(page, p4_l, 'allow_ai_generated_application_answers', 'Allow AI for non-sensitive free text', 'Off by default. Legal, visa, clearance, salary, and demographic questions remain strictly gated.', 'bool', divider=False)

    ans_box = QFrame()
    ans_box.setObjectName('metricCard')
    ans_l = ui.layout_for(ans_box, True, (12, 10, 12, 10), 8)
    ans_l.addWidget(ui.txt('Explicit application answers (saves directly to your answer dictionary)', 'section'))
    ans_tbl = ui.Records([('Question pattern', 'pattern'), ('Answer', 'answer'), ('Source', 'source')], page.t)
    page.tables['answers'] = ans_tbl
    ans_tbl.setMinimumHeight(145)
    ans_tbl.setMaximumHeight(210)
    ans_l.addWidget(ans_tbl)
    page.form(
        ans_l,
        [('question_pattern', 'Question pattern (lowercase substring)', 'text'), ('answer_text', 'Your truthful answer', 'text')],
        2,
    )
    page.row(
        ans_l,
        page.btn('Save explicit answer', 'answer_save', 'save', 'primary'),
        page.btn(
            'Delete selected',
            'answer_delete',
            'x',
            'danger',
            payload=lambda: {'selected': ans_tbl.selected(), 'fields': page.values()},
            confirm='Delete selected answer mapping?',
        ),
    )
    p4_l.addWidget(ans_box)
    p4_l.addStretch(1)
    cat_stack.addWidget(p4)

    # ── Category 5: Advanced settings & maintenance ──
    p5, p5_l = _category_pane(
        'Advanced settings & maintenance',
        'AI key failover strategy, weekly discovery schedule, diagnostics, and destructive reset controls.',
        'spark',
    )
    _add_pref_row(
        page,
        p5_l,
        'key_rotation_mode',
        'API key rotation strategy',
        'How configured Groq & Gemini keys rotate during profile auto-fill, scanning, and advisor calls.',
        'choice',
        ['random', 'round_robin', 'primary'],
    )
    _add_pref_row(
        page,
        p5_l,
        'auto_scan_enabled',
        'Weekly résumé keyword discovery scan',
        'Automatically scan up to 5 résumé profiles weekly on startup when due (cancellable on close).',
        'bool',
        divider=False,
    )
    scan_ts_lbl = ui.txt('Last weekly scan: not run yet', 'hint')
    p5_l.addWidget(scan_ts_lbl)

    def sync_adv(_patch=None):
        ts = page.app.state['dice'].get('fields', {}).get('last_auto_scan_timestamp')
        scan_ts_lbl.setText(f'Last weekly scan timestamp: {str(ts).replace("T", " ")[:16]}' if ts else 'Last weekly scan timestamp: Not recorded yet')

    page._handlers['settings_adv'] = sync_adv

    maint_box = QFrame()
    maint_box.setObjectName('metricCard')
    maint_l = ui.layout_for(maint_box, True, (12, 10, 12, 10), 8)
    maint_l.addWidget(ui.txt('Maintenance & Diagnostics (Immediate actions — not part of Save / Discard)', 'section'))
    page.row(
        maint_l,
        page.btn('Open AI & Keys…', local=lambda: page.app.navigate('dice', 'AI & Keys')),
        page.btn('Export redacted report', 'support_report', 'file'),
        page.btn('Reset AI memory', 'learning_reset', 'alert', 'danger', confirm='Reset stored learning history for all profiles?'),
    )
    p5_l.addWidget(maint_box)
    p5_l.addStretch(1)
    cat_stack.addWidget(p5)

    # ── Bottom Save Changes / Discard Changes bar ──
    footer = QFrame()
    footer.setObjectName('panel')
    fl = ui.layout_for(footer, False, (14, 10, 14, 10), 12)
    dirty_pill = ui.pill_label('All changes saved', 'green', page.t)
    dirty_summary = ui.txt('Preferences match saved configuration.', 'hint')
    dirty_summary.setWordWrap(True)

    def _discard_changes():
        saved = dict(page.app.state['dice'].get('fields', {}))
        restore = {k: saved[k] if k in saved else DICE_SETTINGS_DEFAULTS[k] for k in DICE_SETTINGS_KEYS if k in page.fields}
        page.load_fields(restore, force=True)
        page.clear_dirty(keys=set(DICE_SETTINGS_KEYS))
        sync_matching_mode()

    discard_btn = page.btn('Discard Changes', ic='x', local=_discard_changes)
    save_btn = page.btn(
        'Save Changes',
        'save_settings',
        'save',
        'primary',
        payload=lambda: {k: page.values()[k] for k in DICE_SETTINGS_KEYS if k in page.values()},
    )
    fl.addWidget(dirty_pill)
    fl.addWidget(dirty_summary, 1)
    fl.addWidget(discard_btn)
    fl.addWidget(save_btn)
    right_l.addWidget(footer)
    right_l.addStretch(1)

    center.addWidget(rail)
    center.addWidget(right_col)
    center.setStretchFactor(0, 0)
    center.setStretchFactor(1, 1)
    center.setSizes([310, 880])
    page.body.addWidget(center, 1)

    def sync_dirty_ui():
        dirty_set = set(page._dirty_fields) & set(DICE_SETTINGS_KEYS)
        dirty_cats = [c for c, keys in DICE_SETTINGS_CATEGORIES.items() if dirty_set & set(keys)]
        for cname, b in cat_buttons:
            mark = '  •' if cname in dirty_cats else ''
            b.setText(cname.replace('&', '&&') + mark)
        discard_btn.setEnabled(bool(dirty_set))
        if dirty_set:
            ui.set_pill_style(dirty_pill, f'{len(dirty_set)} unsaved setting(s)', 'amber', page.t)
            dirty_summary.setText('Modified: ' + ', '.join(dirty_cats) + '. Click Save Changes to persist or Discard Changes to revert.')
        else:
            ui.set_pill_style(dirty_pill, 'All changes saved', 'green', page.t)
            dirty_summary.setText('Unsaved edits stay protected across category switches and background refreshes.')

    page._dirty_callbacks.append(sync_dirty_ui)
    page._handlers['settings_footer'] = lambda _p=None: sync_dirty_ui()

    select_category(page.app._dice_settings_cat)
    sync_account()
    sync_matching_mode()
    sync_adv()
    sync_dirty_ui()


# ── Page 3: Résumés ──────────────────────────────────────────────────────────


class _FlowLayout(QLayout):
    """Lightweight wrapping horizontal flow layout for compact skill chips."""

    def __init__(self, parent=None, margin=0, h_spacing=6, v_spacing=6):
        super().__init__(parent)
        self._items = []
        self._hspace = h_spacing
        self._vspace = v_spacing
        self.setContentsMargins(margin, margin, margin, margin)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._do_layout(QRect(0, 0, max(1, width), 0), test_only=True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize(0, 0)
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        size += QSize(m.left() + m.right(), m.top() + m.bottom())
        return size

    def _do_layout(self, rect, test_only):
        m = self.contentsMargins()
        eff = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x = eff.x()
        y = eff.y()
        line_h = 0
        for item in self._items:
            sz = item.sizeHint()
            next_x = x + sz.width() + self._hspace
            if next_x - self._hspace > eff.right() and line_h > 0:
                x = eff.x()
                y += line_h + self._vspace
                next_x = x + sz.width() + self._hspace
                line_h = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), sz))
            x = next_x
            line_h = max(line_h, sz.height())
        return y + line_h - rect.y() + m.bottom()


class _DiceTooltipProxy(QSortFilterProxyModel):
    """Case-insensitive cross-field search, predicate filtering, and cell tooltips."""

    def __init__(self, columns, parent=None):
        super().__init__(parent)
        self._columns = columns
        self.query = ''
        self.predicate = None
        self.setSortRole(Qt.ItemDataRole.UserRole)

    def search(self, value: str):
        self.beginFilterChange()
        self.query = str(value or '').strip().casefold()
        self.endFilterChange()

    def filter_by(self, fn):
        self.beginFilterChange()
        self.predicate = fn
        self.endFilterChange()

    def filterAcceptsRow(self, source_row: int, source_parent) -> bool:
        model = self.sourceModel()
        rows = getattr(model, 'rows', ())
        if not (0 <= source_row < len(rows)):
            return False
        row = rows[source_row]
        if self.predicate and not self.predicate(row):
            return False
        if not self.query:
            return True
        if '_search_blob' not in row:
            parts = [
                row.get('name', ''),
                row.get('role_display', ''),
                row.get('role_detail', ''),
                row.get('role_family', ''),
                row.get('boost_mode', ''),
                row.get('file_path', ''),
                row.get('file_status', ''),
                ' '.join(_as_kw_list(row.get('unique_keywords'))),
                ' '.join(_as_kw_list(row.get('keywords'))),
                ' '.join(_as_kw_list(row.get('must_have'))),
            ]
            row['_search_blob'] = ' '.join(str(p) for p in parts if p).casefold()
        return self.query in row['_search_blob']

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.ToolTipRole and index.isValid():
            src = self.mapToSource(index)
            rows = getattr(self.sourceModel(), 'rows', ())
            if 0 <= src.row() < len(rows) and 0 <= src.column() < len(self._columns):
                row = rows[src.row()]
                col_key = self._columns[src.column()][1]
                if col_key == 'name':
                    return str(row.get('name') or '')
                if col_key == 'role_display':
                    return str(row.get('role_detail') or row.get('role_display') or '')
                if col_key == 'boost_mode':
                    return f"Matching boost: {row.get('boost_mode') or 'off'}"
                if col_key == '_filename':
                    return str(row.get('file_path') or 'No local résumé path set')
                if col_key == 'file_status':
                    return f"{row.get('file_status') or ''} · {row.get('file_path') or 'No file path'}"
        return super().data(index, role)


class _DiceStatusDelegate(_ApprovedStatusDelegate):
    """Consistent full-row selection painting with compact pill badges for Boost & Status."""

    @staticmethod
    def _tone_for(s: str):
        return (
            'green' if s in ('valid file', 'verified', 'file ok', 'exact', 'indexed', 'eligible', 'readable') else
            'red' if s in ('missing file', 'failed', 'blocked', 'unreadable or missing') else
            'amber' if s in ('high', 'needs review', 'pending', 'partial') else
            'blue' if s in ('low', 'preview') else
            'neutral' if s in ('off', 'not checked', 'unchecked') else
            None
        )

    def sizeHint(self, option, index):
        value = str(index.data() or '').strip()
        if not value:
            return super().sizeHint(option, index)
        return QSize(max(52, option.fontMetrics.horizontalAdvance(value) + 22), 34)

    def paint(self, p, option, index):
        value = str(index.data() or '').strip()
        k = self._tone_for(value.casefold())
        if not k:
            return super().paint(p, option, index)

        t = self.theme()
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ''
        opt.icon = opt.icon.__class__()
        style = opt.widget.style() if opt.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, p, opt.widget)

        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        avail = option.rect.adjusted(5, 5, -5, -5)
        pill_w = max(28, min(avail.width(), option.fontMetrics.horizontalAdvance(value) + 14))
        pill_x = avail.x() + max(0, (avail.width() - pill_w) // 2)
        rect = QRect(pill_x, avail.y(), pill_w, max(18, avail.height()))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t.get(k + 'bg', t['neutralbg'])))
        p.drawRoundedRect(rect, 6, 6)
        p.setPen(QColor(t.get(k, t['muted'])))
        elided = option.fontMetrics.elidedText(value, Qt.TextElideMode.ElideRight, max(0, rect.width() - 8))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, elided)
        p.restore()


def _doc_type_label(fp: str) -> str:
    ext = Path(fp).suffix.lower() if fp else ''
    return {
        '.pdf': 'PDF (.pdf)',
        '.docx': 'Word Document (.docx)',
        '.doc': 'Word 97-2003 (.doc)',
        '.txt': 'Plain Text (.txt)',
        '.rtf': 'Rich Text (.rtf)',
    }.get(ext, f'{ext.lstrip(".").upper()} ({ext})' if ext else 'Not set')


def _as_kw_list(raw) -> list[str]:
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    return [x.strip() for x in str(raw or '').replace('\n', ',').split(',') if x.strip()]


def _resolve_profile_metadata(row: dict, path_cache: dict, is_preview: bool) -> dict:
    """Resolve role-family display metadata and file availability once per table update."""
    from core.ats_intelligence import ROLE_LABELS, detect_role_family

    nr = dict(row)
    name = str(nr.get('name') or '').strip()
    raw_rf = str(nr.get('role_family') or '').strip().lower()
    if raw_rf == 'auto':
        raw_rf = ''
        nr['role_family'] = ''

    if raw_rf:
        lbl = ROLE_LABELS.get(raw_rf, raw_rf.replace('_', ' ').title())
        nr['role_code'] = raw_rf
        nr['role_display'] = lbl
        nr['role_detail'] = f'{lbl} (Explicit setting)'
    else:
        meta_text = ' '.join(_as_kw_list(nr.get('unique_keywords')) + _as_kw_list(nr.get('keywords')))
        detected = detect_role_family(title=name, text=meta_text)
        res_rf = str(detected.get('primary') or 'general')
        res_lbl = str(detected.get('label') or 'General / Unclassified')
        conf = detected.get('confidence', 0)
        nr['role_code'] = res_rf
        if res_rf != 'general':
            nr['role_display'] = f'Auto · {res_lbl}'
            nr['role_detail'] = f'Auto-detect → {res_lbl} ({conf}% saved signal)'
        else:
            nr['role_display'] = 'Auto'
            nr['role_detail'] = 'Auto-detect (no role signals saved yet)'

    fp = str(nr.get('file_path') or '').strip()
    cached = path_cache.get(fp)
    if cached is None:
        doc_type = _doc_type_label(fp)
        if not fp:
            cached = ('Missing file', 'No local résumé path configured', 'red', 'No file', 0, doc_type)
        elif is_preview:
            base = _approved_basename(fp) or fp
            cached = ('File ok', 'Preview fixture (not verified on disk)', 'blue', base, 0, doc_type)
        else:
            exists = os.path.isfile(fp)
            base = _approved_basename(fp) or fp
            if exists:
                try:
                    sz = max(1, os.path.getsize(fp) // 1024)
                except OSError:
                    sz = 1
                cached = ('Valid file', 'Verified on disk', 'green', base, sz, doc_type)
            else:
                cached = ('Missing file', 'Missing on disk (re-link required)', 'red', base, 0, doc_type)
        path_cache[fp] = cached

    f_status, f_hint, f_kind, f_name, f_kb, f_doc_type = cached
    nr['file_status'] = f_status
    nr['_filename'] = f_name
    nr['_file_hint'] = f_hint
    nr['_file_kind'] = f_kind
    nr['_file_name'] = f_name
    nr['_file_kb'] = f_kb
    nr['_doc_type'] = f_doc_type
    return nr


def build_dice_resumes(page) -> None:
    """Approved Résumés workspace: summary cards, split library, read-only tabbed inspector, and intentional Add/Edit."""
    ui = _ui()
    compact_width = 1050
    PROFILE_KEYS = ('profile_name', 'role_family', 'boost_mode', 'file_path', 'unique_keywords', 'keywords', 'must_have')
    ROLE_CHOICES = [
        ('Auto-detect', ''),
        ('Data Engineering', 'data_engineering'),
        ('AI / Machine Learning', 'ai_ml'),
        ('Generative AI', 'genai'),
        ('Data Analytics / BI', 'analytics'),
        ('Cloud / Data Platform', 'cloud_platform'),
        ('Software Engineering', 'software_engineering'),
        ('General', 'general'),
    ]

    saved_ui = getattr(page.app, '_dice_resumes_ui_state', None)
    if not isinstance(saved_ui, dict):
        saved_ui = {}
        page.app._dice_resumes_ui_state = saved_ui

    state_ref: dict[str, object] = {
        'mode': saved_ui.get('mode', 'view') if saved_ui.get('mode') in ('view', 'edit', 'add') else 'view',
        'pinned_id': saved_ui.get('pinned_id'),
        'pinned_orig': dict(saved_ui['pinned_orig']) if isinstance(saved_ui.get('pinned_orig'), dict) else None,
        'last_selected_id': saved_ui.get('last_selected_id'),
        'tab_idx': int(saved_ui.get('tab_idx', 0) or 0),
        'role_filter': str(saved_ui.get('role_filter', '') or ''),
        'status_filter': str(saved_ui.get('status_filter', 'all') or 'all'),
        'compact_panel': str(saved_ui.get('compact_panel', 'library') or 'library'),
        'show_full_path': bool(saved_ui.get('show_full_path', False)),
    }

    def _persist_ui_state():
        saved_ui.update({
            'mode': state_ref['mode'],
            'pinned_id': state_ref['pinned_id'],
            'pinned_orig': dict(state_ref['pinned_orig']) if isinstance(state_ref.get('pinned_orig'), dict) else None,
            'last_selected_id': state_ref['last_selected_id'],
            'tab_idx': state_ref['tab_idx'],
            'role_filter': state_ref['role_filter'],
            'status_filter': state_ref['status_filter'],
            'compact_panel': state_ref['compact_panel'],
            'show_full_path': state_ref['show_full_path'],
        })

    # ── Top Aligned Title + Grouped Actions (Zero duplicate heading, zero redundant pill) ──
    add_btn = page.btn('Add Profile', ic='plus', kind='primary')
    refresh_btn = page.btn('Refresh', 'profiles_refresh', 'refresh')

    verify_btn = page.btn('Verify', ic='shield')
    verify_menu = QMenu(verify_btn)
    verify_menu.addAction('Audit files & headers…', lambda: page.dialog('audit'))
    verify_menu.addAction('Check ATS bank files…', lambda: page.dialog('bank', check=True))
    verify_btn.setMenu(verify_menu)

    compare_btn = page.btn('Compare', ic='layers')
    compare_menu = QMenu(compare_btn)
    compare_menu.addAction('Compare / Test JD…', lambda: page.dialog('bank'))
    compare_menu.addAction('Test matcher…', lambda: page.dialog('matcher'))
    compare_menu.addSeparator()
    compare_menu.addAction('Configure ATS matching rules…', lambda: (
        setattr(page.app, '_dice_settings_cat', 3),
        page.app.navigate('dice', 'Settings'),
    ))
    compare_btn.setMenu(compare_menu)

    tb_host, tb_l = ui.box(False, 6)
    for w_btn in (add_btn, verify_btn, compare_btn, refresh_btn):
        tb_l.addWidget(w_btn)

    # Align actions cleanly onto the existing single heading row built by build_secondary()
    head_item = page.body.takeAt(1) if page.body.count() > 1 else None
    head_widget = head_item.widget() if head_item is not None else None
    if head_widget is not None:
        head_widget.setMinimumWidth(250)
        head_bar = ui.AdaptiveRow(12)
        head_bar.row.addWidget(head_widget, 1, Qt.AlignmentFlag.AlignVCenter)
        head_bar.row.addWidget(tb_host, 0, Qt.AlignmentFlag.AlignVCenter)
        page.body.insertWidget(1, head_bar)
    else:
        page.body.addWidget(tb_host)

    # ── Top Summary Metric Cards ──
    sum_wrap, sum_l = ui.box(False, 8, (0, 0, 0, 2))
    sum_vals: dict[str, QLabel] = {}
    sum_subs: dict[str, QLabel] = {}
    for key, title_txt, ic_name, tone in (
        ('total', 'Total Profiles', 'file', 'accent'),
        ('verified', 'Verified Files', 'check', 'green'),
        ('missing', 'Missing Files', 'alert', 'red'),
        ('indexed', 'ATS Bank Status', 'layers', 'blue'),
    ):
        card = QFrame()
        card.setObjectName('metricCard')
        cl = ui.layout_for(card, False, (10, 6, 10, 6), 8)
        icon_badge = QFrame()
        icon_badge.setFixedSize(30, 30)
        bg = page.t.get(tone + 'bg', page.t['neutralbg'])
        fg = page.t.get(tone, page.t['accent'])
        icon_badge.setStyleSheet(f'background:{bg};border:1px solid {page.t["line"]};border-radius:8px;')
        ibl = ui.layout_for(icon_badge, True, (6, 6, 6, 6), 0)
        ibl.addWidget(page.glyph(ic_name, 16))
        cl.addWidget(icon_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        txt_col, tcl = ui.box(True, 0)
        val_lbl = ui.txt('—')
        val_lbl.setStyleSheet(f'color:{fg if key != "total" else page.t["text"]};font-size:18px;font-weight:700;')
        sub_lbl = ui.txt(title_txt, 'hint')
        sub_lbl.setWordWrap(True)
        tcl.addWidget(val_lbl)
        tcl.addWidget(sub_lbl)
        cl.addWidget(txt_col, 1)
        sum_l.addWidget(card, 1)
        sum_vals[key] = val_lbl
        sum_subs[key] = sub_lbl
    page.body.addWidget(sum_wrap)

    # ── Compact Master/Detail Strip (Shown ONLY when window width < compact breakpoint) ──
    compact_bar = QFrame()
    compact_bar.setObjectName('metricCard')
    cbl = ui.layout_for(compact_bar, False, (10, 6, 10, 6), 8)
    compact_sel_lbl = ui.txt('Select a profile row to inspect details', 'fieldlabel')
    compact_sel_lbl.setMinimumWidth(0)
    compact_sel_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    lib_view_btn = page.btn('Library', ic='list')
    lib_view_btn.setCheckable(True)
    lib_view_btn.setChecked(True)
    det_view_btn = page.btn('Inspect Selected ▸', ic='file', kind='primary')
    det_view_btn.setCheckable(True)
    det_view_btn.setEnabled(False)
    cbl.addWidget(compact_sel_lbl, 1)
    cbl.addWidget(lib_view_btn)
    cbl.addWidget(det_view_btn)
    compact_bar.hide()
    page.body.addWidget(compact_bar)

    # ── Main Resizable Library / Inspector Splitter ──
    split = QSplitter(Qt.Orientation.Horizontal)
    split.setChildrenCollapsible(False)

    # Left Pane: Searchable, Filterable Résumé Library
    lib_pane = QFrame()
    lib_pane.setObjectName('panel')
    lib_l = ui.layout_for(lib_pane, True, (12, 10, 12, 10), 7)
    lib_pane.setMinimumWidth(340)
    lib_pane.setMinimumHeight(280)

    lib_head, lhl = ui.box(False, 8)
    lhl.addWidget(page.glyph('file', 18))
    lhl.addWidget(ui.txt('Résumé Library', 'section'), 1)
    lib_l.addWidget(lib_head)

    cols = [
        ('Profile Name', 'name'),
        ('Role Family', 'role_display'),
        ('Boost', 'boost_mode'),
        ('Filename', '_filename'),
        ('Status', 'file_status'),
    ]
    r = _ApprovedRecords(cols, lambda: page.t, local_search=False, select_first=True, status_columns=(2, 4))
    r.view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    r.view.setFrameShape(QFrame.Shape.NoFrame)
    r.view.verticalHeader().setDefaultSectionSize(27)
    proxy = _DiceTooltipProxy(cols, r)
    proxy.setSourceModel(r.model)
    r.proxy = proxy
    r.view.setModel(proxy)
    r.search.setPlaceholderText('Search profile name, skills, role, or filename…')
    r.search.textChanged.connect(proxy.search)

    delegate = _DiceStatusDelegate(lambda: page.t, r.view)
    r.view.setItemDelegateForColumn(2, delegate)
    r.view.setItemDelegateForColumn(4, delegate)

    rhdr = r.view.horizontalHeader()
    rhdr.setStretchLastSection(False)
    rhdr.setMinimumSectionSize(52)
    rhdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
    rhdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
    rhdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
    rhdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
    rhdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
    page.tables['profiles'] = r

    _resizing_prog = [False]

    def _apply_col_widths():
        _resizing_prog[0] = True
        try:
            user_cols = saved_ui.get('col_widths') if saved_ui.get('user_resized_cols') else None
            if isinstance(user_cols, dict) and any(k in user_cols for k in (0, 1, 3, '0', '1', '3')):
                for idx_c in (0, 1, 3):
                    w_val = user_cols.get(idx_c, user_cols.get(str(idx_c)))
                    if isinstance(w_val, (int, float)) and w_val >= 52:
                        r.view.setColumnWidth(idx_c, int(w_val))
                return
            vw = r.view.viewport().width()
            if vw < 260:
                r.view.setColumnWidth(0, 210)
                r.view.setColumnWidth(1, 130)
                r.view.setColumnWidth(3, 125)
                return
            c2_w = max(56, min(92, rhdr.sectionSizeHint(2) or r.view.columnWidth(2) or 64))
            c4_w = max(78, min(115, rhdr.sectionSizeHint(4) or r.view.columnWidth(4) or 86))
            avail = max(180, vw - c2_w - c4_w - 2)
            c0_w = max(95, int(avail * 0.53))
            c1_w = max(57, int(avail * 0.22))
            c3_w = max(52, avail - c0_w - c1_w)
            r.view.setColumnWidth(0, c0_w)
            r.view.setColumnWidth(1, c1_w)
            r.view.setColumnWidth(3, c3_w)
        finally:
            _resizing_prog[0] = False

    def _on_section_resized(logical_idx: int, _old_size: int, new_size: int):
        if _resizing_prog[0] or logical_idx not in (0, 1, 3) or not r.view.isVisible():
            return
        if new_size >= 52:
            saved_ui['user_resized_cols'] = True
            cw = dict(saved_ui.get('col_widths') or {})
            cw[logical_idx] = int(new_size)
            for idx_other in (0, 1, 3):
                cw.setdefault(idx_other, int(r.view.columnWidth(idx_other)))
            saved_ui['col_widths'] = cw

    rhdr.sectionResized.connect(_on_section_resized)

    class _TableResizeWatcher(QObject):
        def eventFilter(self, obj, ev):
            if ev.type() in (QEvent.Type.Resize, QEvent.Type.Show):
                _apply_col_widths()
            return False

    _tbl_watcher = _TableResizeWatcher(r.view)
    r.view.viewport().installEventFilter(_tbl_watcher)
    _apply_col_widths()

    _orig_restore_view = r.restore_view

    def _safe_restore_view(st):
        if st and st[0]:
            r.view.clearSelection()
        _orig_restore_view(st)

    r.restore_view = _safe_restore_view

    # Place Search + Role Filter + Status Filter cleanly on one bar
    filter_bar, fbl = ui.box(False, 6)
    fbl.addWidget(r.search, 1)
    role_filter_cb = QComboBox()
    role_filter_cb.setMinimumContentsLength(10)
    role_filter_cb.setMaximumWidth(160)
    role_filter_cb.addItem('All Role Families', '')
    for lbl_txt, code in ROLE_CHOICES:
        if code:
            role_filter_cb.addItem(lbl_txt, code)
    status_filter_cb = QComboBox()
    status_filter_cb.setMinimumContentsLength(8)
    status_filter_cb.setMaximumWidth(130)
    for st_lbl, st_code in (
        ('All Status', 'all'),
        ('Verified', 'verified'),
        ('Missing file', 'missing'),
        ('Preview / Unchecked', 'unchecked'),
    ):
        status_filter_cb.addItem(st_lbl, st_code)
    fbl.addWidget(role_filter_cb)
    fbl.addWidget(status_filter_cb)
    lib_l.addWidget(filter_bar)
    lib_l.addWidget(r, 1)
    split.addWidget(lib_pane)

    # Right Pane: Independently Scrollable Inspector / Editor (split.widget(1) is QScrollArea)
    insp_scroll = QScrollArea()
    insp_scroll.setWidgetResizable(True)
    insp_scroll.setFrameShape(QFrame.Shape.NoFrame)
    insp_scroll.setMinimumWidth(380)
    insp_scroll.setMinimumHeight(340)
    insp_host = QFrame()
    insp_host.setObjectName('panel')
    insp_l = ui.layout_for(insp_host, True, (14, 12, 14, 12), 8)
    back_to_lib_btn = page.btn('◂ Back to Résumé Library', ic='list')
    back_to_lib_btn.hide()
    insp_l.addWidget(back_to_lib_btn)
    insp_stack = QStackedWidget()
    insp_l.addWidget(insp_stack, 1)
    insp_scroll.setWidget(insp_host)
    split.addWidget(insp_scroll)

    # ── View 0: Read-Only Profile Inspector (Default) ──
    view_pane, view_l = ui.box(True, 7, (0, 0, 0, 0))
    vh_row, vhl = ui.box(False, 8)
    head_badge = QFrame()
    head_badge.setFixedSize(34, 34)
    head_badge.setStyleSheet(f'background:{page.t["selected"]};border:1px solid {page.t["line"]};border-radius:9px;')
    hbl = ui.layout_for(head_badge, True, (8, 8, 8, 8), 0)
    hbl.addWidget(page.glyph('file', 18))
    vhl.addWidget(head_badge, 0, Qt.AlignmentFlag.AlignTop)

    title_col, tcl_v = ui.box(True, 3)
    prof_title = ui.txt('Select a résumé profile from the library', 'section')
    prof_title.setWordWrap(True)
    prof_title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    pill_sub_row, psrl = ui.box(False, 6)
    prof_id_pill = ui.pill_label('No selection', 'neutral', page.t)
    view_file_badge = ui.pill_label('—', 'neutral', page.t)
    ats_head_pill = ui.pill_label('Bank: Not checked', 'neutral', page.t)
    psrl.addWidget(prof_id_pill)
    psrl.addWidget(view_file_badge)
    psrl.addWidget(ats_head_pill)
    psrl.addStretch(1)
    tcl_v.addWidget(prof_title)
    tcl_v.addWidget(pill_sub_row)
    vhl.addWidget(title_col, 1)
    view_l.addWidget(vh_row)

    edit_profile_btn = page.btn('Edit Profile', ic='settings', kind='primary')
    edit_profile_btn.setEnabled(False)
    relink_btn = page.btn(
        'Re-link file…',
        'profile_relink',
        ic='file',
        payload=lambda: {
            'fields': {
                **page.values(),
                'file_path': (
                    page.fields['file_path'].text().strip()
                    if state_ref['mode'] == 'edit' and os.path.isfile(page.fields['file_path'].text().strip())
                    else ''
                ),
            },
            'selected': r.selected() or ([state_ref['pinned_orig']] if state_ref['pinned_orig'] else []),
        },
    )
    relink_btn.hide()
    del_btn = page.btn(
        'Delete selected',
        'profile_delete',
        ic='x',
        kind='danger',
        payload=lambda: {'selected': r.selected()},
        confirm='Remove this profile from the library? Original résumé documents on disk are never deleted.',
    )
    page.row(view_l, edit_profile_btn, relink_btn, del_btn)

    tabs = QTabWidget()
    tabs.setDocumentMode(True)
    tabs.setStyleSheet(
        f'QTabWidget::pane {{border-top:1px solid {page.t["line"]}; padding-top:8px; background:transparent;}}'
        f'QTabBar::tab {{background:transparent; color:{page.t["muted"]}; padding:6px 13px; margin-right:4px;'
        f'border-bottom:2px solid transparent; font-weight:600; font-size:13px;}}'
        f'QTabBar::tab:hover {{color:{page.t["text"]}; background:{page.t["hover"]}; border-radius:6px 6px 0 0;}}'
        f'QTabBar::tab:selected {{color:{page.t["onprimary"]}; background:{page.t["primary"]};'
        f'border-radius:7px; border-bottom:0px;}}'
    )
    view_l.addWidget(tabs, 1)

    # Tab 0: Overview (aligned metadata grid without duplicate paths + expandable Full Path)
    ov_tab, ov_root = ui.box(True, 8, (2, 4, 2, 2))
    ov_grid = QGridLayout()
    ov_grid.setHorizontalSpacing(14)
    ov_grid.setVerticalSpacing(6)
    ov_grid.setColumnStretch(1, 1)
    ov_fields: dict[str, QLabel] = {}

    def _ov_row(row_idx: int, label_txt: str, key: str):
        k_lbl = ui.txt(label_txt, 'fieldlabel')
        v_lbl = ui.txt('—')
        v_lbl.setWordWrap(True)
        v_lbl.setMinimumWidth(0)
        v_lbl.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        v_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        ov_grid.addWidget(k_lbl, row_idx, 0, Qt.AlignmentFlag.AlignTop)
        ov_grid.addWidget(v_lbl, row_idx, 1)
        ov_fields[key] = v_lbl

    def _open_selected_file():
        sel = r.selected()
        fp = str((sel[0] if sel else {}).get('file_path') or '').strip()
        if fp and os.path.isfile(fp):
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(fp).resolve())))
        else:
            QMessageBox.information(page, 'File unavailable', 'No verified file on disk for this profile. Use Re-link file… or Edit Profile.')

    def _copy_selected_path():
        sel = r.selected()
        fp = str((sel[0] if sel else {}).get('file_path') or '').strip()
        if fp:
            QApplication.clipboard().setText(fp)

    open_file_btn = page.btn('Open file', ic='file', local=_open_selected_file)
    copy_path_btn = page.btn('Copy path', ic='layers', local=_copy_selected_path)
    full_path_toggle = page.btn('Full path ▾', ic='chevron')
    full_path_toggle.setCheckable(True)
    full_path_toggle.setChecked(bool(state_ref['show_full_path']))

    _ov_row(0, 'Role Family', 'role_detail')
    _ov_row(1, 'Matching Boost', 'boost_display')
    _ov_row(2, 'Document', 'file_name')
    _ov_row(3, 'Type & Size', 'file_meta')
    _ov_row(4, 'Verification', 'file_status_detail')
    _ov_row(6, 'Saved Skills', 'skills_summary')

    ov_root.addLayout(ov_grid)

    full_path_box = ui.txt('—', 'hint')
    full_path_box.setWordWrap(True)
    full_path_box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    full_path_box.setVisible(bool(state_ref['show_full_path']))
    ov_root.addWidget(full_path_box)

    def _toggle_full_path(checked: bool):
        state_ref['show_full_path'] = bool(checked)
        _persist_ui_state()
        full_path_box.setVisible(bool(checked) and full_path_box.text() not in ('', '—'))
        full_path_toggle.setText('Full path ▴' if checked else 'Full path ▾')

    full_path_toggle.toggled.connect(_toggle_full_path)

    from core.approved_ui_shared import adaptive_row
    adaptive_row(ov_root, open_file_btn, copy_path_btn, full_path_toggle)

    qs_card = QFrame()
    qs_card.setObjectName('metricCard')
    qsl = ui.layout_for(qs_card, True, (10, 8, 10, 8), 5)
    qs_top, qstl = ui.box(False, 8)
    qstl.addWidget(ui.txt('Quick Summary', 'fieldlabel'))
    qs_mem_lbl = ui.txt('AI memory: —', 'hint')
    qstl.addWidget(qs_mem_lbl, 1)
    qsl.addWidget(qs_top)
    qs_note = ui.txt('Select a résumé profile to inspect verified file status and ATS bank evidence.', 'hint')
    qs_note.setWordWrap(True)
    qsl.addWidget(qs_note)
    ov_root.addWidget(qs_card)
    ov_root.addStretch(1)
    tabs.addTab(ov_tab, 'Overview')

    # Tab 1: Skills (wrapped chip flow + compact counts)
    sk_scroll = QScrollArea()
    sk_scroll.setWidgetResizable(True)
    sk_scroll.setFrameShape(QFrame.Shape.NoFrame)
    sk_host, sk_l = ui.box(True, 8, (2, 4, 4, 4))
    sk_cnt_row, scl = ui.box(False, 6)
    sk_uni_pill = ui.pill_label('Priority: 0', 'blue', page.t)
    sk_gen_pill = ui.pill_label('General: 0', 'neutral', page.t)
    sk_mh_pill = ui.pill_label('Must-have: 0', 'amber', page.t)
    sk_tot_pill = ui.pill_label('Total unique: 0', 'green', page.t)
    for pill_w in (sk_uni_pill, sk_gen_pill, sk_mh_pill, sk_tot_pill):
        scl.addWidget(pill_w)
    scl.addStretch(1)
    sk_l.addWidget(sk_cnt_row)

    def _skill_chip_group(title_txt: str, chip_tone: str, empty_txt: str):
        box_w = QFrame()
        box_w.setObjectName('metricCard')
        bl = ui.layout_for(box_w, True, (10, 8, 10, 8), 5)
        bl.addWidget(ui.txt(title_txt, 'fieldlabel'))
        flow_host = QWidget()
        flow_l = _FlowLayout(flow_host, margin=0, h_spacing=6, v_spacing=5)
        bl.addWidget(flow_host)
        plain_lbl = ui.txt(empty_txt, 'hint')
        plain_lbl.setWordWrap(True)
        plain_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        bl.addWidget(plain_lbl)
        sk_l.addWidget(box_w)
        return flow_host, flow_l, plain_lbl, chip_tone, empty_txt

    sk_uni_grp = _skill_chip_group('Priority skills (higher weight & IDF distinction)', 'blue', 'None configured')
    sk_gen_grp = _skill_chip_group('General skills', 'neutral', 'None configured')
    sk_mh_grp = _skill_chip_group('Must-have JD blockers (profile skipped if absent in JD)', 'amber', 'None configured')
    sk_l.addStretch(1)
    sk_scroll.setWidget(sk_host)
    tabs.addTab(sk_scroll, 'Skills')

    # Tab 2: Matching & ATS
    ats_scroll = QScrollArea()
    ats_scroll.setWidgetResizable(True)
    ats_scroll.setFrameShape(QFrame.Shape.NoFrame)
    ats_host, ats_l = ui.box(True, 8, (2, 4, 4, 4))
    ats_card = QFrame()
    ats_card.setObjectName('metricCard')
    acl = ui.layout_for(ats_card, True, (12, 9, 12, 9), 6)
    ats_grid = QGridLayout()
    ats_grid.setHorizontalSpacing(14)
    ats_grid.setVerticalSpacing(7)
    ats_grid.setColumnStretch(1, 1)
    ats_fields: dict[str, QLabel] = {}
    for idx_r, (lbl_txt, key) in enumerate((
        ('Role family', 'ats_role'),
        ('Matching boost', 'ats_boost'),
        ('Global selection mode', 'ats_mode'),
        ('Hard blockers', 'ats_blockers'),
        ('ATS bank status', 'ats_bank_status'),
        ('Latest alignment / coverage', 'ats_bank_score'),
    )):
        acl_k = ui.txt(lbl_txt, 'fieldlabel')
        acl_v = ui.txt('—')
        acl_v.setWordWrap(True)
        acl_v.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        ats_grid.addWidget(acl_k, idx_r, 0, Qt.AlignmentFlag.AlignTop)
        ats_grid.addWidget(acl_v, idx_r, 1)
        ats_fields[key] = acl_v
    acl.addLayout(ats_grid)
    ats_l.addWidget(ats_card)

    def _go_matching_settings():
        page.app._dice_settings_cat = 3
        page.app.navigate('dice', 'Settings')

    page.row(
        ats_l,
        page.btn('Compare / Test JD…', ic='layers', local=lambda: page.dialog('bank')),
        page.btn('Test matcher…', ic='search', local=lambda: page.dialog('matcher')),
        page.btn('Configure ATS rules…', ic='settings', local=_go_matching_settings),
    )
    ats_l.addStretch(1)
    ats_scroll.setWidget(ats_host)
    tabs.addTab(ats_scroll, 'Matching && ATS')

    # Tab 3: Evidence
    ev_scroll = QScrollArea()
    ev_scroll.setWidgetResizable(True)
    ev_scroll.setFrameShape(QFrame.Shape.NoFrame)
    ev_host, ev_l = ui.box(True, 8, (2, 4, 4, 4))

    def _ev_card(heading_txt: str):
        c = QFrame()
        c.setObjectName('metricCard')
        cl = ui.layout_for(c, True, (11, 8, 11, 8), 4)
        cl.addWidget(ui.txt(heading_txt, 'fieldlabel'))
        body = ui.txt('No recorded evidence yet.')
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        cl.addWidget(body)
        ev_l.addWidget(c)
        return body

    ev_mem_lbl = _ev_card('AI Learning Memory')
    ev_audit_lbl = _ev_card('Document Audit & Header Readiness')
    ev_sug_lbl = _ev_card('Captured Keyword Suggestions (requires résumé verification)')
    ev_l.addStretch(1)
    ev_scroll.setWidget(ev_host)
    tabs.addTab(ev_scroll, 'Evidence')

    insp_stack.addWidget(view_pane)

    # ── View 1: Intentional Add / Edit Form ──
    edit_pane, edit_l = ui.box(True, 8, (0, 0, 0, 0))
    eh_row, ehl = ui.box(False, 8)
    mode_banner_pill = ui.pill_label('Edit profile', 'blue', page.t)
    edit_dirty_pill = ui.pill_label('Saved', 'neutral', page.t)
    edit_banner_txt = ui.txt('', 'fieldlabel')
    edit_banner_txt.setWordWrap(True)
    ehl.addWidget(mode_banner_pill)
    ehl.addWidget(edit_dirty_pill)
    ehl.addWidget(edit_banner_txt, 1)
    edit_l.addWidget(eh_row)

    edit_file_row, efl = ui.box(False, 8)
    edit_file_badge = ui.pill_label('No file path', 'neutral', page.t)
    edit_file_hint = ui.txt('', 'hint')
    edit_file_hint.setWordWrap(True)
    efl.addWidget(edit_file_badge)
    efl.addWidget(edit_file_hint, 1)
    edit_l.addWidget(edit_file_row)

    page.form(edit_l, [('profile_name', 'Profile name', 'text')], 1)
    page.form(
        edit_l,
        [
            ('role_family', 'Role family', 'choice', ROLE_CHOICES),
            ('boost_mode', 'Boost level', 'choice', ['off', 'low', 'high', 'exact']),
        ],
        2,
    )
    page.fields['role_family'].setMinimumContentsLength(8)
    page.file_field(edit_l, 'file_path', 'Résumé file (.pdf or .docx)')
    page.fields['file_path'].setMinimumWidth(0)
    page.form(
        edit_l,
        [('unique_keywords', 'Priority skills', 'multiline'), ('keywords', 'General skills', 'multiline')],
        2,
    )
    page.form(edit_l, [('must_have', 'Must-have blockers (optional)', 'multiline')], 1)
    for kw_key, minh, maxh in (('unique_keywords', 46, 68), ('keywords', 46, 68), ('must_have', 38, 56)):
        page.fields[kw_key].setMinimumHeight(minh)
        page.fields[kw_key].setMaximumHeight(maxh)
        page.fields[kw_key].setMinimumWidth(0)

    edit_sk_summary = ui.txt('0 priority · 0 general · 0 must-have · Original documents on disk are never deleted.', 'hint')
    edit_sk_summary.setWordWrap(True)
    edit_l.addWidget(edit_sk_summary)

    def _save_payload():
        if state_ref['mode'] == 'edit' and state_ref['pinned_orig']:
            sel_payload = [dict(state_ref['pinned_orig'])]
        elif state_ref['mode'] == 'add':
            sel_payload = []
        else:
            sel_payload = r.selected()
        return {
            'fields': {k: v for k, v in page.values().items() if k in PROFILE_KEYS},
            'selected': sel_payload,
        }

    save_prof_btn = page.btn('Save profile', 'profile_save', 'save', 'primary', payload=_save_payload)
    autofill_btn = page.btn('AI auto-fill', 'profile_autofill', 'spark', payload=_save_payload)
    cancel_edit_btn = page.btn('Cancel', ic='x')
    page.row(edit_l, save_prof_btn, autofill_btn, cancel_edit_btn)
    edit_l.addStretch(1)
    insp_stack.addWidget(edit_pane)

    split.setStretchFactor(0, 54)
    split.setStretchFactor(1, 46)
    split.setSizes([640, 560])
    split.setMinimumHeight(445)
    page.body.addWidget(split, 1)

    # ── Synchronizers, Filtering, Chip Rendering & Mode State ──

    def _populate_chip_group(group_tuple, items: list[str]):
        flow_host, flow_l, plain_lbl, tone, empty_txt = group_tuple
        while flow_l.count():
            it = flow_l.takeAt(0)
            w = it.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        if not items:
            flow_host.hide()
            plain_lbl.setText(empty_txt)
            plain_lbl.show()
            return
        bg = page.t.get(tone + 'bg', page.t['neutralbg'])
        fg = page.t.get(tone, page.t['text'])
        border = page.t['line']
        shown_items = items[:75]
        for kw in shown_items:
            chip = QLabel(kw)
            chip.setTextFormat(Qt.TextFormat.PlainText)
            chip.setStyleSheet(
                f'background:{bg};color:{fg};border:1px solid {border};'
                f'border-radius:7px;padding:3px 9px;font-size:12px;font-weight:600;'
            )
            flow_l.addWidget(chip)
        if len(items) > 75:
            more = QLabel(f'+{len(items) - 75} more')
            more.setTextFormat(Qt.TextFormat.PlainText)
            more.setStyleSheet(
                f'background:{page.t["neutralbg"]};color:{page.t["muted"]};border:1px solid {border};'
                f'border-radius:7px;padding:3px 9px;font-size:12px;font-weight:600;'
            )
            flow_l.addWidget(more)
        flow_host.show()
        plain_lbl.setText(', '.join(items))
        plain_lbl.hide()

    def _update_shown_count(*_):
        meta = page.app.state['dice'].get('profiles_meta') or {}
        if isinstance(meta, dict) and meta.get('paged') and meta.get('total') is not None:
            total = int(meta['total'])
        else:
            total = len(r.model.rows)
        shown = proxy.rowCount()
        if not total:
            r.hint.setText('0 profiles loaded')
        elif shown == total:
            r.hint.setText(f'Showing all {total:,} profile(s)')
        else:
            r.hint.setText(f'Showing {shown:,} of {total:,} matching profile(s)')

    def _apply_filters(*_):
        rf_code = str(role_filter_cb.currentData() or '')
        st_code = str(status_filter_cb.currentData() or 'all')
        state_ref['role_filter'] = rf_code
        state_ref['status_filter'] = st_code
        _persist_ui_state()

        def _pred(row: dict) -> bool:
            if rf_code and str(row.get('role_code') or '') != rf_code:
                return False
            fs = str(row.get('file_status') or '').casefold()
            if st_code == 'verified':
                return fs in ('valid file', 'verified')
            if st_code == 'missing':
                return fs == 'missing file'
            if st_code == 'unchecked':
                return fs in ('file ok', 'not checked', '')
            return True

        proxy.filter_by(_pred)
        _update_shown_count()

    def _bank_match_for(row: dict):
        bank_rows = page.app.state['dice'].get('tables', {}).get('dialog_bank', [])
        pid = row.get('id')
        name = str(row.get('name') or '')
        for b in bank_rows:
            if pid not in (None, '') and str(b.get('id', '')) == str(pid):
                return b
            if name and str(b.get('name', '')) == name:
                return b
        return None

    def _audit_match_for(row: dict):
        audit_rows = page.app.state['dice'].get('tables', {}).get('dialog_audit', [])
        pid = row.get('id')
        name = str(row.get('name') or '')
        for a in audit_rows:
            if pid not in (None, '') and str(a.get('id', '')) == str(pid):
                return a
            if name and str(a.get('name', '')) == name:
                return a
        return None

    def _sync_responsive_mode():
        is_compact = page.width() > 0 and page.width() < compact_width
        if not is_compact:
            if split.orientation() != Qt.Orientation.Horizontal:
                split.setOrientation(Qt.Orientation.Horizontal)
            compact_bar.hide()
            back_to_lib_btn.hide()
            lib_pane.show()
            insp_scroll.show()
            lib_pane.setMinimumWidth(340)
            lib_pane.setMinimumHeight(280)
            insp_scroll.setMinimumWidth(380)
            insp_scroll.setMinimumHeight(340)
            split.setMinimumHeight(350)
            return

        # Compact laptop viewport: library-first master/detail instead of stacking two tall containers.
        compact_bar.show()
        lib_pane.setMinimumWidth(0)
        insp_scroll.setMinimumWidth(0)
        lib_pane.setMinimumHeight(285)
        insp_scroll.setMinimumHeight(250)
        split.setMinimumHeight(250)
        if state_ref['mode'] in ('edit', 'add'):
            state_ref['compact_panel'] = 'detail'
        show_detail = state_ref['compact_panel'] == 'detail'
        lib_pane.setVisible(not show_detail)
        insp_scroll.setVisible(show_detail)
        back_to_lib_btn.setVisible(show_detail and state_ref['mode'] == 'view')
        lib_view_btn.setChecked(not show_detail)
        det_view_btn.setChecked(show_detail)

    def _set_compact_panel(panel_name: str):
        state_ref['compact_panel'] = panel_name
        _persist_ui_state()
        _sync_responsive_mode()

    class _PageResizeWatcher(QObject):
        def eventFilter(self, obj, ev):
            if ev.type() in (QEvent.Type.Resize, QEvent.Type.Show):
                _sync_responsive_mode()
            return False

    _page_resize_watcher = _PageResizeWatcher(page)
    page.installEventFilter(_page_resize_watcher)

    def _render_inspector(row: dict | None):
        if not row:
            prof_title.setText('Select a résumé profile from the library')
            compact_sel_lbl.setText('Select a profile row to inspect details')
            det_view_btn.setEnabled(False)
            ui.set_pill_style(prof_id_pill, 'No selection', 'neutral', page.t)
            ui.set_pill_style(view_file_badge, '—', 'neutral', page.t)
            ui.set_pill_style(ats_head_pill, 'Bank: Not checked', 'neutral', page.t)
            edit_profile_btn.setEnabled(False)
            del_btn.setEnabled(False)
            relink_btn.hide()
            open_file_btn.setEnabled(False)
            copy_path_btn.setEnabled(False)
            full_path_toggle.setEnabled(False)
            full_path_box.setText('—')
            full_path_box.hide()
            for k in ov_fields:
                ov_fields[k].setText('—')
            qs_mem_lbl.setText('AI memory: —')
            qs_note.setText('Select a résumé profile from the library to inspect verified file status and ATS bank evidence.')
            _populate_chip_group(sk_uni_grp, [])
            _populate_chip_group(sk_gen_grp, [])
            _populate_chip_group(sk_mh_grp, [])
            ui.set_pill_style(sk_uni_pill, 'Priority: 0', 'blue', page.t)
            ui.set_pill_style(sk_gen_pill, 'General: 0', 'neutral', page.t)
            ui.set_pill_style(sk_mh_pill, 'Must-have: 0', 'amber', page.t)
            ui.set_pill_style(sk_tot_pill, 'Total unique: 0', 'green', page.t)
            for k in ats_fields:
                ats_fields[k].setText('—')
            ev_mem_lbl.setText('Select a profile to inspect AI learning memory.')
            ev_audit_lbl.setText('Run Audit files to inspect header location and extracted readiness.')
            ev_sug_lbl.setText('No profile selected.')
            return

        pid = row.get('id', '—')
        name = str(row.get('name') or 'Unnamed')
        boost = str(row.get('boost_mode') or 'off')
        f_status = str(row.get('file_status') or 'Missing file')
        f_kind = str(row.get('_file_kind') or 'neutral')
        f_hint = str(row.get('_file_hint') or f_status)
        fp = str(row.get('file_path') or '').strip()
        f_name = str(row.get('_file_name') or _approved_basename(fp) or 'No file')
        f_kb = row.get('_file_kb', 0)
        doc_type = str(row.get('_doc_type') or _doc_type_label(fp))

        uni = _as_kw_list(row.get('unique_keywords'))
        gen = _as_kw_list(row.get('keywords'))
        mh = _as_kw_list(row.get('must_have'))
        uniq_total = len({k.casefold() for k in (uni + gen + mh)})

        train_rows = page.app.state['dice'].get('tables', {}).get('training', [])
        tr = next((x for x in train_rows if str(x.get('id')) == str(pid)), None)
        bank_r = _bank_match_for(row)
        audit_r = _audit_match_for(row)

        prof_title.setText(name)
        compact_sel_lbl.setText(f'{name} · {f_status}')
        det_view_btn.setEnabled(True)
        ui.set_pill_style(prof_id_pill, f'ID #{pid}', 'blue', page.t)
        ui.set_pill_style(view_file_badge, f_status, f_kind, page.t)

        # Clearly separate bank readability checks ('Readable'/'Unreadable or missing') from JD match eligibility ('Eligible'/'Needs review').
        if bank_r:
            b_status = str(bank_r.get('status') or bank_r.get('Eligibility') or '').strip()
            has_jd_scores = any(bank_r.get(k) not in (None, '', '—') for k in ('score', 'coverage', 'confidence'))
            if has_jd_scores:
                b_label = f'JD Match: {b_status or "Tested"}'
                b_tone = 'green' if 'elig' in b_status.casefold() or 'pass' in b_status.casefold() else 'amber'
            else:
                b_label = f'Bank Index: {b_status or "Checked"}'
                b_tone = 'green' if 'read' in b_status.casefold() and 'unread' not in b_status.casefold() else 'red'
            ui.set_pill_style(ats_head_pill, b_label, b_tone, page.t)
        else:
            ui.set_pill_style(ats_head_pill, 'Bank: Not checked', 'neutral', page.t)

        edit_profile_btn.setEnabled(True)
        del_btn.setEnabled('profile_delete' in page.app.capabilities(page.bot))
        relink_btn.setVisible(f_status == 'Missing file' or not fp)

        file_is_real = bool(fp) and (not page.app.preview) and f_status == 'Valid file'
        open_file_btn.setEnabled(file_is_real)
        copy_path_btn.setEnabled(bool(fp))
        full_path_toggle.setEnabled(bool(fp))

        ov_fields['role_detail'].setText(str(row.get('role_detail') or row.get('role_display') or 'Auto-detect'))
        ov_fields['boost_display'].setText(boost)
        ov_fields['file_name'].setText(f_name)
        ov_fields['file_meta'].setText(f'{doc_type} · {f_kb:,} KB' if f_kb else f'{doc_type} · Size unavailable')
        ov_fields['file_status_detail'].setText(f_hint)
        full_path_box.setText(fp or 'No path configured')
        full_path_box.setVisible(bool(state_ref['show_full_path']) and bool(fp))
        ov_fields['skills_summary'].setText(f'{len(uni)} priority · {len(gen)} general · {len(mh)} must-have blocker(s)')

        mem_txt = f"{tr.get('samples', 0)} sample(s) ({tr.get('feedback', '0 manual · 0 auto')}) · Updated: {tr.get('updated', '—')}" if tr else '0 recorded samples yet'
        qs_mem_lbl.setText(f'AI memory: {tr.get("samples", 0) if tr else 0} sample(s)')
        if f_status == 'Missing file' or not fp:
            qs_note.setText('Missing file on disk. Use Re-link file… or Edit Profile to attach an existing résumé.')
        elif bank_r and any(bank_r.get(k) not in (None, '', '—') for k in ('score', 'coverage')):
            qs_note.setText(f"Test-JD eligibility: {bank_r.get('status') or 'Checked'} (Score {bank_r.get('score', '—')}). Not a global bank index status.")
        elif bank_r:
            qs_note.setText(f"ATS bank readability check: {bank_r.get('status') or 'Checked'}. Compare against a JD to test match eligibility.")
        elif page.app.preview:
            qs_note.setText('Preview fixture profile — disk verification and ATS indexing are disabled in offline preview.')
        else:
            qs_note.setText('File verified on disk. Run Check ATS bank files to test indexing or Compare / Test JD to check match eligibility.')

        ui.set_pill_style(sk_uni_pill, f'Priority: {len(uni)}', 'blue', page.t)
        ui.set_pill_style(sk_gen_pill, f'General: {len(gen)}', 'neutral', page.t)
        ui.set_pill_style(sk_mh_pill, f'Must-have: {len(mh)}', 'amber' if mh else 'neutral', page.t)
        ui.set_pill_style(sk_tot_pill, f'Total unique: {uniq_total}', 'green' if uniq_total else 'amber', page.t)
        _populate_chip_group(sk_uni_grp, uni)
        _populate_chip_group(sk_gen_grp, gen)
        _populate_chip_group(sk_mh_grp, mh)

        gmode = str(page.app.state['dice'].get('fields', {}).get('resume_selection_mode') or 'combined')
        ats_fields['ats_role'].setText(str(row.get('role_detail') or row.get('role_display') or 'Auto-detect'))
        ats_fields['ats_boost'].setText(boost)
        ats_fields['ats_mode'].setText(f"'{gmode}' (configure weights in Settings -> Résumé selection & matching)")
        ats_fields['ats_blockers'].setText(f"{len(mh)} blocker(s): {', '.join(mh)}" if mh else 'None (no strict must-have JD blockers configured)')
        if bank_r:
            b_status = str(bank_r.get('status') or bank_r.get('Eligibility') or 'Checked')
            has_jd_scores = any(bank_r.get(k) not in (None, '', '—') for k in ('score', 'coverage', 'confidence'))
            if has_jd_scores:
                ats_fields['ats_bank_status'].setText(f'Test-JD eligibility: {b_status}')
                ats_fields['ats_bank_score'].setText(
                    f"Score: {bank_r.get('score', '—')} · Coverage: {bank_r.get('coverage', '—')} · "
                    f"Readability: {bank_r.get('readability', '—')} · Confidence: {bank_r.get('confidence', '—')}"
                )
            else:
                ats_fields['ats_bank_status'].setText(f'Bank indexing / readability: {b_status}')
                ats_fields['ats_bank_score'].setText('No JD comparison run yet (run Compare / Test JD…)')
        else:
            ats_fields['ats_bank_status'].setText('Not checked yet — run Verify & Audit -> Check ATS bank files')
            ats_fields['ats_bank_score'].setText('No JD comparison run yet — run Compare & Test -> Compare / Test JD')

        ev_mem_lbl.setText(mem_txt)
        if audit_r:
            ev_audit_lbl.setText(
                f"File: {audit_r.get('file_status', f_status)} · Header location: {audit_r.get('location_status', 'Unchecked')} · "
                f"Keywords: {audit_r.get('keyword_status', '—')}"
            )
        else:
            ev_audit_lbl.setText('No audit run yet — open Verify & Audit -> Audit files to inspect header location and extracted keyword readiness.')

        sug_rows = [s for s in page.app.state['dice'].get('tables', {}).get('suggestions', []) if str(s.get('profile') or '') == name]
        if sug_rows:
            pending = sum(1 for s in sug_rows if str(s.get('status') or 'pending').casefold() == 'pending')
            top_kws = ', '.join(str(s.get('keyword') or '') for s in sug_rows[:8] if s.get('keyword'))
            ev_sug_lbl.setText(f'{len(sug_rows)} suggestion(s) ({pending} pending): {top_kws}')
        else:
            ev_sug_lbl.setText('No captured keyword suggestions for this profile.')

    def _update_edit_file_status(*_):
        fp = page.fields['file_path'].text().strip()
        if not fp:
            ui.set_pill_style(edit_file_badge, 'New profile' if state_ref['mode'] == 'add' else 'No file path', 'blue' if state_ref['mode'] == 'add' else 'red', page.t)
            edit_file_hint.setText('Choose a PDF or DOCX résumé file.')
        elif page.app.preview:
            ui.set_pill_style(edit_file_badge, 'Fixture file', 'blue', page.t)
            edit_file_hint.setText(fp)
        elif os.path.isfile(fp):
            base = _approved_basename(fp) or fp
            try:
                sz = max(1, os.path.getsize(fp) // 1024)
            except OSError:
                sz = 1
            ui.set_pill_style(edit_file_badge, 'File verified', 'green', page.t)
            edit_file_hint.setText(f'{base} ({sz:,} KB) · {Path(fp).parent}')
        else:
            ui.set_pill_style(edit_file_badge, 'Missing file', 'red', page.t)
            edit_file_hint.setText(f'File not found on disk: {fp}')

    def _update_edit_skill_counts(*_):
        u_n = len(_as_kw_list(page.fields['unique_keywords'].toPlainText()))
        g_n = len(_as_kw_list(page.fields['keywords'].toPlainText()))
        m_n = len(_as_kw_list(page.fields['must_have'].toPlainText()))
        edit_sk_summary.setText(f'{u_n} priority · {g_n} general · {m_n} must-have · Original documents on disk are never deleted.')

    def _sync_edit_dirty_pill():
        dirty = bool(set(page._dirty_fields) & set(PROFILE_KEYS))
        if dirty:
            ui.set_pill_style(edit_dirty_pill, 'Unsaved edits', 'amber', page.t)
        else:
            ui.set_pill_style(edit_dirty_pill, 'No unsaved edits', 'neutral', page.t)

    page._dirty_callbacks.append(_sync_edit_dirty_pill)

    def _enter_add_mode():
        state_ref['mode'] = 'add'
        state_ref['pinned_id'] = None
        state_ref['pinned_orig'] = None
        state_ref['last_selected_id'] = None
        state_ref['compact_panel'] = 'detail'
        _persist_ui_state()
        r.view.clearSelection()
        page.clear_fields(PROFILE_KEYS)
        page.load_fields({'role_family': '', 'boost_mode': 'off'}, force=True)
        page.clear_dirty(PROFILE_KEYS)
        ui.set_pill_style(mode_banner_pill, 'Add Profile', 'blue', page.t)
        edit_banner_txt.setText('Creating a new résumé profile. Attach a local PDF/DOCX file and enter skills before clicking Save profile.')
        insp_stack.setCurrentIndex(1)
        _sync_responsive_mode()
        _update_edit_file_status()
        _update_edit_skill_counts()
        _sync_edit_dirty_pill()
        _render_inspector(None)

    def _enter_edit_mode():
        sel = r.selected()
        if not sel:
            return
        row = dict(sel[0])
        pid = row.get('id')
        state_ref['mode'] = 'edit'
        state_ref['pinned_id'] = pid
        state_ref['pinned_orig'] = dict(row)
        state_ref['compact_panel'] = 'detail'
        _persist_ui_state()
        load_map = dict(row)
        load_map['profile_name'] = row.get('name', '')
        load_map.setdefault('role_family', '')
        if load_map['role_family'] == 'auto':
            load_map['role_family'] = ''
        page.load_fields(load_map, force=True)
        page.clear_dirty(PROFILE_KEYS)
        ui.set_pill_style(mode_banner_pill, f'Edit Profile #{pid}', 'amber', page.t)
        edit_banner_txt.setText(f"Editing '{row.get('name', 'Unnamed')}'. Saving updates stable ID #{pid} while preserving evidence.")
        insp_stack.setCurrentIndex(1)
        _sync_responsive_mode()
        _update_edit_file_status()
        _update_edit_skill_counts()
        _sync_edit_dirty_pill()

    def _cancel_edit():
        if set(page._dirty_fields) & set(PROFILE_KEYS):
            if QMessageBox.question(
                page,
                'Discard profile edits?',
                'Discard unsaved edits to this résumé profile?',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            ) != QMessageBox.StandardButton.Yes:
                return
        orig = state_ref.get('pinned_orig')
        state_ref['mode'] = 'view'
        state_ref['pinned_id'] = None
        _persist_ui_state()
        if isinstance(orig, dict):
            load_map = dict(orig)
            load_map['profile_name'] = orig.get('name', '')
            load_map.setdefault('role_family', '')
            page.load_fields(load_map, force=True)
        else:
            page.clear_fields(PROFILE_KEYS)
        page.clear_dirty(PROFILE_KEYS)
        insp_stack.setCurrentIndex(0)
        _sync_responsive_mode()
        sel = r.selected()
        _render_inspector(sel[0] if sel else None)

    def _on_profile_saved():
        state_ref['mode'] = 'view'
        state_ref['pinned_id'] = None
        state_ref['pinned_orig'] = None
        _persist_ui_state()
        page.clear_dirty(PROFILE_KEYS, state_text='Saved')
        insp_stack.setCurrentIndex(0)
        _sync_responsive_mode()
        sel = r.selected()
        if sel:
            _render_inspector(sel[0])

    # Both contracts connected: host calls _on_profile_saved ONLY on confirmed profile_save ok=True.
    page._on_profile_saved = _on_profile_saved
    page.finish_profile_edit = _on_profile_saved

    # Single-pass enrichment hook so large libraries avoid double resets & disk polling.
    _orig_set_rows = r.set_rows
    _preview_flag = lambda: bool(page.app.preview)

    def _enriched_set_rows(rows):
        cache: dict[str, tuple[str, str, str, str, int, str]] = {}
        is_prev = _preview_flag()
        enriched = [_resolve_profile_metadata(row, cache, is_prev) for row in (rows or [])]
        _orig_set_rows(enriched)
        _apply_col_widths()
        _update_health_pills()
        _update_shown_count()

    r.set_rows = _enriched_set_rows

    def _update_health_pills():
        rows = r.model.rows
        meta = page.app.state['dice'].get('profiles_meta') or {}
        if isinstance(meta, dict) and meta.get('paged') and meta.get('total') is not None:
            total = int(meta['total'])
        else:
            total = len(rows)

        sum_vals['total'].setText(f'{total:,}' if rows or total else '0')
        if not total:
            sum_vals['verified'].setText('0')
            sum_vals['missing'].setText('0')
            sum_vals['indexed'].setText('Not checked')
            sum_subs['indexed'].setText('ATS Bank · 0 checked')
            return

        if page.app.preview:
            sum_vals['verified'].setText('Preview')
            sum_vals['missing'].setText('—')
        else:
            missing = sum(1 for row in rows if row.get('file_status') == 'Missing file')
            verified = sum(1 for row in rows if row.get('file_status') in ('Valid file', 'Verified'))
            sum_vals['verified'].setText(f'{verified:,}')
            sum_vals['missing'].setText(f'{missing:,}')

        bank_rows = page.app.state['dice'].get('tables', {}).get('dialog_bank', [])
        if bank_rows:
            checked = len(bank_rows)
            has_jd_scores = any(any(b.get(k) not in (None, '', '—') for k in ('score', 'coverage', 'confidence')) for b in bank_rows)
            scope = f'{checked:,} / {total:,} checked' if checked != total else f'all {checked:,} checked'
            if has_jd_scores:
                elig = sum(1 for b in bank_rows if str(b.get('status') or b.get('Eligibility') or '').strip().casefold() == 'eligible')
                sum_vals['indexed'].setText(f'{elig:,} / {checked:,} eligible')
                sum_subs['indexed'].setText(f'Last JD Test ({scope})')
            else:
                readable = sum(1 for b in bank_rows if 'read' in str(b.get('status') or '').casefold() and 'unread' not in str(b.get('status') or '').casefold())
                sum_vals['indexed'].setText(f'{readable:,} / {checked:,} readable')
                sum_subs['indexed'].setText(f'Bank Readability ({scope})')
        else:
            sum_vals['indexed'].setText('Not checked')
            sum_subs['indexed'].setText(f'ATS Bank · 0 / {total:,} checked')

    def update_bank_health(patch=None):
        if isinstance(patch, dict) and patch:
            tables = patch.get('tables') or {}
            if not ({'profiles', 'training', 'dialog_bank', 'dialog_audit', 'suggestions'} & set(tables.keys())):
                return
        _update_health_pills()
        _update_shown_count()
        sel = r.selected()
        if sel:
            row = sel[0]
            _render_inspector(row)
            if state_ref['mode'] == 'edit' and str(state_ref['pinned_id']) == str(row.get('id')):
                state_ref['pinned_orig'] = dict(row)

    def selected(*_):
        s = r.selected()
        if not s:
            if state_ref['mode'] == 'view':
                state_ref['last_selected_id'] = None
                _persist_ui_state()
                _render_inspector(None)
            return
        row = dict(s[0])
        new_id = row.get('id')
        same_id = (new_id == state_ref.get('last_selected_id'))
        has_dirty_edits = bool(set(page._dirty_fields) & set(PROFILE_KEYS))
        state_ref['last_selected_id'] = new_id
        _persist_ui_state()

        # Never leave Add/Edit mode or overwrite unsaved form inputs on background snapshots, sorting, or theme rebuilds.
        if state_ref['mode'] in ('edit', 'add'):
            if state_ref['mode'] == 'edit' and str(new_id) == str(state_ref.get('pinned_id')):
                state_ref['pinned_orig'] = dict(row)
                _persist_ui_state()
            return

        if has_dirty_edits and same_id:
            _render_inspector(row)
            return

        if not same_id:
            state_ref['mode'] = 'view'
            state_ref['pinned_id'] = None
            state_ref['pinned_orig'] = dict(row)
            _persist_ui_state()
            insp_stack.setCurrentIndex(0)

        load_map = dict(row)
        load_map['profile_name'] = row.get('name', '')
        load_map.setdefault('role_family', '')
        if load_map['role_family'] == 'auto':
            load_map['role_family'] = ''
        page.load_fields(load_map, force=True)
        page.clear_dirty(PROFILE_KEYS)
        _render_inspector(row)
        _update_edit_file_status()
        _update_edit_skill_counts()

    def _on_tab_changed(idx: int):
        state_ref['tab_idx'] = idx
        _persist_ui_state()

    tabs.currentChanged.connect(_on_tab_changed)
    role_filter_cb.currentIndexChanged.connect(_apply_filters)
    status_filter_cb.currentIndexChanged.connect(_apply_filters)
    lib_view_btn.clicked.connect(lambda: _set_compact_panel('library'))
    det_view_btn.clicked.connect(lambda: _set_compact_panel('detail'))
    back_to_lib_btn.clicked.connect(lambda: _set_compact_panel('library'))
    r.view.doubleClicked.connect(lambda *_: _set_compact_panel('detail') if page.width() < compact_width else None)
    add_btn.clicked.connect(_enter_add_mode)
    edit_profile_btn.clicked.connect(_enter_edit_mode)
    cancel_edit_btn.clicked.connect(_cancel_edit)
    page.fields['file_path'].textChanged.connect(_update_edit_file_status)
    for kw_key in ('unique_keywords', 'keywords', 'must_have'):
        page.fields[kw_key].textChanged.connect(_update_edit_skill_counts)
    r.search.textChanged.connect(_update_shown_count)
    r.view.selectionModel().selectionChanged.connect(selected)
    page._handlers['profiles_health'] = update_bank_health

    # Restore UI state across theme toggles
    if 0 <= int(state_ref['tab_idx']) < tabs.count():
        tabs.setCurrentIndex(int(state_ref['tab_idx']))
    rf_idx = role_filter_cb.findData(state_ref['role_filter'])
    if rf_idx >= 0:
        role_filter_cb.setCurrentIndex(rf_idx)
    sf_idx = status_filter_cb.findData(state_ref['status_filter'])
    if sf_idx >= 0:
        status_filter_cb.setCurrentIndex(sf_idx)
    if state_ref['mode'] in ('edit', 'add'):
        if state_ref['mode'] == 'add':
            ui.set_pill_style(mode_banner_pill, 'Add Profile', 'blue', page.t)
            edit_banner_txt.setText('Creating a new résumé profile. Attach a local PDF/DOCX file and enter skills before clicking Save profile.')
        else:
            ui.set_pill_style(mode_banner_pill, f"Edit Profile #{state_ref.get('pinned_id')}", 'amber', page.t)
            orig_name = (state_ref.get('pinned_orig') or {}).get('name', 'Unnamed')
            edit_banner_txt.setText(f"Editing '{orig_name}'. Saving updates stable ID #{state_ref.get('pinned_id')} while preserving evidence.")
        insp_stack.setCurrentIndex(1)

    _sync_responsive_mode()
    update_bank_health()
    _render_inspector(None)



# ── Page 4: Job Outcomes ─────────────────────────────────────────────────────


def build_dice_outcomes(page) -> None:
    """Build searchable Job Outcomes database with summary pills, details, and safe retry guardrails."""
    ui = _ui()

    # Clickable outcome summary filter strip
    sum_row, sl = ui.box(False, 6)
    outcome_pills: dict[str, QPushButton] = {}
    outcome_labels = (
        ('all', 'All'),
        ('applied', 'Applied'),
        ('needs_review', 'Needs review'),
        ('blocked', 'Blocked'),
        ('unconfirmed', 'Unconfirmed'),
        ('skipped', 'Skipped'),
        ('already_applied', 'Already applied'),
        ('failed', 'Failed'),
    )

    def _filter_to(key: str):
        cb = page.fields['outcome_filter']
        idx = cb.findData(key)
        if idx >= 0:
            cb.setCurrentIndex(idx)

    for key, lbl in outcome_labels:
        p = QPushButton(f'{lbl}: 0')
        p.setCursor(Qt.CursorShape.PointingHandCursor)
        p.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        p.clicked.connect(lambda _=False, k=key: _filter_to(k))
        outcome_pills[key] = p
        sl.addWidget(p)
    sl.addStretch(1)
    page.body.addWidget(sum_row)

    f, l = page.panel(
        'Recorded application outcomes',
        'database',
        [
            page.btn('Refresh', 'outcomes_refresh', 'refresh'),
            page.btn('Review held items…', ic='alert', local=lambda: page.dialog('review')),
            page.btn('Unanswered questions…', local=lambda: page.dialog('questions')),
            page.btn('Retry answered jobs', 'retry_answered', confirm='Revalidate jobs whose unanswered questions are now answered?'),
        ],
    )
    frow, fl = ui.box(False, 10)
    fl.addWidget(page.field('outcome_filter', 'Filter by outcome', 'choice', [(lbl, k) for k, lbl in outcome_labels]))
    r = ui.Records(ui.DICE_COLS + [('Résumé', 'resume'), ('ATS evidence', 'ats_score'), ('Recorded', 'recorded_at')], page.t)
    page.tables['outcomes'] = r
    r.search.setPlaceholderText('Search job title, company, location, résumé, or reason…')
    fl.addWidget(r.search, 1, Qt.AlignmentFlag.AlignBottom)
    l.addWidget(frow)
    r.setMinimumHeight(250)
    l.addWidget(r, 1)

    # Structured detail & safe-retry inspector
    det_box = QFrame()
    det_box.setObjectName('metricCard')
    dl = ui.layout_for(det_box, True, (12, 10, 12, 10), 6)
    det_hdr, dhl = ui.box(False, 8)
    det_title = ui.txt('Select an outcome row to inspect details and retry eligibility', 'section')
    det_title.setWordWrap(True)
    det_pill = ui.pill_label('No selection', 'neutral', page.t)
    def _open_selected_url():
        sel = r.selected()
        u = str((sel[0] if sel else {}).get('job_url') or '').strip()
        if u.startswith(('http://', 'https://')):
            import webbrowser
            webbrowser.open(u)

    open_url_btn = page.btn('Open job URL', ic='search', local=_open_selected_url)
    open_url_btn.setEnabled(False)
    dhl.addWidget(det_title, 1)
    dhl.addWidget(det_pill)
    dhl.addWidget(open_url_btn)
    dl.addWidget(det_hdr)

    detail = QPlainTextEdit()
    detail.setObjectName('logView')
    detail.setReadOnly(True)
    detail.setMaximumHeight(96)
    detail.setPlaceholderText('Full résumé choice, timestamp, match/skip reason, and recorded URL appear here…')
    dl.addWidget(detail)

    l.addWidget(det_box)
    page.row(
        l,
        page.btn(
            'Retry eligible selected',
            'retry_selected',
            'play',
            'primary',
            payload=lambda: {'selected': r.selected(), 'fields': page.values()},
            confirm='Revalidate selected records? Confirmed Applied and Unconfirmed outcomes never replay automatically.',
        ),
        page.btn('Open Applied.xlsx', 'export_applied', 'file'),
        page.btn('Open Not Applied.xlsx', 'export_not_applied', 'file'),
        page.btn('Open Excluded.xlsx', 'export_excluded', 'file'),
    )
    page.body.addWidget(f, 1)

    def sync_outcomes(_patch=None):
        rows = r.model.rows
        counts = {k: 0 for k in outcome_pills}
        counts['all'] = len(rows)
        for x in rows:
            oc = str(x.get('outcome', '')).strip().lower().replace(' ', '_')
            if oc in counts:
                counts[oc] += 1
        label_map = dict(outcome_labels)
        for k, p in outcome_pills.items():
            kind = ui.status_kind(label_map[k]) if counts[k] and k != 'all' else 'neutral'
            bg = page.t.get(kind + 'bg', page.t['neutralbg'])
            fg = page.t.get(kind, page.t['muted'])
            p.setText(f'{label_map[k]}: {counts[k]}')
            p.setStyleSheet(
                f'QPushButton {{background:{bg};color:{fg};border:1px solid {page.t["line"]};'
                f'border-radius:10px;padding:3px 10px;min-height:24px;font-size:12px;font-weight:650;}}'
                f'QPushButton:hover {{border:1px solid {fg};}}'
            )

    def on_select(*_):
        sel = r.selected()
        if not sel:
            det_title.setText('Select an outcome row to inspect details and retry eligibility')
            ui.set_pill_style(det_pill, 'No selection', 'neutral', page.t)
            open_url_btn.setEnabled(False)
            detail.clear()
            return
        x = sel[0]
        oc = str(x.get('outcome') or '—')
        oc_cf = oc.strip().lower().replace(' ', '_')
        det_title.setText(f"{x.get('title') or 'Unknown'}  @  {x.get('company') or '—'} ({x.get('location') or '—'})")
        ui.set_pill_style(det_pill, oc.replace('_', ' ').title(), ui.status_kind(oc), page.t)
        u = str(x.get('job_url') or '').strip()
        open_url_btn.setEnabled(u.startswith(('http://', 'https://')))
        guard_note = (
            'Confirmed / terminal — protected from replay.' if oc_cf in ('applied', 'already_applied', 'skipped') else
            'Unconfirmed — verify Dice Applied Jobs first; automatic retry stays blocked.' if oc_cf == 'unconfirmed' else
            'Pre-submit hold / retry candidate — verify cause via Review held items… or Retry eligible selected.'
        )
        detail.setPlainText('\n'.join([
            f"Résumé: {x.get('resume') or '—'}   |   Recorded: {x.get('recorded_at') or '—'}",
            f"Reason / Evidence: {x.get('reason') or x.get('ats_score') or '—'}",
            f"Safety status: {guard_note}",
            f"URL: {u or '—'}",
        ]))

    def on_filter_changed(*_):
        if page._hydrating or page.app.preview:
            return
        if 'outcomes_refresh' in page.app.capabilities('dice'):
            try:
                page.dispatch('outcomes_refresh')
            except Exception:
                pass

    page.fields['outcome_filter'].currentIndexChanged.connect(on_filter_changed)
    r.view.selectionModel().selectionChanged.connect(on_select)
    page._handlers['outcomes_meta'] = sync_outcomes
    sync_outcomes()


# ── Page 5: AI Training ──────────────────────────────────────────────────────


def build_dice_ai_training(page) -> None:
    """Organize profile memory, JD fit advisor, unanswered questions, and explicit answers."""
    ui = _ui()
    stack, _tabs, _activate = _build_subtabs(
        page,
        page.body,
        [
            ('Profile Memory & Fit Advisor', 'spark'),
            ('Form Questions & Explicit Answers', 'check'),
        ],
    )

    # Tab 0: Profile Memory & JD Evaluator
    t0 = QWidget()
    t0_l = ui.layout_for(t0, True, (0, 2, 0, 0), 10)
    f, l = page.panel('Evaluate & train on a job description', 'spark')
    page.row(
        l,
        page._profile_picker('target_profile_id', 'Select profile'),
        page.field('target_profile_id', 'Target profile ID', 'text', None, 'Auto-filled by Analyze JD or picker.'),
    )
    page.form(l, [('training_jd', 'Job description / requirements', 'multiline')], 1)
    page.fields['training_jd'].setMinimumHeight(90)
    page.row(
        l,
        page.btn('Analyze JD', 'training_analyze', 'search', 'primary'),
        page.btn('AI Fit Advisor', 'training_ai_advice', 'spark'),
        page.btn('Train on sample', 'train_sample'),
        page.btn('Approve match', 'training_approve', 'check'),
        page.btn('Not a fit', 'training_reject', 'x'),
    )
    t0_l.addWidget(f)

    split = QSplitter(Qt.Orientation.Horizontal)
    af, al = page.panel('AI Fit & Gap Advisor (read-only)', 'spark')
    al.addWidget(ui.txt('Powered by Gemini 4 Hydrogen (Free tier) with Groq fallback. Never edits résumé files or bypasses ATS safety gates.', 'hint'))
    adv = QPlainTextEdit()
    adv.setObjectName('logView')
    adv.setReadOnly(True)
    adv.setMinimumHeight(175)
    adv.setPlaceholderText('Paste a job description above and click AI Fit Advisor to inspect matching strengths, skill gaps, and talking points…')
    page.fields['training_ai_advice'] = adv
    al.addWidget(adv, 1)
    split.addWidget(af)

    tf, tl = page.panel(
        'Profile memory',
        'database',
        [
            page.btn('Refresh', 'training_refresh', 'refresh'),
            page.btn('Reset selected', 'training_reset', 'alert', confirm='Reset selected profile training?'),
            page.btn('Reset all', 'learning_reset', kind='danger', confirm='Clear all AI learning history across all profiles?'),
        ],
    )
    tr_tbl = ui.Records(
        [('Profile', 'name'), ('Samples', 'samples'), ('Feedback', 'feedback'), ('Last updated', 'updated')],
        page.t,
    )
    page.tables['training'] = tr_tbl
    tr_tbl.setMinimumHeight(175)
    tl.addWidget(tr_tbl, 1)
    split.addWidget(tf)
    split.setSizes([540, 560])
    t0_l.addWidget(split, 1)
    stack.addWidget(t0)

    # Tab 1: Form Questions & Explicit Answers
    t1 = QWidget()
    t1_l = ui.layout_for(t1, True, (0, 2, 0, 0), 10)
    qf, ql = page.panel(
        'Unanswered form questions & review integration',
        'alert',
        [
            page.btn('Open Unanswered Questions Queue…', ic='check', kind='primary', local=lambda: page.dialog('questions')),
            page.btn('Review held items…', ic='alert', local=lambda: page.dialog('review')),
        ],
    )
    qhint = ui.txt(
        'Questions that blocked Easy Apply submissions are captured in your Unanswered Questions Queue. '
        'Reviewing or saving an answer resolves matching held jobs for future Dice runs automatically.',
        'hint',
    )
    qhint.setWordWrap(True)
    ql.addWidget(qhint)
    t1_l.addWidget(qf)

    ans_tbl = page.table_section(
        'Saved explicit application answers (synced with Settings)',
        'answers',
        [('Question pattern', 'pattern'), ('Answer', 'answer'), ('Source', 'source')],
        [('Delete selected', 'answer_delete', 'Delete selected answer mapping?')],
        ic='file',
    )
    ans_tbl.setMinimumHeight(185)
    page.section(
        'Add or update explicit answer',
        'file',
        [('question_pattern', 'Question pattern (lowercase)', 'text'), ('answer_text', 'Your truthful answer', 'multiline')],
        [('Save explicit answer', 'answer_save', 'save', 'primary')],
        cols=1,
    )
    page.fields['answer_text'].setMinimumHeight(60)
    page.fields['answer_text'].setMaximumHeight(82)
    t1_l.addStretch(1)
    stack.addWidget(t1)
    # Re-parent the two appended panels in their natural order (Saved table first, Add form second).
    moved = []
    for _ in range(2):
        it = page.body.takeAt(page.body.count() - 1)
        if it and it.widget():
            moved.append(it.widget())
    for w_panel in reversed(moved):
        t1_l.insertWidget(t1_l.count() - 1, w_panel)

    ans_tbl.view.selectionModel().selectionChanged.connect(
        lambda *_: page.load_fields(
            {
                'question_pattern': ans_tbl.selected()[0].get('pattern', ''),
                'answer_text': ans_tbl.selected()[0].get('answer', ''),
            },
            force=True,
        ) if ans_tbl.selected() else None
    )


# ── Page 6: AI & Keys ────────────────────────────────────────────────────────


def build_dice_ai_keys(page) -> None:
    """Build provider-aware AI & Keys workspace with model details, masked keys, and scanner."""
    ui = _ui()
    keys_pill = ui.pill_label('Keys: checking…', 'neutral', page.t)
    scan_pill = ui.pill_label('Weekly scan: never', 'neutral', page.t)
    rot_pill = ui.pill_label('Rotation: random', 'blue', page.t)

    kf, kl = page.panel('Provider configuration, models & masked credentials', 'key', [keys_pill, rot_pill, scan_pill])
    knote = ui.txt(
        'All API keys are encrypted at rest and masked in UI/logs. Fast JSON/keyword tasks use Groq (openai/gpt-oss-20b) and Gemini (gemini-3.5-flash-lite); '
        'JD Fit & Gap Advisor uses Gemini 4 Hydrogen (gemini-4-hydrogen) with automatic failover.',
        'hint',
    )
    knote.setWordWrap(True)
    kl.addWidget(knote)

    split = QSplitter(Qt.Orientation.Horizontal)
    left, ll = ui.box(True, 8, (0, 0, 8, 0))
    keys_tbl = ui.Records([('Provider', 'provider'), ('Name', 'name'), ('Masked key', 'masked'), ('Status', 'status')], page.t)
    page.tables['keys'] = keys_tbl
    keys_tbl.setMinimumHeight(165)
    keys_tbl.setMaximumHeight(195)
    ll.addWidget(keys_tbl, 1)
    page.row(
        ll,
        page.btn('Verify selected / all', 'key_test', 'check'),
        page.btn('Remove selected', 'key_remove', 'x', 'danger', payload=lambda: {'selected': keys_tbl.selected()}, confirm='Remove selected API key?'),
    )
    split.addWidget(left)

    right, rl = ui.box(True, 8, (12, 0, 0, 0))
    rl.addWidget(ui.txt('Add or rotate provider key', 'section'))
    prov_hint = ui.txt('Groq keys start with gsk_… and power fast extraction / question disambiguation (openai/gpt-oss-20b).', 'hint')
    prov_hint.setWordWrap(True)
    page.form(
        rl,
        [
            ('provider', 'Provider', 'choice', ['groq', 'gemini']),
            ('key_name', 'Key label', 'text'),
            ('api_key', 'API key (masked on save)', 'secret'),
            ('key_rotation_mode', 'Rotation strategy', 'choice', ['random', 'round_robin', 'primary']),
        ],
        2,
    )
    rl.addWidget(prov_hint)
    page.row(
        rl,
        page.btn('Save & add key', 'key_add', 'save', 'primary'),
        page.btn('Verify entered key', 'key_test', 'check'),
        page.btn('Save rotation', 'save_settings', 'save'),
    )
    rl.addStretch(1)
    split.addWidget(right)
    split.setSizes([560, 480])
    kl.addWidget(split)
    page.body.addWidget(kf)

    def _sync_provider_hint(*_):
        pv = str(page.fields['provider'].currentData() or page.fields['provider'].currentText() or 'groq').strip().lower()
        if pv == 'gemini':
            page.fields['api_key'].setPlaceholderText('AIza… (Google AI Studio free-tier key)')
            prov_hint.setText('Gemini powers gemini-3.5-flash-lite (JSON extraction) and gemini-4-hydrogen (JD Fit Advisor) with zero-store calls.')
        else:
            page.fields['api_key'].setPlaceholderText('gsk_… (Groq Console key)')
            prov_hint.setText('Groq powers openai/gpt-oss-20b (fallbacks: gpt-oss-120b, qwen3.8-27b) and shares fallback with Nvoids extraction.')

    page.fields['provider'].currentIndexChanged.connect(_sync_provider_hint)
    _sync_provider_hint()

    scan_state_pill = ui.pill_label('Scanner idle', 'neutral', page.t)
    sf, sl = page.panel('Keyword discovery & weekly schedule', 'tag', [scan_state_pill])
    scan_detail = ui.txt('Click a scan button to extract missing keywords into Scan results below (progress also appears in Logs and Inference activity).', 'hint')
    scan_detail.setWordWrap(True)
    sl.addWidget(scan_detail)
    page.row(
        sl,
        page._profile_picker('scan_profile_id', 'Select résumé to scan'),
        page.field('scan_profile_id', 'Target profile ID', 'text'),
        page.field('auto_scan_enabled', 'Save suggestions from weekly scans', 'bool'),
    )
    page.row(
        sl,
        page.btn('Scan selected résumé', 'scan_selected', 'search'),
        page.btn('Scan all résumés', 'scan_all', 'layers'),
        page.btn('Run weekly scan now', 'scan_weekly', 'refresh'),
        page.btn('Save scanner preferences', 'save_settings', 'save'),
    )
    page.body.addWidget(sf)

    inf_split = QSplitter(Qt.Orientation.Horizontal)
    inf_f, inf_l = page.panel('Inference activity', 'pulse', [page.btn('Refresh', 'inference_refresh', 'refresh')])
    inf_tbl = ui.Records([('Provider', 'provider'), ('Calls', 'calls'), ('Errors', 'errors'), ('Status', 'status')], page.t)
    page.tables['inference'] = inf_tbl
    inf_tbl.setMinimumHeight(140)
    inf_l.addWidget(inf_tbl, 1)
    inf_split.addWidget(inf_f)

    sr_f, sr_l = page.panel(
        'Scan results',
        'tag',
        [page.btn('View raw scan', 'scan_raw', 'file'), page.btn('Save suggestions', 'scan_save', 'save', 'primary')],
    )
    sr_tbl = ui.Records([('Profile', 'profile'), ('Keyword', 'keyword'), ('Reason', 'reason')], page.t)
    page.tables['scan_results'] = sr_tbl
    sr_tbl.setMinimumHeight(140)
    sr_l.addWidget(sr_tbl, 1)
    inf_split.addWidget(sr_f)
    inf_split.setSizes([500, 560])
    page.body.addWidget(inf_split, 1)

    def sync_keys(_patch=None):
        rows = keys_tbl.model.rows
        ui.set_pill_style(keys_pill, f'{len(rows)} key(s) configured' if rows else 'No keys configured', 'green' if rows else 'amber', page.t)
        rot = str(page.fields['key_rotation_mode'].currentData() or page.fields['key_rotation_mode'].currentText() or 'random')
        ui.set_pill_style(rot_pill, f'Rotation: {rot}', 'blue', page.t)
        ts = page.app.state['dice'].get('fields', {}).get('last_auto_scan_timestamp')
        ui.set_pill_style(scan_pill, f'Last weekly scan: {str(ts).replace("T", " ")[:16]}' if ts else 'Weekly scan: not run yet', 'blue' if ts else 'neutral', page.t)
        sm = page.app.state['dice'].get('scan_meta') or {}
        if sm:
            ui.set_pill_style(scan_state_pill, str(sm.get('state') or 'Scanner idle'), str(sm.get('kind') or 'neutral'), page.t)
            if sm.get('detail'):
                scan_detail.setText(str(sm['detail']))

    page._handlers['keys_meta'] = sync_keys
    sync_keys()


# ── Page 7: Keyword Suggestions ──────────────────────────────────────────────


def build_dice_suggestions(page) -> None:
    """Build prioritized Keyword Suggestions workspace with live status filters & formatted evidence."""
    ui = _ui()
    count_pill = ui.pill_label('0 suggestions loaded', 'neutral', page.t)
    f, l = page.panel(
        'Saved keyword suggestions',
        'tag',
        [
            count_pill,
            page.btn('Search / Refresh', 'suggestions_refresh', 'refresh'),
            page.btn('Previous page', 'suggestions_previous'),
            page.btn('Next page', 'suggestions_next'),
        ],
    )
    frow, fl = ui.box(False, 10)
    fl.addWidget(
        page.field(
            'suggestion_status',
            'Review status',
            'choice',
            [('Pending review', 'pending'), ('Reviewed', 'reviewed'), ('Dismissed', 'dismissed'), ('All statuses', 'all')],
        )
    )
    r = ui.Records([('Keyword', 'keyword'), ('Profile', 'profile'), ('Source', 'source'), ('Company', 'company'), ('Status', 'status'), ('Captured', 'created')], page.t)
    page.tables['suggestions'] = r
    page.fields['suggestions_query'] = r.search
    r.search.setPlaceholderText('Filter or press Enter to search database (keyword, profile, company)…')
    r.search.returnPressed.connect(lambda: page.dispatch('suggestions_refresh'))
    fl.addWidget(r.search, 1, Qt.AlignmentFlag.AlignBottom)
    l.addWidget(frow)
    r.setMinimumHeight(250)
    l.addWidget(r, 1)
    page.row(
        l,
        page.btn('Mark reviewed', 'suggestions_review', 'check', 'primary', payload=lambda: {'selected': r.selected(), 'fields': page.values()}),
        page.btn('Dismiss', 'suggestions_dismiss', 'x', payload=lambda: {'selected': r.selected(), 'fields': page.values()}),
        page.btn('Restore pending', 'suggestions_restore', 'refresh', payload=lambda: {'selected': r.selected(), 'fields': page.values()}),
    )
    page.body.addWidget(f, 1)

    df, dl = page.panel('Selected suggestion evidence & résumé check', 'file', [page.btn('Verify against Résumés…', local=lambda: page.app.navigate('dice', 'Résumés'))])
    ev_box = QPlainTextEdit()
    ev_box.setObjectName('logView')
    ev_box.setReadOnly(True)
    ev_box.setMaximumHeight(115)
    ev_box.setPlaceholderText('Select a suggestion above to inspect its source JD, target profile, company, and verification rule…')
    dl.addWidget(ev_box)
    page.row(
        dl,
        page.btn(
            'Copy selected keyword(s)',
            local=lambda: QApplication.clipboard().setText('\n'.join(str(x.get('keyword', '')) for x in r.selected())),
        ),
    )
    page.body.addWidget(df)

    def _on_select(*_):
        sel = r.selected()
        if not sel:
            ev_box.clear()
            return
        lines = []
        for x in sel[:5]:
            lines.append(
                f"Keyword: {x.get('keyword') or '—'}   |   Target profile: {x.get('profile') or '—'}   |   Status: {x.get('status') or 'Pending'}\n"
                f"Source: {x.get('source') or '—'}   |   Company: {x.get('company') or '—'}   |   Captured: {x.get('created') or '—'}\n"
                f"Evidence note: {x.get('reason') or 'Verify this skill actually exists on your résumé before adding.'}"
            )
        if len(sel) > 5:
            lines.append(f'… and {len(sel) - 5} more selected row(s).')
        ev_box.setPlainText('\n\n'.join(lines))

    def _sync_counts(_patch=None):
        rows = r.model.rows
        ui.set_pill_style(count_pill, f'{len(rows)} suggestion(s) shown', 'blue' if rows else 'neutral', page.t)

    def _on_status_changed(*_):
        if page._hydrating or page.app.preview:
            return
        if 'suggestions_refresh' in page.app.capabilities('dice'):
            try:
                page.dispatch('suggestions_refresh')
            except Exception:
                pass

    page.fields['suggestion_status'].currentIndexChanged.connect(_on_status_changed)
    r.view.selectionModel().selectionChanged.connect(_on_select)
    page._handlers['suggestions_meta'] = _sync_counts
    _sync_counts()


# ── Page 8: Logs ─────────────────────────────────────────────────────────────


def build_dice_logs(page) -> None:
    """Build operational Logs console with severity counters, filtering, search, and copy."""
    ui = _ui()
    sev = QComboBox()
    sev.addItems(['All', 'INFO', 'MATCH', 'CONFIRMED', 'REVIEW', 'WARNING', 'ERROR'])

    tot_pill = ui.pill_label('0 events', 'neutral', page.t)
    match_pill = ui.pill_label('MATCH: 0', 'blue', page.t)
    rev_pill = ui.pill_label('REVIEW: 0', 'amber', page.t)
    err_pill = ui.pill_label('ERROR: 0', 'red', page.t)

    f, l = page.panel(
        'Session log & diagnostics',
        'terminal',
        [
            tot_pill,
            match_pill,
            rev_pill,
            err_pill,
            page.btn('Refresh latest', 'logs_refresh', 'refresh'),
            page.btn('Open log folder', 'logs_folder', 'file'),
            page.btn('Export redacted report', 'support_report', 'shield'),
        ],
    )
    tbar, tl = ui.box(False, 8)
    tbar.setProperty('formField', False)
    search = QLineEdit()
    search.setPlaceholderText('Find or filter in log (Enter to find next)…')
    filter_only = QCheckBox('Filter matching lines')
    tl.addWidget(search, 1)
    tl.addWidget(filter_only)
    tl.addWidget(ui.txt('Severity:', 'muted'))
    tl.addWidget(sev)
    l.addWidget(tbar)

    w = page.log(l)
    w.setMinimumHeight(490)
    follow = QCheckBox('Follow live')
    follow.setChecked(True)
    w.setProperty('followLive', True)
    follow.toggled.connect(lambda v: w.setProperty('followLive', v))

    def find_next():
        q = search.text()
        if not q:
            return None
        return w.find(q) or (w.moveCursor(QTextCursor.MoveOperation.Start), w.find(q))[1]

    search.returnPressed.connect(find_next)

    def rebuild_log(*_):
        want = sev.currentText().upper()
        q = search.text().strip().lower() if filter_only.isChecked() else ''
        w.clear()
        page.last_log_seq = 0
        w.setUpdatesEnabled(False)
        try:
            for ev in page.app.events[page.bot][-2000:]:
                lvl = str(ev.get('level', 'INFO')).upper()
                msg = str(ev.get('message', '')).lower()
                if (want == 'ALL' or lvl == want) and (not q or q in msg or q in lvl.lower()):
                    page.log_event(ev)
                else:
                    page.last_log_seq = max(page.last_log_seq, ev.get('_ui_seq', 0))
        finally:
            w.setUpdatesEnabled(True)

    def _sync_log_counts(_patch=None):
        evs = page.app.events[page.bot][-2000:]
        m_cnt = sum(1 for e in evs if str(e.get('level', '')).upper() == 'MATCH')
        r_cnt = sum(1 for e in evs if str(e.get('level', '')).upper() in ('REVIEW', 'WARNING', 'WARN'))
        e_cnt = sum(1 for e in evs if str(e.get('level', '')).upper() in ('ERROR', 'FAILED'))
        ui.set_pill_style(tot_pill, f'{len(evs)} event(s)', 'neutral', page.t)
        ui.set_pill_style(match_pill, f'MATCH: {m_cnt}', 'blue' if m_cnt else 'neutral', page.t)
        ui.set_pill_style(rev_pill, f'REVIEW/WARN: {r_cnt}', 'amber' if r_cnt else 'neutral', page.t)
        ui.set_pill_style(err_pill, f'ERROR: {e_cnt}', 'red' if e_cnt else 'neutral', page.t)

    sev.currentIndexChanged.connect(rebuild_log)
    filter_only.toggled.connect(rebuild_log)
    search.textChanged.connect(lambda *_: rebuild_log() if filter_only.isChecked() else None)
    page._handlers['dice_log_counts'] = _sync_log_counts
    _sync_log_counts()

    page.row(
        l,
        follow,
        page.btn('Find next', local=find_next),
        page.btn('Copy visible log', local=lambda: QApplication.clipboard().setText(w.toPlainText())),
        page.btn('Clear view', local=w.clear),
    )
    page.body.addWidget(f, 1)


# ── Dice ActionDialog Detail Formatter ───────────────────────────────────────


def format_dice_dialog_detail(kind: str, row: dict) -> str:
    """Format Dice supporting dialog selection evidence cleanly instead of raw dict dumps."""
    if kind == 'questions':
        return '\n'.join([
            f"CATEGORY : {row.get('category') or 'General'}   |   STATUS: {row.get('status') or 'Pending'}   |   SEEN: {row.get('seen') or 1}x",
            f"QUESTION : {row.get('question') or '—'}",
            f"CHOICES  : {row.get('choices') or 'Free text'}",
            f"PATTERN  : {row.get('pattern') or '—'}",
        ])
    if kind == 'matcher':
        missed = row.get('missed') or []
        missed_str = ', '.join(map(str, missed)) if isinstance(missed, list) else str(missed or 'None')
        return '\n'.join([
            f"RANK #{row.get('rank', '—')}  —  {row.get('name') or '—'}",
            f"SCORE: {row.get('score', '—')}   |   COVERAGE: {row.get('coverage', '—')}   |   MUST-HAVE: {row.get('must_have', 'Pass')}",
            f"MISSED KEYWORDS: {missed_str}",
        ])
    if kind == 'audit':
        return '\n'.join([
            f"PROFILE  : {row.get('name') or '—'}   |   FILE STATUS: {row.get('file_status') or '—'}",
            f"LOCATION : {row.get('location_status') or '—'}",
            f"KEYWORDS : {row.get('keyword_status') or '—'}",
            f"PATH     : {row.get('file_path') or '—'}",
        ])
    return '\n'.join(f'{k}: {v}' for k, v in row.items())
