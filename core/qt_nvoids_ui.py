"""Nvoids page builders. No provider or worker is initialized by navigation."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QStackedWidget, QSplitter, QPlainTextEdit, QPushButton, QSizePolicy, QComboBox, QCheckBox, QLineEdit, QMessageBox, QApplication
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QProgressBar, QFrame


def build_nvoids_dashboard(self):
    from career_ops_ui import txt, box, Records, OUT_COLS, DICE_COLS, QFrame, set_pill_style, ProgressDock
    dice=self.bot=='dice';start='start' if dice else 'collect';startb=self.btn('Start Applying' if dice else 'Collect Jobs',start,'play','primary');startb.setMinimumHeight(44);startb.setMinimumWidth(145);self.run_buttons[start]=startb
    hero,hero_l=box(False,14);self.adaptive_layouts.append(hero_l);hero_left,hero_left_l=box(True,10);hero_l.addWidget(hero_left,1);self.body.addWidget(hero)
    self.heading('Dice — Apply Jobs' if dice else 'Nvoids — Recruiter Outreach','Configure your search, automate applications and monitor results in real time.' if dice else 'Collect job leads, review your queue and prepare recruiter emails.','cube' if dice else 'send',[startb],target=hero_left_l)
    if dice:self.metrics_row([('found','Processed','layers','accent'),('applied','Applied','check','green'),('failed','Failed','x','red'),('skipped','Skipped','skip','amber'),('remaining','Remaining','clock','neutral')],target=hero_left_l)
    else:self.metrics_row([('collected','Jobs collected','layers','accent'),('pipeline','Queued leads','database','blue'),('drafted','Drafted','file','blue'),('sent','Sent','check','green'),('review','Needs review','alert','amber'),('failed','Failed','x','red')],target=hero_left_l)
    scope_label=txt('Saved totals until a run starts; run progress is shown separately in the circular indicator.','hint')
    scope_label.setWordWrap(True);hero_left_l.addWidget(scope_label)
    def scope_changed(_=None):
        run=self.app.state['nvoids'].get('counter_scope')=='run'
        scope_label.setText('Current run counters · circular progress measures processed items, not delivery success.' if run else
                            'Saved totals · no active run progress available.')
    self._handlers['counter_scope']=scope_changed
    self.dock=ProgressDock(self);hero_l.addWidget(self.dock,0,Qt.AlignmentFlag.AlignVCenter)
    self.state_label=txt('Offline' if not self.app.preview else 'Ready');top,tl=box(False,14);self.adaptive_layouts.append(tl);left,ll=self.panel('Search & Filters','filter');right,rl=self.panel('Run Controls','play',[self.state_label]);tl.addWidget(left,55);self.body.addWidget(top)
    if dice:
        ll.addWidget(self.field('search_queries','Job titles / queries','chips'))
        self.form(ll,[('include_keywords','Include keywords','text'),('exclude_keywords','Exclude keywords','text')]);self.form(ll,[('filter_employment_type','Employment','choice',EMP),('filter_posted_date','Posted date','choice',DATES),('filter_work_setting','Work setting','choice',WORK)],3)
        self.form(ll,[('filter_location','Location','text'),('filter_radius','Radius (miles)','choice',['10','20','30','50','75','100']),('filter_salary_min','Minimum salary','text')],3)
        self.row(ll,self.field('filter_easy_apply','Easy Apply only','bool'),self.field('filter_will_sponsor','Will sponsor visa','bool'),self.btn('Save Search','save_search','save','primary'))
    else:
        ll.addWidget(self.field('nvoids_queries','Job titles / queries','chips'));self.form(ll,[('my_core_skills','Core skills','text'),('exclude_keywords','Exclude keywords','text'),('always_accept_titles','Always accept titles','text')],3);self.form(ll,[('nvoids_limit','Maximum jobs','int'),('nvoids_max_age_hours','Max age (hours)','int'),('min_match_score','Minimum match %','percent'),('rest_time_mins','Rest (minutes)','int')],4);self.row(ll,self.field('daily_cap','Daily draft/send limit','int'),self.field('cycle_cap','Per batch / cycle','int'),self.btn('Save Settings','save_search','save','primary'));cap_help=txt('0 = unlimited for daily and cycle caps. Confirmed drafts and sends count.','muted');cap_help.setWordWrap(True);ll.addWidget(cap_help)
    self.current=txt('—');self.resume=txt('—');self.eta=txt('—')
    if dice:self.metrics['review']=txt('—');self.metrics['review'].setStyleSheet(f'color:{self.t["amber"]};font-weight:600;')
    for k,v in [('Current role',self.current),('Selected résumé',self.resume),('Estimated time',self.eta)]+([('Needs review',self.metrics['review'])] if dice else []):
        w,l=box(False,8);a=txt(k,'muted');a.setMinimumWidth(140);l.addWidget(a);v.setWordWrap(True);l.addWidget(v,1);rl.addWidget(w)
    if dice:
        self._hydrating=True
        try:
            self.form(rl,[('bot_speed','Bot speed','choice',[(f'{n}× {label}',n) for n,label in ((.5,'Relaxed'),(1.,'Normal'),(1.5,'Moderate'),(2.,'Fast'),(3.,'Turbo'))]),('opacity_percent','Opacity (%)','percent')]);self.fields['opacity_percent'].setMinimum(10);self.fields['opacity_percent'].setValue(100)
        finally:self._hydrating=False
    else:self.form(rl,[('send_mode','Delivery mode','choice',['draft','send'])],1)
    self.progress=QProgressBar();self.progress.setRange(0,100);self.progress.setValue(0);self.progress.setTextVisible(False);self.progress.setFixedHeight(9);self.progress_text=txt('—','muted');w,l=box(False,12);l.addWidget(self.progress,1);l.addWidget(self.progress_text);rl.addWidget(w)
    if not dice:
        for key,label in [('draft','Draft queued emails'),('autopilot','Collect + draft')]:self.run_buttons[key]=self.btn(label,key,'mail')
        def sync_outreach_mode(*_):
            send=str(self.fields['send_mode'].currentData() or self.fields['send_mode'].currentText()).strip().lower()=='send'
            self.run_buttons['draft'].setText('Send queued emails' if send else 'Draft queued emails')
            self.run_buttons['autopilot'].setText('Collect + send' if send else 'Collect + draft')
        self.fields['send_mode'].currentIndexChanged.connect(sync_outreach_mode)
        sync_outreach_mode()
        # Outreach action buttons are added to Run Summary below.
    self.form(rl,[('continuous_mode','Continuous mode','bool'),('always_on_top','Always on top','bool'),('transparent_mode','Transparent mode','bool') if dice else ('headless','Headless browser','bool'),('keep_screen_awake','Keep screen awake','bool')] if dice else [('continuous_mode','Continuous mode','bool'),('always_on_top','Always on top','bool'),('headless','Headless browser','bool')]);ll.addStretch();rl.addStretch()
    self.fields['always_on_top'].toggled.connect(lambda v:self.app.apply_window_preferences(always_on_top=v))
    if dice:
        self.fields['transparent_mode'].toggled.connect(lambda v:self.app.apply_window_preferences(transparent_mode=v))
        self.fields['opacity_percent'].valueChanged.connect(lambda v:self.app.apply_window_preferences(opacity_percent=v))
    lower,lo=box(False,14);self.adaptive_layouts.append(lo)
    table_key='outcomes' if dice else 'contacts';r=Records(DICE_COLS if dice else OUT_COLS,self.t,False);self.tables[table_key]=r;r.setMinimumHeight(150 if not dice else 185);r.search.setMaximumWidth(200);r.search.setPlaceholderText('Search jobs…')
    more=self.btn('…',local=lambda:self.show_job_menu(more,r));more.setFixedWidth(40);more.setToolTip('More actions (Export, Mark all called/drafted/sent…)' if not dice else 'Export & retry actions')
    jobs,jl=self.panel('Jobs' if dice else 'Jobs & Contacts','database',[r.search,more]);jl.addWidget(r,1)
    self.live_badge=txt('Idle','muted')
    logs,lg=self.panel('Live Activity','pulse',[self.live_badge,self.btn('View Full Logs',local=lambda:self.app.navigate(self.bot,'Logs'))]);self.log(lg);tl.addWidget(logs,45);lo.addWidget(jobs,55)
    summary,sl=self.panel('Run Summary','chart');self.summary_label=txt('Progress unavailable','muted');sl.addWidget(self.summary_label);self.summary_bar=QProgressBar();self.summary_bar.setRange(0,100);self.summary_bar.setTextVisible(False);self.summary_bar.setFixedHeight(11);sl.addWidget(self.summary_bar)
    self.summary_details={};metric_strip,ms=box(False,8)
    entries=[('collected','Collected','accent'),('pipeline','Queued','blue'),('drafted','Drafted','blue'),('sent','Sent','green'),('review','Review','amber'),('failed','Failed','red')]
    for key,label,color in entries:
        cell,cl=box(True,3);cl.addWidget(txt(label,'muted'));value=txt('—');fg=self.t.get('metricpurple' if color=='accent' else color,self.t['text']);value.setStyleSheet(f'color:{fg};font-weight:700;font-size:17px;');cl.addWidget(value);ms.addWidget(cell,1);self.summary_details[key]=value
    sl.addWidget(metric_strip);self.summary_job=txt('Current role: —','muted');self.summary_job.setWordWrap(True);self.summary_resume=txt('Selected résumé: —','muted');self.summary_resume.setWordWrap(True)
    self.summary_guard=txt('','hint');self.summary_guard.setWordWrap(True)
    if dice:sl.addWidget(self.summary_job);sl.addWidget(self.summary_resume);sl.addWidget(self.summary_guard)
    else:
        meta_row,mr=box(False,10);mr.addWidget(self.summary_job,1);mr.addWidget(self.summary_resume,1);sl.addWidget(meta_row);sl.addWidget(self.summary_guard)
        # Keep outreach operations accessible side by side without overflowing Run Summary.
        self.row(hero_left_l,self.run_buttons['draft'],self.run_buttons['autopilot'])
    pref=self.btn('Run controls & delivery mode (Draft / Send)',ic='settings',local=lambda:right.setVisible(not right.isVisible()))
    rev_btn=self.btn('Review held items…',ic='alert',local=lambda:self.dialog('review'))
    self.row(sl,pref,rev_btn);sl.addStretch();lo.addWidget(summary,45);self.body.addWidget(lower,1);self.body.addWidget(right);right.hide()
    def _sync_guard(_patch=None):
        f=self.app.state[self.bot].get('fields',{})
        if dice:
            b='Headless browser' if f.get('headless_mode') else 'Visible Chrome'
            g='Review before submit ON' if f.get('review_before_submit') else 'Direct submit (unreviewed)'
            lim=f.get('job_application_limit',0)
            ls='unlimited' if not lim else f'limit {lim}'
            self.summary_guard.setText(f'Safeguards: {b}  ·  {g}  ·  Run {ls}')
        else:
            prov=str(f.get('email_provider') or 'outlook_web')
            mode=str(f.get('send_mode') or 'draft').upper()
            self.summary_guard.setText(f'Delivery: {prov} ({mode})  ·  Daily cap {f.get("daily_cap",0) or "∞"}  ·  Batch {f.get("cycle_cap",0) or "∞"}')
    self._handlers['guard']=_sync_guard;_sync_guard()
    self.set_run_state('offline' if not self.app.preview else 'ready')


def build_nvoids_page(self):
    from career_ops_ui import (pill_label, set_pill_style, txt, box, Records, OUT_COLS, AdaptiveRow)
    name = self.name
    if name=='Jobs & Contacts':
        from core.approved_nvoids_contacts import build_approved_contacts
        build_approved_contacts(self)
        def sync_contacts(_patch=None):
            state=self.app.state['nvoids']
            self.sync_approved_contacts({'outreach_summary_counts':state.get('outreach_summary_counts',{}),
                                        'contacts_meta':state.get('contacts_meta',{})})
        self._handlers['approved_contacts']=sync_contacts
        sync_contacts()
    elif name=='Templates & AI':
        self.section('Target résumé & AI drafting','file',[('target_resume','Exact profile name or Auto-Match (AI)','text',None,'Use a profile name or Auto-Match (AI).'),('use_ai_email','Generate email body using AI (Groq / Gemini)','bool'),('allow_ai_email_auto_send','Allow AI auto-send explicitly','bool')],[('Save settings','save_settings','save','primary'),('Test email','test_email',None,None,None,'Run a provider test? A production adapter must require a separate explicit send approval.')])
        valid_pill=pill_label('Checking placeholders…','neutral',self.t)
        preferences=self.body.itemAt(self.body.count()-1).widget()
        preferences.hide()
        self.row(self.body,self.btn('Résumé & AI preferences',ic='settings',local=lambda:preferences.setVisible(not preferences.isVisible())))
        tf,tl=self.panel('Template workspace & live preview','mail',[valid_pill,self.btn('New template','template_new','plus'),self.btn('Save template','template_save','save','primary')])
        split=QSplitter(Qt.Orientation.Horizontal);left,ll=box(True,8,(0,0,8,0));r=Records([('Name','name'),('Subject','subject'),('Status','status')],self.t);self.tables['templates']=r;r.setMinimumHeight(140);ll.addWidget(r)
        self.row(ll,self.btn('Delete selected','template_delete',kind='danger',payload=lambda:{'selected':r.selected()},confirm='Delete selected template?'))
        self.form(ll,[('template_selection_mode','Selection mode','choice',['random','preferred']),('selected_template_id','Template ID','text'),('template_name','Template name','text')],3);self.form(ll,[('subject_template','Subject','text')],1)
        vars_row=AdaptiveRow(6);vrl=vars_row.row;vrl.addWidget(txt('Insert variable:','hint'))
        def insert_var(token):
            ed=self.fields['template'];ed.insertPlainText(token);ed.setFocus()
        for var in ('{job_title}','{company}','{recruiter_name}','{keywords}','{location}','{your_name}'):
            vb=QPushButton(var);vb.setObjectName('chipVar');vb.setCursor(Qt.CursorShape.PointingHandCursor);vb.setSizePolicy(QSizePolicy.Policy.Maximum,QSizePolicy.Policy.Fixed);vb.clicked.connect(lambda _=False,t=var:insert_var(t));vrl.addWidget(vb)
        vrl.addStretch(1);ll.addWidget(vars_row)
        self.form(ll,[('template','Email body','multiline')],1);split.addWidget(left)
        prev,pl=box(True,8,(8,0,0,0));pl.addWidget(txt('Live template preview','section'));prev_subj=txt('Subject: —','fieldlabel');prev_subj.setWordWrap(True);pl.addWidget(prev_subj);prev_body=QPlainTextEdit();prev_body.setObjectName('logView');prev_body.setReadOnly(True);prev_body.setMinimumHeight(260);pl.addWidget(prev_body,1);split.addWidget(prev);split.setSizes([640,420]);split.setMinimumHeight(460);tl.addWidget(split);self.body.addWidget(tf)
        import re as _re
        def update_preview(*_):
            contacts=self.app.state['nvoids'].get('tables',{}).get('contacts',[])
            sample=contacts[0] if contacts else {}
            vals={'job_title':sample.get('title') or '[Job title]','company_name':sample.get('company') or '[Company]','company':sample.get('company') or '[Company]','recruiter_name':sample.get('recruiter') or '[Recruiter]','keywords':'[Matched keywords supplied at processing]','location':sample.get('location') or '[Location]','your_name':'[Your Name]'}
            sub=self.fields['subject_template'].text();bod=self.fields['template'].toPlainText()
            rendered_sub=_re.sub(r'\{('+ '|'.join(vals) +r')\}',lambda m:str(vals[m.group(1)]),sub)
            rendered_body=_re.sub(r'\{('+ '|'.join(vals) +r')\}',lambda m:str(vals[m.group(1)]),bod)
            unresolved=sorted(set(_re.findall(r'\{[a-zA-Z0-9_]+\}',rendered_sub+' '+rendered_body)))
            prev_subj.setText('Subject: '+(rendered_sub or '—'));prev_body.setPlainText(rendered_body)
            if unresolved:set_pill_style(valid_pill,f'Unresolved placeholder(s): {", ".join(unresolved)}','red',self.t)
            elif not sub.strip() or not bod.strip():set_pill_style(valid_pill,'Subject or body empty','amber',self.t)
            else:set_pill_style(valid_pill,'Placeholders valid','green',self.t)
        self.fields['subject_template'].textChanged.connect(update_preview);self.fields['template'].textChanged.connect(update_preview)
        selected_id=[None]
        def choose_template(*_):
            if not r.selected():return
            row=r.selected()[0];tid=str(row.get('id',''))
            if tid==selected_id[0]:return
            if self._dirty_fields.intersection({'template_name','subject_template','template'}):
                if QMessageBox.question(self,'Unsaved template','Discard unsaved template edits and open another template?',
                                        QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
                                        QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
            selected_id[0]=tid
            self.load_fields({'selected_template_id':tid,'template_name':row.get('name',''),
                              'subject_template':row.get('subject',''),'template':row.get('body','')},force=True)
        r.view.selectionModel().selectionChanged.connect(choose_template)
        self._handlers['template_preview']=update_preview;update_preview();self.bank(expanded=False)
        r.setMaximumHeight(170)
        self.fields['selected_template_id'].setReadOnly(True)
        self.fields['template'].setMinimumHeight(180)
        self.fields['template'].setMaximumHeight(350)
        prev_body.setMaximumHeight(550)
        self.template_preview=prev_body
    elif name=='Email Config':
        from core.approved_nvoids_email import build_approved_email
        build_approved_email(self)
        def sync_email(patch=None):
            patch=patch or {}
            fields=dict(patch.get('fields',{}))
            for key in ('provider_status','groq_status'):
                if key in patch:fields[key]=patch[key]
            self.sync_approved_email(fields)
        self._handlers['approved_email']=sync_email
    elif name=='Duplicate Prevention':
        self.section('Duplicate suppression windows','shield',[('cooldown_hours','Recruiter/title cooldown hours','int',None,'Prevents re-contacting the same recruiter/role within this window.'),('content_dup_days','Content duplicate window days','int'),('reservation_timeout_minutes','Reservation timeout minutes','int')],[('Save settings','save_settings','save','primary'),('Refresh status','dedup_refresh','refresh')],3)
        self.table_section('Active cooldowns','cooldowns',[('Recruiter email','email'),('Role','title'),('Until','until'),('Status','status')],[('Clear selected cooldown','dedup_clear_selected','Clear the selected cooldown?')])
        self.table_section('Active / uncertain delivery reservations','reservations',
                           [('Message identity','id'),('State','status'),('Reserved','created'),('Updated','updated')])
        help_text=txt('Reservations prevent competing workers from processing the same message. Uncertain deliveries require mailbox review; clearing cooldowns does not resolve them. Refresh status loads these records without sending mail.','hint')
        help_text.setWordWrap(True);self.body.addWidget(help_text)
        self.section('Clear specific address','filter',[('cooldown_email','Recruiter email','text')],[('Clear all roles for address','dedup_clear_email',None,None,None,'Clear cooldowns for this email?')],1)
        self.section('Maintenance (Caution)','alert',[],[('Clear all cooldowns','dedup_clear_all',None,'danger',None,'Clear all cooldown and content fingerprint history?'),('Erase dedup DB','dedup_erase',None,'danger',None,'Permanently erase dedup history? This can permit repeat contact.')])
    elif name=='Custom Filters':
        cnt_pill=pill_label('0 domains · 0 emails','neutral',self.t);ff,fl=self.panel('Recipient & domain blocklists','filter',[cnt_pill]);fl.addWidget(txt('Matching vendor domains and exact addresses are blocked before compose across To, CC, and BCC.','hint'));self.row(fl,self.field('excluded_vendor_domains','Excluded vendor domains (comma or line separated)','multiline'),self.field('excluded_email_addresses','Blocked exact email addresses (comma or line separated)','multiline'));self.row(fl,self.btn('Save filters','save_settings','save','primary'));self.body.addWidget(ff)
        def sync_filter_cnt(_patch=None):
            import re as _re
            d=[x for x in _re.split(r'[\n,]+',self.fields['excluded_vendor_domains'].toPlainText()) if x.strip()]
            e=[x for x in _re.split(r'[\n,]+',self.fields['excluded_email_addresses'].toPlainText()) if x.strip()]
            set_pill_style(cnt_pill,f'{len(d)} domain(s) · {len(e)} email(s)','blue' if (d or e) else 'neutral',self.t)
        self.fields['excluded_vendor_domains'].textChanged.connect(sync_filter_cnt);self.fields['excluded_email_addresses'].textChanged.connect(sync_filter_cnt);self._handlers['filters_cnt']=sync_filter_cnt;sync_filter_cnt()
        rules_panel,rules_layout=self.panel('Search saved / edited rules','filter')
        rules=self.records(rules_layout,'filter_rules',[('Type','type'),('Value','value'),('Behavior','behavior')])
        def rule_rows(*_):
            import re
            rows=[]
            for key,label in [('excluded_vendor_domains','Domain'),('excluded_email_addresses','Exact email')]:
                for value in re.split(r'[\n,]+',self.fields[key].toPlainText()):
                    if value.strip():rows.append(dict(id=label+':'+value.strip(),type=label,value=value.strip(),behavior='Exclude To / CC / BCC'))
            rules.set_rows(rows)
        for key in ('excluded_vendor_domains','excluded_email_addresses'):
            self.fields[key].setMaximumHeight(125)
            self.fields[key].textChanged.connect(rule_rows)
        self._handlers['filter_rules']=rule_rows;rule_rows();self.body.addWidget(rules_panel)
        lf,ll=self.panel('Filter activity','terminal',[self.btn('Clear activity view',local=lambda:w.clear())]);w=self.log(ll);w.setMinimumHeight(200);self.body.addWidget(lf)
    elif name=='Logs':
        panel,layout=self.panel('Nvoids activity & diagnostics','terminal',[
            self.btn('Refresh latest','logs_refresh','refresh'),self.btn('Open log folder','logs_folder'),
            self.btn('Export redacted report','support_report','shield')])
        search=QLineEdit();search.setPlaceholderText('Search visible activity…')
        level=QComboBox();level.addItems(['All','INFO','MATCH','CONFIRMED','REVIEW','WARNING','ERROR'])
        follow=QCheckBox('Follow live');follow.setChecked(True)
        self.row(layout,search,level,follow)
        view=self.log(layout);view.setMinimumHeight(350)
        def render(*_):
            view.clear()
            for event in self.app.events['nvoids'][-2000:]:
                if level.currentText()!='All' and event.get('level','INFO').upper()!=level.currentText():continue
                line=f"{event.get('time','')}  {event.get('level','INFO')}  {event.get('message','')}"
                if search.text().casefold() in line.casefold():view.appendPlainText(line)
            if follow.isChecked():view.moveCursor(QTextCursor.MoveOperation.End)
        view.setProperty('followLive',True)
        follow.toggled.connect(lambda value:view.setProperty('followLive',value))
        search.textChanged.connect(render);level.currentTextChanged.connect(render)
        self._handlers['nvoids_logs']=render
        append_event=self.log_event
        def filtered_event(record):
            if level.currentText()!='All' and record.get('level','INFO').upper()!=level.currentText():return
            if search.text().casefold() not in (str(record.get('message',''))+' '+str(record.get('level',''))+' '+str(record.get('time',''))).casefold():return
            append_event(record)
        self.log_event=filtered_event
        self.row(layout,self.btn('Copy visible log',local=lambda:QApplication.clipboard().setText(view.toPlainText())),
                 self.btn('Clear search',local=search.clear))
        self.body.addWidget(panel);render()
    self.body.addStretch()

