"""Approved Option 2: provider list, contextual setup and delivery cards.
All external operations use the host's existing guarded action dispatcher.
"""
from PySide6.QtCore import Qt, QByteArray, QSize, QEvent
from PySide6.QtGui import QIcon, QPixmap, QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QStackedWidget,QButtonGroup,QPushButton,QSizePolicy
try:
    from .approved_ui_shared import *
except ImportError:
    from approved_ui_shared import *

PROVIDERS=(('Outlook Web','outlook_web','Browser session'),('Outlook API','outlook_api','Microsoft Graph'),('Outlook Desktop','outlook','Windows desktop'),('Gmail API','gmail_api','Google OAuth'),('Gmail Web','gmail_web','Browser session'),('Zoho Web','zoho_web','Browser session'))
DELIVERY_KEYS=('email_provider','send_mode','cc_email','bcc_email','require_resume_attachment','daily_cap','cycle_cap','rest_time_mins','zoho_domain','gmail_client_secret_path','gmail_token_path','outlook_api_client_path','outlook_graph_client_id','outlook_graph_tenant','outlook_graph_token_cache_path','outlook_api_html_body')
AUTH_FIELDS={
    'gmail_api': ('gmail_client_secret_path', 'gmail_token_path'),
    'outlook_api': ('outlook_api_client_path', 'outlook_graph_client_id', 'outlook_graph_tenant', 'outlook_graph_token_cache_path'),
    'zoho_web': ('zoho_domain',),
}

def provider_icon(key):
    # Lightweight vector marks identifying provider families, no image downloads.
    if key.startswith('outlook'):
        art='<rect x="5" y="3" width="17" height="18" rx="3" fill="#1673C4"/><path d="M6 8h15v11H6z" fill="#38A7E5"/><path d="m6 8 8 6 7-6" stroke="#fff" fill="none" stroke-width="1.4"/><rect x="1" y="6" width="12" height="13" rx="2" fill="#0756A4"/><ellipse cx="7" cy="12.5" rx="3" ry="4" fill="none" stroke="white" stroke-width="1.7"/>'
    elif key.startswith('gmail'):
        art='<path d="M3 19V6l9 7 9-7v13" fill="none" stroke="#4285F4" stroke-width="3" stroke-linejoin="round"/><path d="m3 6 9 7 9-7" stroke="#EA4335" stroke-width="3" fill="none"/><path d="M21 6v13" stroke="#34A853" stroke-width="3"/>'
    else:
        art='<rect x="2" y="6" width="9" height="12" rx="2" stroke="#D33B35" stroke-width="2" fill="none"/><rect x="8" y="3" width="9" height="12" rx="2" stroke="#2787B7" stroke-width="2" fill="none"/><rect x="14" y="7" width="8" height="12" rx="2" stroke="#DFA32D" stroke-width="2" fill="none"/>'
    svg=QSvgRenderer(QByteArray(('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'+art+'</svg>').encode()))
    pix=QPixmap(48,48);pix.fill(Qt.GlobalColor.transparent);painter=QPainter(pix);svg.render(painter);painter.end();pix.setDevicePixelRatio(2);return QIcon(pix)


class ProviderStack(QStackedWidget):
    """Fit the selected page; inactive forms must not reserve blank space."""
    def addWidget(self, widget):
        widget.installEventFilter(self)
        return super().addWidget(widget)

    def fit(self):
        child=self.currentWidget()
        if child:
            child.ensurePolished()
            child.layout().invalidate()
            child.layout().activate()
            height=max(child.sizeHint().height(), child.layout().minimumSize().height())
            if height != self.minimumHeight():
                self.setFixedHeight(height)

    def eventFilter(self, watched, event):
        if watched is self.currentWidget() and event.type() == QEvent.Type.LayoutRequest:
            self.fit()
        return super().eventFilter(watched, event)

def build_approved_email(page):
    p=page;b=p.body
    from career_ops_ui import AdaptiveRow
    split=AdaptiveRow(10)
    providers,pl=panel('Provider management');intro=label('Choose the active provider. Other configurations are retained.','muted');intro.setWordWrap(True);pl.addWidget(intro)
    # Retain the actual combo as the single registered persisted field. The six visual buttons mirror its item data.
    hidden=p.field('email_provider','Provider','choice',[(n,k) for n,k,_ in PROVIDERS]);pl.addWidget(hidden);hidden.hide();combo=p.fields['email_provider'];buttons={};group=QButtonGroup(providers);group.setExclusive(True)
    for name,key,desc in PROVIDERS:
        btn=QPushButton(f'{name}\n{desc}');btn.setCheckable(True);btn.setMinimumHeight(47);btn.setIcon(provider_icon(key));btn.setIconSize(QSize(23,23));btn.setToolTip(desc);group.addButton(btn);pl.addWidget(btn);buttons[key]=btn
        btn.setStyleSheet(f'QPushButton {{text-align:left;padding:5px 10px;background:{p.t["panel"]};}}'
                          f'QPushButton:hover {{background:{p.t["hover"]};}}'
                          f'QPushButton:checked {{background:{p.t["selected"]};border:1px solid {p.t["accent"]};}}')
        btn.clicked.connect(lambda _=False,k=key:combo.setCurrentIndex(combo.findData(k)))
    split.row.addWidget(providers,0,Qt.AlignmentFlag.AlignTop)
    content,cl=container(gap=6);head,hl=panel();provider_mark=label();provider_title=label('Email provider','section');provider_sub=label('Select a provider','muted');row(hl,provider_mark,provider_title,provider_sub);cl.addWidget(head)
    setup,sl=panel('Authentication & setup');status=label('Not checked','muted');status.setWordWrap(True);sl.addWidget(status);stack=ProviderStack();sl.addWidget(stack);panels={}
    def provider_panel(key):
        w,l=container();panels[key]=stack.addWidget(w);return l
    for name,key,desc in PROVIDERS:
        l=provider_panel(key)
        if key=='gmail_api':
            client,client_layout=container();token,token_layout=container()
            p.file_field(client_layout,'gmail_client_secret_path','OAuth client configuration');p.file_field(token_layout,'gmail_token_path','Secure token path');adaptive_row(l,client,token,stretch=False);adaptive_row(l,p.btn('Connect / Re-authorize','gmail_authorize'),p.btn('Check configuration','gmail_check'))
        elif key=='outlook_api':
            p.file_field(l,'outlook_api_client_path','Outlook client configuration')
            adaptive_row(l,p.field('outlook_graph_client_id','Application client ID'),p.field('outlook_graph_tenant','Account audience / tenant'),stretch=False)
            l.addWidget(p.field('outlook_graph_token_cache_path','Encrypted token cache'))
            adaptive_row(l,p.field('outlook_api_html_body','Use HTML email body','bool'),p.btn('Connect / Re-authorize','outlook_authorize'),p.btn('Check connection','outlook_check'))
        elif key=='outlook':
            t=label('Requires a supported Outlook desktop installation on Windows.','muted');t.setWordWrap(True);l.addWidget(t)
        else:
            t=label('Uses a persistent browser session. A saved profile does not establish mailbox access or account identity.','muted');t.setWordWrap(True);l.addWidget(t)
            if key=='zoho_web':l.addWidget(p.field('zoho_domain','Zoho domain','text'))
    cl.addWidget(setup)
    delivery,dl=panel('Delivery mode & limits')
    mode=p.field('send_mode','Delivery mode','choice',[('Draft only','draft'),('Send real emails','send')]);warning=label('','muted');warning.setWordWrap(True)
    mode_box,mode_layout=container();mode_layout.addWidget(mode);mode_layout.addWidget(warning);mode_layout.addStretch()
    recipients,recipient_layout=container();row(recipient_layout,p.field('cc_email','Always CC','text'),p.field('bcc_email','Always BCC','text'),stretch=False);recipient_layout.addWidget(p.field('require_resume_attachment','Require verified résumé attachment','bool'))
    adaptive_row(dl,mode_box,recipients,stretch=False)
    adaptive_row(dl,p.field('daily_cap','Daily limit','int'),p.field('cycle_cap','Cycle limit','int'),p.field('rest_time_mins','Rest time (minutes)','int'))
    for k in ('daily_cap','cycle_cap','rest_time_mins'):p.fields[k].setMaximumWidth(125)
    for k,scope in [('daily_cap','per day'),('cycle_cap','per batch or automation cycle')]:
        p.fields[k].setSpecialValueText('0 (no cap)')
        p.fields[k].setToolTip(f'Maximum outreach operations {scope}. Zero disables only this cap; other limits and safeguards still apply.')
    cl.addWidget(delivery)
    test,tl=panel('Mailbox test');t=label('May create a draft or send mail. Recipient and mode require confirmation.','muted');t.setWordWrap(True)
    # Do not create a fake read-only browser test. Existing test_email can have a side effect; keep its existing review gates.
    adaptive_row(tl,t,p.btn('Open mailbox test','test_email',confirm='Open the existing mailbox test? Verify the recipient and delivery mode before approving any external action.'),stretch=False);cl.addWidget(test)
    ai,al=panel('Shared AI key (Groq)');key_status=label('Credential status not loaded','muted');al.addWidget(key_status);key_editor=p.field('groq_api_key','Replacement Groq API key','secret');al.addWidget(key_editor);key_editor.hide()
    def cancel_key():
        p.fields['groq_api_key'].clear();key_editor.hide();save_key.hide();cancel_key_button.hide()
        p.clear_dirty(keys={'groq_api_key'})
    def open_key():key_editor.show();save_key.show();cancel_key_button.show();p.fields['groq_api_key'].setFocus()
    def key_payload():
        v=p.fields['groq_api_key'].text().strip()
        if not v:raise ValueError('Enter a replacement key explicitly')
        return {'groq_api_key':v}
    save_key=p.btn('Save key','groq_save','save','primary',payload=key_payload);save_key.setEnabled(False);p.fields['groq_api_key'].textChanged.connect(lambda v:save_key.setEnabled(bool(v.strip()) and 'groq_save' in p.app.capabilities(p.bot)));cancel_key_button=p.btn('Cancel',local=cancel_key);adaptive_row(al,p.btn('Update shared key',local=open_key),p.btn('Check Groq connection','groq_check'),save_key,cancel_key_button);save_key.hide();cancel_key_button.hide();cl.addWidget(ai)
    # Saving ordinary settings must never send secret fields or status labels back to the backend.
    hydrated={}
    def save_payload():
        if 'email_provider' not in hydrated:raise ValueError('Settings are not loaded')
        values=p.values();dirty=getattr(p,'_dirty_fields',set());
        return {k:values[k] for k in DELIVERY_KEYS if k in values and (k in dirty or (k in hydrated and values[k]!=hydrated[k]))}
    p.email_save_payload=save_payload;p.email_status_label=status
    split.row.addWidget(content,1,Qt.AlignmentFlag.AlignTop);b.addWidget(split)
    footer,fl=container(True);fl.setContentsMargins(18,5,18,8)
    fl.addStretch(1);fl.addWidget(p.btn('Save configuration','save_settings','save','primary',payload=save_payload));p.outer.addWidget(footer)
    metadata={}
    def signature(key, values):
        return [str(values.get(k) or '').strip() for k in AUTH_FIELDS.get(key, ())]
    def sync(fields=None):
        if fields:
            metadata.update({k:fields[k] for k in ('provider_status','groq_status') if k in fields});hydrated.update({k:fields[k] for k in DELIVERY_KEYS if k in fields})
        key=combo.currentData();info=next((v for v in PROVIDERS if v[1]==key),None)
        if not info:return
        name,_,desc=info;buttons[key].setChecked(True);provider_title.setText(name);provider_sub.setText(desc);provider_mark.setPixmap(provider_icon(key).pixmap(25,25));stack.setCurrentIndex(panels[key]);stack.fit()
        # Provider status snapshots must be explicitly associated with the saved provider by the host.
        raw=metadata.get('provider_status') or {}
        valid=(isinstance(raw,dict) and raw.get('provider')==key and
               raw.get('config_fields',signature(key,hydrated))==signature(key,p.values()))
        if valid:
            details=['Status: '+str(raw.get('provider_state') or 'Not checked')]
            for key,title in [('account_identity','Account'),('connection_checked_at','Last check')]:
                if raw.get(key):details.append(f'{title}: {raw[key]}')
            if raw.get('provider_detail'):details.append(str(raw['provider_detail']))
            status.setText('\n'.join(details))
        else:
            status.setText('Authentication not verified for this configuration.')
        key_status.setText(str(raw.get('groq_state') or 'Credential status not loaded') if isinstance(raw,dict) else 'Credential status not loaded')
        live=p.fields['send_mode'].currentData()=='send'
        warning.setStyleSheet(f'color:{p.t["red"]};font-weight:650;' if live else '')
        warning.setText('LIVE SEND · Confirmed sends deliver real emails, not drafts. Saving alone does not send.' if live else 'Draft only · No email is sent.')
    for k in {field for keys in AUTH_FIELDS.values() for field in keys}:
        if k in p.fields and hasattr(p.fields[k],'textChanged'):p.fields[k].textChanged.connect(lambda *_:sync())
    for card in (head,setup,delivery,test,ai):
        card.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Maximum)
        card.layout().setContentsMargins(14,8,14,8)
        card.layout().setSpacing(6)
        for item in card.findChildren(QLabel):item.setWordWrap(True)
    providers.setMinimumWidth(192);providers.setMaximumWidth(248)
    combo.currentIndexChanged.connect(lambda *_:sync());p.fields['send_mode'].currentIndexChanged.connect(lambda *_:sync());p.sync_approved_email=sync;p.finish_shared_key_edit=cancel_key;p.provider_buttons=buttons;sync();return split
