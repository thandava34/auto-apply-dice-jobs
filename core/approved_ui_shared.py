"""Native Qt layout helpers; no business logic or persistent storage."""
from pathlib import PureWindowsPath, PurePosixPath
from PySide6.QtCore import Qt, QAbstractTableModel, QModelIndex, QSortFilterProxyModel, QItemSelectionModel
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QGridLayout,QFrame,QLabel,QPushButton,QLineEdit,QTableView,QHeaderView,QAbstractItemView,QScrollArea,QSizePolicy,QStyledItemDelegate,QStyle,QTabWidget,QLayout)

def label(text='',kind=None):
    w=QLabel(str(text)); w.setTextFormat(Qt.TextFormat.PlainText)
    if kind: w.setObjectName(kind)
    return w

def layout(widget, horizontal=False, gap=8, margins=(0,0,0,0)):
    l=(QHBoxLayout if horizontal else QVBoxLayout)(widget); l.setContentsMargins(*margins); l.setSpacing(gap); return l

def container(horizontal=False,gap=8):
    w=QWidget(); return w,layout(w,horizontal,gap)

def panel(title=None):
    w=QFrame(); w.setObjectName('panel'); l=layout(w,gap=10,margins=(14,12,14,12))
    if title: l.addWidget(label(title,'section'))
    return w,l

def row(parent,*widgets,stretch=True):
    w,l=container(True,6)
    for x in widgets:
        if x is not None: l.addWidget(x)
    if stretch:l.addStretch(1)
    parent.addWidget(w);return w


def adaptive_row(parent, *widgets, stretch=True):
    from career_ops_ui import AdaptiveRow
    host = AdaptiveRow(6)
    for widget in widgets:
        host.row.addWidget(widget)
    if stretch:
        host.row.addStretch()
    parent.addWidget(host)
    return host

def scroll(widget):
    s=QScrollArea();s.setWidgetResizable(True);s.setFrameShape(QFrame.Shape.NoFrame);s.setWidget(widget);s.setMinimumWidth(0);return s

def compact(w, width=None):
    w.setSizePolicy(QSizePolicy.Policy.Preferred,QSizePolicy.Policy.Fixed)
    if width:w.setMaximumWidth(width)
    return w

def text(v):
    if v is None or v=='':return 'Not recorded'
    if isinstance(v,(list,tuple)):return ', '.join(str(x) for x in v) or 'None'
    if isinstance(v,dict):return '\n'.join(f'{k}: {x}' for k,x in v.items()) or 'None'
    return str(v)

def basename(v):
    s=str(v or '');return (PureWindowsPath(s).name if '\\' in s else PurePosixPath(s).name) if s else ''

def identity(r):
    # Never use display name or row index as persistent identity.
    for k in ('id','profile_id','resume_profile_id','record_id','job_id','url','job_url'):
        if r.get(k) not in (None,''):return (k,str(r[k]))
    return None

def detail_grid(l, specs):
    grid=QGridLayout();grid.setHorizontalSpacing(16);grid.setVerticalSpacing(10);grid.setColumnStretch(1,1);out={}
    for i,(title,key) in enumerate(specs):
        a=label(title,'muted');b=label('Not recorded');b.setWordWrap(True);b.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        grid.addWidget(a,i,0,Qt.AlignmentFlag.AlignTop);grid.addWidget(b,i,1);out[key]=b
    l.addLayout(grid);return out

def fill_details(labels, record):
    for k,w in labels.items():w.setText(text(record.get(k)));w.setToolTip(w.text())

def cards(parent,specs, page=None):
    w,l=container(True,7);out={}
    for spec in specs:
        title,key=spec[:2]
        p,pl=panel();pl.setContentsMargins(8,6,8,6)
        values,vl=container(gap=0)
        v=label('—');t=label(title,'hint');t.setWordWrap(True)
        if page and len(spec)>2:
            icon,tone=spec[2:]
            color=page.t.get(tone,page.t['text'])
            mark=page.glyph(icon,18,color)
            row(pl,mark,values,stretch=False)
            v.setStyleSheet(f'color:{color};font-size:18px;font-weight:700;')
        else:
            pl.addWidget(values)
        vl.addWidget(v);vl.addWidget(t);l.addWidget(p,1);out[key]=v
    parent.addWidget(w);return out

def set_counts(labels,values):
    for k,w in labels.items():
        n=values.get(k);w.setText(f'{n:,}' if isinstance(n,int) and not isinstance(n,bool) else text(n) if n is not None else '—')

class RecordModel(QAbstractTableModel):
    """Display projections never change the raw records sent to the backend."""
    def __init__(self,columns):super().__init__();self.columns=columns;self.rows=[]
    def rowCount(self,parent=QModelIndex()):return 0 if parent.isValid() else len(self.rows)
    def columnCount(self,parent=QModelIndex()):return 0 if parent.isValid() else len(self.columns)
    def headerData(self,i,orientation,role=Qt.ItemDataRole.DisplayRole):
        if role==Qt.ItemDataRole.DisplayRole and orientation==Qt.Orientation.Horizontal:return self.columns[i][0]
    def data(self,index,role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():return None
        r=self.rows[index.row()];key=self.columns[index.column()][1];v=key(r) if callable(key) else r.get(key)
        if role in (Qt.ItemDataRole.DisplayRole,Qt.ItemDataRole.ToolTipRole):return text(v)
        if role==Qt.ItemDataRole.UserRole:return v if isinstance(v,(str,int,float)) else text(v)
    def replace(self,rows):
        rows=[dict(r) for r in rows]
        if rows==self.rows:return False
        self.beginResetModel();self.rows=rows;self.endResetModel();return True

class FilterModel(QSortFilterProxyModel):
    def __init__(self,parent=None):super().__init__(parent);self.query='';self.predicate=None;self.setSortRole(Qt.ItemDataRole.UserRole)
    def filterAcceptsRow(self,i,parent):
        r=self.sourceModel().rows[i]
        if self.predicate and not self.predicate(r):return False
        return not self.query or self.query in ' '.join(text(v) for v in r.values()).casefold()
    def search(self,v):self.query=v.strip().casefold();self.invalidateFilter()
    def filter_by(self,f):self.predicate=f;self.invalidateFilter()

class StatusDelegate(QStyledItemDelegate):
    def __init__(self,theme,parent=None):super().__init__(parent);self.theme=theme
    def paint(self,p,option,index):
        value=str(index.data() or '');s=value.casefold();t=self.theme()
        k='green' if s in ('valid file','verified','applied','sent','file ok','indexed') else 'red' if s in ('missing file','failed','blocked') else 'amber' if s in ('drafted','needs review','pending','unconfirmed','queued','high') else None
        if not k:return super().paint(p,option,index)
        p.save();p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if option.state & QStyle.StateFlag.State_Selected:p.fillRect(option.rect,QColor(t['selected']))
        rect=option.rect.adjusted(5,3,-5,-3);rect.setWidth(max(0,min(rect.width(),option.fontMetrics.horizontalAdvance(value)+16)))
        p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(t[k+'bg']));p.drawRoundedRect(rect,7,7);p.setPen(QColor(t[k]));p.drawText(rect,Qt.AlignmentFlag.AlignCenter,option.fontMetrics.elidedText(value,Qt.TextElideMode.ElideRight,max(0,rect.width()-8)));p.restore()

class Records(QWidget):
    """Compatible with the earlier Career-Ops set_rows/selected/view contract."""
    def __init__(self,columns,theme,*,local_search=True,select_first=False,status_columns=()):
        super().__init__();self.columns=columns;self.model=RecordModel(columns);self.proxy=FilterModel(self);self.proxy.setSourceModel(self.model);self.select_first=select_first;self.on_rows=None;self._loaded=False
        l=layout(self,gap=6);self.search=QLineEdit();self.search.setPlaceholderText('Search records…');l.addWidget(self.search)
        if local_search:self.search.textChanged.connect(self.proxy.search)
        self.view=QTableView();self.view.setModel(self.proxy);self.view.setSortingEnabled(True);self.view.setAlternatingRowColors(True);self.view.setShowGrid(False);self.view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers);self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows);self.view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection);self.view.verticalHeader().hide();self.view.verticalHeader().setDefaultSectionSize(32)
        t=theme()
        self.view.setStyleSheet(f'QTableView::item:selected {{background:{t["selected"]};color:{t["text"]};}}')
        h=self.view.horizontalHeader();h.setSectionResizeMode(QHeaderView.ResizeMode.Interactive);h.setStretchLastSection(True);h.setMinimumSectionSize(65)
        for i,(title,_) in enumerate(columns):self.view.setColumnWidth(i,200 if i==0 else 115)
        for i in status_columns:self.view.setItemDelegateForColumn(i,StatusDelegate(theme,self.view))
        l.addWidget(self.view,1);self.hint=label('Loading records…','muted');l.addWidget(self.hint)
    def selected(self):return [dict(self.model.rows[self.proxy.mapToSource(i).row()]) for i in self.view.selectionModel().selectedRows()]
    def view_state(self):
        return ({identity(r) for r in self.selected() if identity(r)},self.view.verticalScrollBar().value(),
                self.search.text(),self.view.horizontalScrollBar().value(),self.view.horizontalHeader().sortIndicatorSection(),
                self.view.horizontalHeader().sortIndicatorOrder())
    def restore_view(self,state):
        selected,pos,query,hpos,column,order=state
        self.search.setText(query);self.view.sortByColumn(column,order)
        counts={}
        for r in self.model.rows:
            key=identity(r);counts[key]=counts.get(key,0)+1
        for i,r in enumerate(self.model.rows):
            key=identity(r)
            if key in selected and counts[key]==1:
                index=self.proxy.mapFromSource(self.model.index(i,0))
                if index.isValid():self.view.selectionModel().select(index,QItemSelectionModel.SelectionFlag.Select|QItemSelectionModel.SelectionFlag.Rows)
        self.view.verticalScrollBar().setValue(pos);self.view.horizontalScrollBar().setValue(hpos)
    def set_rows(self,rows):
        selected={identity(r) for r in self.selected()};selected.discard(None);bar=self.view.verticalScrollBar();pos=bar.value();horizontal=self.view.horizontalScrollBar().value();changed=self.model.replace(rows)
        if changed:
            counts={}
            for r in self.model.rows:
                k=identity(r);counts[k]=counts.get(k,0)+1
            sm=self.view.selectionModel()
            for i,r in enumerate(self.model.rows):
                k=identity(r)
                if k in selected and counts[k]==1:
                    idx=self.proxy.mapFromSource(self.model.index(i,0))
                    if idx.isValid():sm.select(idx,QItemSelectionModel.SelectionFlag.Select|QItemSelectionModel.SelectionFlag.Rows)
            if self.select_first and not self._loaded and self.proxy.rowCount() and not self.selected():self.view.selectRow(0)
            bar.setValue(pos)
            self.view.horizontalScrollBar().setValue(horizontal)
        self._loaded=self._loaded or bool(self.model.rows);self.hint.setText(f'{len(self.model.rows):,} records loaded' if self.model.rows else 'No records to display')
        if self.on_rows:self.on_rows(self.model.rows)
