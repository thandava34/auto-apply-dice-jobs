"""Reference Jobs & Contacts page. Uses existing actions and backend paging."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QSplitter,QTabWidget,QPlainTextEdit
try:
    from .approved_ui_shared import *
except ImportError:
    from approved_ui_shared import *

def build_approved_contacts(page):
    p=page;b=p.body
    actions,al=container(True,6)
    al.addWidget(p.btn('Refresh','contacts_refresh','refresh'))
    al.addWidget(p.btn('Add job',ic='plus',kind='primary',local=lambda:p.dialog('add_job')))
    heading=b.takeAt(1).widget()
    header=adaptive_row(b,heading,actions,stretch=False)
    header.row.setStretch(0,1);b.removeWidget(header);b.insertWidget(1,header)
    b.addWidget(label('Outreach history · all saved records, regardless of filters','hint'))
    summary=cards(b,[('Total records','collected','layers','accent'),('In pipeline','pipeline','clock','blue'),
                     ('Drafted','drafted','mail','amber'),('Sent','sent','check','green'),
                     ('Review / failed','review','shield','red')],p)
    p.contact_summary=summary
    split=QSplitter(Qt.Orientation.Horizontal);split.setChildrenCollapsible(False)
    left,ll=panel();r=Records([('Job title','title'),('Company','company'),('Recruiter','recruiter'),('Email status','email_status'),('Phone status','phone_status'),('Résumé','resume'),('Posted','added')],lambda:p.t,local_search=False,status_columns=(3,4));p.tables['contacts']=r;p.fields['contacts_query']=r.search;r.search.setPlaceholderText('Search all records…');r.search.setAccessibleName('Search jobs, companies, recruiters or email');r.search.returnPressed.connect(lambda:p.dispatch('contacts_refresh'))
    r.view.sortByColumn(-1,Qt.SortOrder.AscendingOrder)
    r.view.verticalHeader().setDefaultSectionSize(26)
    for i,width in enumerate((190,108,111,118,107,124,105)):r.view.setColumnWidth(i,width)
    email_filter=p.field('email_status_filter','Email outcome','choice',['All','Drafted','Sent','Needs Review','Failed','Not Drafted','Outcome unclear'])
    phone_filter=p.field('phone_filter','Phone status','choice',['All Jobs','Needs Calling'])
    # Visible labels become accessible names in the compact toolbar.
    for key,wrapper,title in [('email_status_filter',email_filter,'Email outcome'),('phone_filter',phone_filter,'Phone status')]:
        p.fields[key].setAccessibleName(title)
        p.fields[key].setToolTip(title)
        for child in wrapper.findChildren(QLabel):child.hide()
    filters=adaptive_row(ll,r.search,email_filter,phone_filter,p.btn('Apply','contacts_refresh'),stretch=False)
    filters.row.setStretch(0,1)
    ll.addWidget(r,1);count=label('0 selected','muted')
    payload=lambda:{'selected':r.selected(),'fields':p.values()}
    called=p.btn('Mark called','contact_called',payload=payload,confirm='Mark selected eligible contact(s) as called?');skip=p.btn('Skip call','contact_skip',payload=payload,confirm='Skip selected contact(s)?');all_called=p.btn('Mark all as called','contacts_mark_all')
    calling_bar=adaptive_row(ll,called,skip,all_called)
    footer=adaptive_row(ll,r.hint,count,p.btn('Previous','contacts_previous'),p.btn('Next','contacts_next'),stretch=False)
    footer.row.setStretch(0,1);r.hint.setWordWrap(True)
    right,rl=panel();title=label('Select a record','section');title.setWordWrap(True);rl.addWidget(title);status=label('No record selected','muted');rl.addWidget(status);tabs=QTabWidget();rl.addWidget(tabs,1)
    tabs.setStyleSheet(f'QTabWidget::pane {{border:0;background:{p.t["panel"]};}} QTabBar::tab {{padding:6px 9px;background:{p.t["input"]};color:{p.t["text"]};border-radius:6px;}} QTabBar::tab:selected {{background:{p.t["selected"]};color:{p.t["accent"]};}}')
    detail,dl=container();ov=detail_grid(dl,[('Company','company'),('Recruiter','recruiter'),('Email','email'),('Phone','phone'),('Location','location'),('Job source','source'),('Posted','added'),('Selected résumé','resume'),('Email status','email_status'),('Phone status','phone_status')]);dl.addStretch();tabs.addTab(scroll(detail),'Overview')
    desc=QPlainTextEdit();desc.setReadOnly(True);tabs.addTab(desc,'Job description')
    mail,ml=container();em=detail_grid(ml,[('Outcome','email_status'),('To','email'),('CC','cc'),('BCC','bcc'),('Subject','subject'),('Recorded body','body'),('Selected résumé','resume')]);ml.addWidget(label('Recorded outcomes are not a live mailbox check. Exact historical bodies may not be stored.','muted'));ml.addStretch();tabs.addTab(scroll(mail),'Email details')
    dedup,del_=container();du=detail_grid(del_,[('Duplicate state','duplicate_status'),('Cooldown','cooldown'),('Reason','exclusion_reason'),('Matching evidence','match_evidence')]);del_.addStretch();tabs.addTab(scroll(dedup),'Safeguards')
    open_job=p.btn('Open job link','contact_open',payload=payload);row(rl,open_job)
    r.view.doubleClicked.connect(lambda _:p.dispatch('contact_open',payload))
    adaptive_row(b,p.btn('Open Excel','export_jobs'),p.btn('Review held items…',local=lambda:p.dialog('review')),
        p.btn('Mark all drafted','mark_all_drafted'),
        p.btn('Mark all sent','mark_all_sent'))
    split.addWidget(left);split.addWidget(right);split.setStretchFactor(0,3);split.setStretchFactor(1,2);split.setSizes([710,365]);split.setMinimumHeight(365);b.addWidget(split,1)
    def select(*_):
        rr=r.selected();count.setText(f'{len(rr)} selected');x=rr[0] if len(rr)==1 else {};title.setText(str(x.get('title','Select one record' if rr else 'Select a record')));status.setText(text(x.get('email_status')) if x else 'Select a single record to inspect details.');fill_details(ov,x);fill_details(em,x);fill_details(du,dict(x,match_evidence=x.get('resume_decision') or x.get('match_evidence')));desc.setPlainText(text(x.get('description')) if x else '')
        caps=p.app.capabilities(p.bot)
        calling=p.values().get('phone_filter')=='Needs Calling'
        calling_bar.setVisible(calling)
        from urllib.parse import urlsplit
        try:
            u=urlsplit(str(x.get('url') or x.get('job_url') or ''))
            valid_url=u.scheme in ('http','https') and bool(u.netloc)
        except ValueError:
            valid_url=False
        for btn,action,enabled in [(called,'contact_called',bool(rr) and calling),(skip,'contact_skip',bool(rr) and calling),(open_job,'contact_open',len(rr)==1 and valid_url)]:btn.setEnabled(enabled and action in caps)
    def sync(fields=None):
        # Only explicitly named aggregate metadata is accepted. Never use run counters as historical totals.
        fields=fields or {};counts=fields.get('outreach_summary_counts',{});set_counts(summary,counts if isinstance(counts,dict) else {})
        meta=fields.get('contacts_meta',{})
        if isinstance(meta,dict) and meta:r.hint.setText(f"Page {int(meta.get('page',0))+1} · {text(meta.get('showing'))} shown / {text(meta.get('total'))} matches under applied filters")
        select()
    p.fields['phone_filter'].currentIndexChanged.connect(select)
    p.sync_approved_contacts=sync;r.on_rows=lambda _:select();r.view.selectionModel().selectionChanged.connect(select);select();return r
