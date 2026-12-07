"""Career-Ops — native Qt frontend.
Requires PySide6-Essentials. No browser UI. No production data is read by this file.
Run --preview for isolated visual fixtures. Supply a real adapter to run production.
"""
from __future__ import annotations
import argparse
import copy
import math
import sys
import time
from pathlib import Path
from PySide6.QtCore import Qt, QSize, QByteArray, QAbstractTableModel, QModelIndex, QItemSelectionModel, Signal, QObject, QRectF, QSortFilterProxyModel, QTimer, QEvent
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor, QFont, QKeySequence, QShortcut, QPalette, QTextCursor, QTextCharFormat, QTextBlockFormat, QPen, QLinearGradient, QBrush, QPainterPath
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QFrame, QLabel, QPushButton, QToolButton, QLineEdit, QComboBox, QCheckBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QProgressBar, QTableView, QStyledItemDelegate, QHBoxLayout, QVBoxLayout, QGridLayout, QStackedWidget, QScrollArea, QSplitter, QSizePolicy, QHeaderView, QDialog, QFileDialog, QInputDialog, QMessageBox, QMenu, QAbstractItemView, QStyle, QBoxLayout, QLayout)

# Champagne Gold — identical component geometry in both modes.
LIGHT = dict(bg='#F8F5EF',side='#F3EEE6',panel='#FFFCF7',input='#FAF7F1',text='#25221E',muted='#70675C',line='#E5DCD0',hover='#F0E8DC',primary='#D8A94F',primaryhover='#C9993E',onprimary='#241B0E',selected='#F3DFB8',accent='#8B5B16',green='#28673B',greenbg='#E3F0DF',red='#A52D39',redbg='#F9E4E3',dangerhover='#F2D2D0',amber='#925A14',amberbg='#FAEBD1',blue='#305A88',bluebg='#E5EEF8',purplebg='#EEE5F5',neutralbg='#EFEAE0',neutral='#70675C',disabled='#91877A',gold='#B77B23',goldend='#E7B65A',track='#E8DFD1',metricpurple='#674590')
DARK = dict(bg='#121212',side='#151515',panel='#1B1A19',input='#22211F',text='#F5F0E8',muted='#B9B0A3',line='#39332B',hover='#2B2823',primary='#E9B75D',primaryhover='#F2C776',onprimary='#21180C',selected='#493719',accent='#F1C77D',green='#9CDB9B',greenbg='#253924',red='#F18E8B',redbg='#412326',dangerhover='#532B2E',amber='#F0BD6F',amberbg='#44321B',blue='#A0CBEF',bluebg='#24384A',purplebg='#352842',neutralbg='#2B2823',neutral='#B9B0A3',disabled='#837B70',gold='#E0A94C',goldend='#FFE0A0',track='#36322E',metricpurple='#C7A8F0')
ICONS = {
 'layers':'<path d="m12 3 9 5-9 5-9-5 9-5Z M3 12l9 5 9-5M3 16l9 5 9-5"/>',
 'cube':'<path d="m12 2 10 5.5v9L12 22 2 16.5v-9L12 2Z M2 7.5l10 5.7 10-5.7M12 13.2V22 M8 8h.01M16 8h.01M7 15h.01M17 15h.01"/>',
 'send':'<path d="m22 2-7 20-4-9-9-4Z M22 2 11 13"/>',
 'play':'<path d="m6 3 14 9-14 9V3Z"/>','pause':'<path d="M9 5v14M15 5v14"/>','stop':'<rect x="5" y="5" width="14" height="14" rx="2"/>','skip':'<path d="m4 5 8 7-8 7V5Zm9 0 8 7-8 7V5Z"/>',
 'check':'<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 6-7"/>','x':'<path d="M18 6 6 18M6 6l12 12"/>','filter':'<path d="M4 4h16l-6 7v6l-4 3v-9L4 4Z"/>',
 'search':'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>','database':'<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14c0 4 18 4 18 0V5M3 12c0 4 18 4 18 0"/>',
 'terminal':'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="m7 9 3 3-3 3M12 16h5"/>','file':'<path d="M6 3h8l4 4v14H6zM14 3v5h5M9 13h6M9 17h6"/>',
 'settings':'<path d="M10 2h4l1 3 3 1 3 3-1 3 1 3-3 3-3 1-1 3h-4l-1-3-3-1-3-3 1-3-1-3 3-3 3-1 1-3Z"/><circle cx="12" cy="12" r="3"/>',
 'spark':'<path d="m12 3 2 6 6 2-6 2-2 7-2-7-6-2 6-2 2-6Z M20 2v4m-2-2h4"/>','key':'<circle cx="8" cy="15" r="4"/><path d="m11 12 8-8 2 2-2 2 1 1-2 2-1-1-3 3"/>',
 'tag':'<path d="M3 12V4h8l10 10-7 7L3 12Z"/><circle cx="7.5" cy="8.5" r="1"/>','list':'<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
 'users':'<circle cx="9" cy="7" r="3"/><path d="M2 21v-3a7 7 0 0 1 14 0v3M17 4a3 3 0 0 1 0 6M22 21v-3a6 6 0 0 0-4-6"/>','save':'<path d="M4 3h13l4 4v14H3V3h1ZM7 3v7h10V3M7 21v-8h10v8"/>',
 'bookmark':'<path d="M6 3h12v18l-6-4-6 4V3Z"/>','sun':'<circle cx="12" cy="12" r="4"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M5 19l2-2M17 7l2-2"/>',
 'moon':'<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z"/>',
 'home':'<path d="m3 10 9-7 9 7M5 9v12h14V9M10 21v-7h4v7"/>','more':'<path d="M5 12h.01M12 12h.01M19 12h.01"/>','eye':'<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>',
 'mail':'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 6 9 7 9-7"/>','shield':'<path d="m12 3 9 4v6c0 5-9 9-9 9s-9-4-9-9V7l9-4Z M8 12l3 3 5-6"/>','plus':'<path d="M12 5v14M5 12h14"/>','refresh':'<path d="M20 7a9 9 0 1 0 1 8M20 2v6h-6"/>','chevron':'<path d="m7 10 5 5 5-5"/>','alert':'<path d="M12 3 22 21H2L12 3ZM12 9v5M12 17h.01"/>','clock':'<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/>',
 'pulse':'<path d="M2 12h5l3-7 4 14 3-7h5"/>','hourglass':'<path d="M6 3h12M6 21h12M7 3v4l5 5 5-5V3M7 21v-4l5-5 5 5v4"/>','chart':'<path d="M3 21h18M5 18v-5h3v5M11 18V8h3v10M17 18V3h3v15"/>'}
_icon_cache={}
def _render_svg_pixmap(name,color,size):
    svg=f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round">{ICONS.get(name,ICONS["file"])}</svg>'
    p=QPixmap(size*2,size*2);p.fill(Qt.GlobalColor.transparent);painter=QPainter(p);QSvgRenderer(QByteArray(svg.encode())).render(painter);painter.end();p.setDevicePixelRatio(2)
    return p
def icon(name,color,size=20,disabled_color=None):
    key=(name,color,size,disabled_color)
    if key not in _icon_cache:
        ic=QIcon(_render_svg_pixmap(name,color,size))
        if disabled_color:
            ic.addPixmap(_render_svg_pixmap(name,disabled_color,size),QIcon.Mode.Disabled)
        _icon_cache[key]=ic
    return _icon_cache[key]

def stylesheet(t):
    s='''QWidget {background:transparent;color:@text;font-family:-apple-system, "SF Pro Text", "Segoe UI", "DejaVu Sans", sans-serif;font-size:14px;}
    QMainWindow,QWidget#root,QWidget#page,QScrollArea,QStackedWidget {background:@bg;} QStackedWidget#navStack {background:@side;}
    QFrame#sidebar {background:@side;border-right:1px solid @line;}
    QFrame#header {background:@side;border-bottom:1px solid @line;}
    QFrame#panel {background:@panel;border:1px solid @line;border-radius:14px;}
    QFrame#metricCard {background:@panel;border:1px solid @line;border-radius:13px;}
    QFrame#metricCard:hover {border:1px solid @muted;}
    QLabel#title {font-size:28px;font-weight:700;} QLabel#section {font-size:17px;font-weight:650;}
    QLabel#brand {font-size:18px;font-weight:700;} QLabel#muted {color:@muted;font-size:13px;}
    QLabel#hint {color:@muted;font-size:12px;}
    QLabel#fieldlabel {color:@muted;font-size:12.5px;font-weight:550;}
    QLabel#caption {color:@muted;font-size:11.5px;font-weight:650;letter-spacing:1px;}
    QLabel#metric {font-size:27px;font-weight:700;} QLabel#logtime {color:@muted;font-family:"SF Mono",Menlo,Consolas,monospace;font-size:12px;}
    QPushButton,QToolButton {background:@input;border:1px solid @line;border-radius:9px;padding:0 14px;min-height:34px;font-weight:600;color:@text;}
    QPushButton:hover,QToolButton:hover {background:@hover;border:1px solid @muted;} QPushButton:pressed {background:@selected;}
    QPushButton#primary {background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 @goldend,stop:1 @primary);color:@onprimary;border:1px solid @gold;}
    QPushButton#primary:hover {background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 @goldend,stop:1 @primaryhover);border:1px solid @gold;}
    QPushButton#danger {background:@redbg;color:@red;border:1px solid @line;}
    QPushButton#danger:hover {background:@dangerhover;border:1px solid @red;}
    QPushButton#chipVar {background:@selected;color:@accent;border:1px solid @line;border-radius:6px;padding:2px 9px;min-height:24px;font-size:12px;font-weight:600;}
    QPushButton#chipVar:hover {border:1px solid @accent;}
    QPushButton#nav {text-align:left;padding-left:16px;background:transparent;border:0;border-radius:9px;font-weight:500;min-height:38px;}
    QPushButton#nav:checked,QPushButton#switch:checked {background:@selected;color:@accent;font-weight:650;}
    QPushButton#nav:hover {background:@hover;border:0;} QPushButton#nav:checked:hover {background:@selected;border:0;}
    QPushButton#switch {background:@input;border:1px solid @line;border-radius:9px;}
    QPushButton#switch:checked {border:1px solid @selected;}
    QPushButton:disabled,QToolButton:disabled {color:@disabled;background:@hover;border:1px solid @line;}
    QPushButton#primary:disabled,QPushButton#danger:disabled {color:@disabled;background:@hover;border:1px solid @line;}
    QPushButton#nav:disabled {background:transparent;border:0;}
    QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox,QPlainTextEdit {background:@input;border:1px solid @line;border-radius:8px;padding:6px 10px;selection-background-color:@selected;selection-color:@text;}
    QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox {min-height:24px;}
    QLineEdit:hover,QComboBox:hover,QSpinBox:hover,QDoubleSpinBox:hover,QPlainTextEdit:hover {border:1px solid @muted;}
    QLineEdit:focus,QComboBox:focus,QSpinBox:focus,QDoubleSpinBox:focus,QPlainTextEdit:focus,QPushButton:focus,QCheckBox:focus {border:1px solid @accent;}
    QLineEdit:disabled,QComboBox:disabled,QSpinBox:disabled,QDoubleSpinBox:disabled,QPlainTextEdit:disabled {background:@hover;color:@disabled;border:1px solid @line;}
    QFrame#chipBox {background:@input;border:1px solid @line;border-radius:8px;}
    QFrame#chipBox:hover {border:1px solid @muted;}
    QFrame#chipBox[focused="true"] {border:1px solid @accent;}
    QScrollArea#chipScroll,QWidget#chipInner {background:transparent;border:0;}
    QComboBox {padding-right:26px;} QComboBox::drop-down {subcontrol-origin:padding;subcontrol-position:top right;width:24px;border:0;}
    QComboBox::down-arrow {image:url("@arrowpath");width:14px;height:14px;}
    QSpinBox,QDoubleSpinBox {padding-right:28px;}
    QSpinBox::up-button,QDoubleSpinBox::up-button {subcontrol-origin:border;subcontrol-position:top right;width:24px;border-left:1px solid @line;border-bottom:1px solid @line;border-top-right-radius:7px;background:transparent;}
    QSpinBox::down-button,QDoubleSpinBox::down-button {subcontrol-origin:border;subcontrol-position:bottom right;width:24px;border-left:1px solid @line;border-bottom-right-radius:7px;background:transparent;}
    QSpinBox::up-button:hover,QDoubleSpinBox::up-button:hover,QSpinBox::down-button:hover,QDoubleSpinBox::down-button:hover {background:@hover;}
    QSpinBox::up-arrow,QDoubleSpinBox::up-arrow {image:url("@uppath");width:11px;height:11px;}
    QSpinBox::down-arrow,QDoubleSpinBox::down-arrow {image:url("@downpath");width:11px;height:11px;}
    QComboBox QAbstractItemView,QMenu {background:@panel;color:@text;border:1px solid @line;selection-background-color:@selected;selection-color:@text;padding:4px;}
    QCheckBox {spacing:8px;} QCheckBox::indicator {width:17px;height:17px;border:1px solid @disabled;border-radius:5px;background:@input;} QCheckBox::indicator:hover {border:1px solid @accent;} QCheckBox::indicator:checked {background:@primary;border:1px solid @primary;image:url("@checkpath");} QCheckBox::indicator:disabled {background:@hover;border:1px solid @line;}
    QProgressBar {background:@line;border:0;border-radius:4px;text-align:center;} QProgressBar::chunk {background:@gold;border-radius:4px;}
    QTableView {background:@panel;border:1px solid @line;border-radius:10px;alternate-background-color:@bg;gridline-color:transparent;selection-background-color:@selected;selection-color:@text;outline:0;}
    QTableView::item {padding:4px 10px;border-bottom:1px solid @line;}
    QHeaderView::section {background:@side;color:@muted;border:0;border-bottom:1px solid @line;padding:8px 10px;font-size:12.5px;font-weight:600;}
    QPlainTextEdit#logView {background:@input;border:1px solid @line;border-radius:10px;padding:8px 10px;font-family:"SF Mono", Menlo, Consolas, "Cascadia Mono", "DejaVu Sans Mono", monospace;font-size:12.5px;}
    QScrollArea {border:0;} QScrollBar:vertical {background:transparent;width:8px;margin:2px;} QScrollBar::handle:vertical {background:@line;min-height:28px;border-radius:4px;} QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
    QScrollBar:horizontal {background:transparent;height:7px;margin:2px;} QScrollBar::handle:horizontal {background:@line;min-width:28px;border-radius:3px;} QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal {width:0;}
    QSplitter::handle {background:transparent;} QSplitter::handle:hover {background:@selected;}
    QDialog,QMessageBox {background:@bg;}
    '''
    import tempfile
    p=Path(tempfile.gettempdir())/f'career_ops_check_{t["onprimary"].lstrip("#")}.svg'
    try: p.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 16 16"><path d="m3 8 3 3 7-7" fill="none" stroke="{t["onprimary"]}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',encoding='utf-8')
    except OSError: pass
    arrow=p.with_name(f'career_ops_arrow_{t["text"].lstrip("#")}.svg')
    try: arrow.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 14 14"><path d="m3 5 4 4 4-4" fill="none" stroke="{t["text"]}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>',encoding='utf-8')
    except OSError: pass
    up_svg=p.with_name(f'career_ops_up_{t["muted"].lstrip("#")}.svg')
    try: up_svg.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 12 12"><path d="m2.5 7.5 3.5-3.5 3.5 3.5" fill="none" stroke="{t["muted"]}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>',encoding='utf-8')
    except OSError: pass
    down_svg=p.with_name(f'career_ops_down_{t["muted"].lstrip("#")}.svg')
    try: down_svg.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="12" height="12" viewBox="0 0 12 12"><path d="m2.5 4.5 3.5 3.5 3.5-3.5" fill="none" stroke="{t["muted"]}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>',encoding='utf-8')
    except OSError: pass
    s=s.replace('@checkpath',p.as_posix()).replace('@arrowpath',arrow.as_posix()).replace('@uppath',up_svg.as_posix()).replace('@downpath',down_svg.as_posix())
    for k in sorted(t,key=len,reverse=True): s=s.replace('@'+k,t[k])
    return s

def txt(value='',kind=None):
    w=QLabel(str(value)); w.setTextFormat(Qt.TextFormat.PlainText)
    if kind:w.setObjectName(kind)
    return w

def layout_for(widget,vertical=True,margins=(0,0,0,0),gap=10):
    l=QVBoxLayout(widget) if vertical else QHBoxLayout(widget); l.setContentsMargins(*margins);l.setSpacing(gap);return l

def box(vertical=True,gap=10,margins=(0,0,0,0)):
    w=QWidget();return w,layout_for(w,vertical,margins,gap)

class AdaptiveRow(QWidget):
    """Stack an action/form row when its controls no longer fit side by side."""
    def __init__(self, gap=10):
        super().__init__()
        self.row = layout_for(self, False, gap=gap)
        self.row.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)

    def minimumSizeHint(self):
        result = super().minimumSizeHint()
        widths = [self.row.itemAt(i).minimumSize().width() for i in range(self.row.count())]
        result.setWidth(max(widths, default=0))
        return result

    def reflow(self):
        items = [self.row.itemAt(i) for i in range(self.row.count())]
        items = [i for i in items if i.widget() is not None and not i.widget().isHidden()]
        required = sum(i.minimumSize().width() for i in items) + self.row.spacing() * max(len(items)-1, 0)
        direction = (QBoxLayout.Direction.TopToBottom if self.width() < required
                     else QBoxLayout.Direction.LeftToRight)
        if self.row.direction() != direction:
            self.row.setDirection(direction)
            self.updateGeometry()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.reflow()

    def showEvent(self, event):
        super().showEvent(event)
        self.reflow()

def status_kind(value):
    v=str(value).strip().lower().replace('_',' ')
    if v in ('applied','drafted','sent','ready','running','healthy','reviewed','called','confirmed','configured','connected','verified','valid','valid file','file ok','active'):return 'green'
    if v in ('failed','not applied','error','blocked','invalid','missing file','unavailable','check failed'):return 'red'
    if v in ('skipped','needs review','unconfirmed','paused','outcome unclear','pending','deferred','needs setup','unsaved changes','authentication required','rate limited (valid)','verified (alt model)'):return 'amber'
    if v in ('queued','in pipeline','match','info','browser profile ready'):return 'blue'
    return 'neutral'

def set_pill_style(label, text, kind, theme):
    bg=theme.get(kind+'bg',theme['neutralbg']);fg=theme.get(kind,theme['muted'])
    label.setText(str(text))
    label.setStyleSheet(f'background:{bg};color:{fg};border:1px solid {theme["line"]};border-radius:10px;padding:3px 10px;font-size:12px;font-weight:650;')

def pill_label(text, kind, theme):
    w=QLabel();w.setTextFormat(Qt.TextFormat.PlainText);w.setSizePolicy(QSizePolicy.Policy.Maximum,QSizePolicy.Policy.Fixed);set_pill_style(w,text,kind,theme);return w

class Bridge(QObject):
    """Worker -> UI signal interface. Adapter may emit from any worker thread.
    snapshot(bot, patch): status/counters/progress/current_role/resume/eta/tables/fields
    event(bot, record): {time, level, message}; review(bot, request): explicit approval dialog
    request_finished(bot, {action, ok, message}) is optional feedback, never a success inference.
    """
    snapshot=Signal(str,dict);event=Signal(str,dict);review=Signal(str,dict);request_finished=Signal(str,dict)

class DisconnectedAdapter:
    def bind(self,bridge): self.bridge=bridge
    def capabilities(self,bot): return set()
    def request(self,bot,action,payload): raise RuntimeError('Backend adapter not connected')
    def can_close(self): return True

class Chips(QWidget):
    """Editable list, wraps by using a compact horizontally scrolling chip row."""
    def __init__(self,theme):
        super().__init__();self.theme=theme;self.values=[];self.setMinimumHeight(40)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Fixed)
        outer=layout_for(self,False,(0,0,0,0),0)
        self.box_frame=QFrame();self.box_frame.setObjectName('chipBox');self.box_frame.setProperty('focused',False);self.box_frame.setMinimumHeight(40)
        fl=layout_for(self.box_frame,False,(6,4,6,4),4)
        self.scroll=QScrollArea();self.scroll.setObjectName('chipScroll');self.scroll.setWidgetResizable(True);self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff);self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded);self.scroll.setFixedHeight(32)
        self.inner,self.row=box(False,6,(0,0,0,0));self.inner.setObjectName('chipInner');self.scroll.setWidget(self.inner);fl.addWidget(self.scroll,1)
        outer.addWidget(self.box_frame,1)
        self.entry=QLineEdit();self.entry.setPlaceholderText('Add job title…');self.entry.setMinimumWidth(110);self.entry.setStyleSheet('border:0;background:transparent;padding:2px 4px;min-height:24px;');self.entry.returnPressed.connect(self.commit);self.entry.installEventFilter(self);self.row.addWidget(self.entry,1)
    def eventFilter(self,obj,ev):
        if obj is self.entry and ev.type() in (QEvent.Type.FocusIn,QEvent.Type.FocusOut):
            self.box_frame.setProperty('focused',ev.type()==QEvent.Type.FocusIn)
            self.box_frame.style().unpolish(self.box_frame);self.box_frame.style().polish(self.box_frame)
        return super().eventFilter(obj,ev)
    def commit(self):
        for v in self.entry.text().split(','):
            v=v.strip()
            if v and v not in self.values:self.values.append(v)
        self.entry.clear();self.redraw()
    def redraw(self):
        while self.row.count()>1:
            it=self.row.takeAt(0);w=it.widget()
            if w:w.hide();w.setParent(None);w.deleteLater()
        for i,v in enumerate(self.values):
            b=QPushButton(v.replace('&','&&')+'  ×');b.setCursor(Qt.CursorShape.PointingHandCursor);b.setToolTip('Remove '+v);b.setStyleSheet(f'background:{self.theme["selected"]};color:{self.theme["accent"]};border:1px solid {self.theme["line"]};border-radius:6px;padding:1px 9px;min-height:24px;font-size:13px;font-weight:500;');b.clicked.connect(lambda _=False,value=v:self.remove(value));self.row.insertWidget(i,b)
    def remove(self,v):self.values.remove(v);self.redraw()
    def value(self):return list(dict.fromkeys(self.values+[v.strip() for v in self.entry.text().split(',') if v.strip()]))
    def set_value(self,v):self.values=list(v) if isinstance(v,list) else [x.strip() for x in str(v or '').split(',') if x.strip()];self.entry.clear();self.redraw()

class RecordModel(QAbstractTableModel):
    def __init__(self,columns):super().__init__();self.columns=columns;self.rows=[]
    def rowCount(self,parent=QModelIndex()):return 0 if parent.isValid() else len(self.rows)
    def columnCount(self,parent=QModelIndex()):return 0 if parent.isValid() else len(self.columns)
    def headerData(self,section,orientation,role=Qt.ItemDataRole.DisplayRole):
        if role==Qt.ItemDataRole.DisplayRole and orientation==Qt.Orientation.Horizontal:return self.columns[section][0]
    def data(self,index,role=Qt.ItemDataRole.DisplayRole):
        if index.isValid() and role==Qt.ItemDataRole.DisplayRole:
            value=self.rows[index.row()].get(self.columns[index.column()][1])
            return '' if value is None else str(value)
    def replace(self,rows):
        new=[dict(r) for r in rows]
        if new==self.rows:return False
        self.beginResetModel();self.rows=new;self.endResetModel();return True

class BadgeDelegate(QStyledItemDelegate):
    def __init__(self,theme,parent=None):super().__init__(parent);self.theme=theme
    def paint(self,painter,option,index):
        value=str(index.data() or '');k=status_kind(value);t=self.theme
        if k=='neutral':return super().paint(painter,option,index)
        painter.save();painter.setRenderHint(QPainter.RenderHint.Antialiasing);painter.setPen(Qt.PenStyle.NoPen)
        if option.state & QStyle.StateFlag.State_Selected:painter.fillRect(option.rect,QColor(t['selected']))
        f=painter.font();f.setWeight(QFont.Weight.DemiBold);f.setPointSizeF(max(8.5,f.pointSizeF()-0.5));painter.setFont(f)
        fm=painter.fontMetrics();w=min(option.rect.width()-16,fm.horizontalAdvance(value)+20)
        r=QRectF(option.rect.left()+8,option.rect.top()+7,max(28,w),max(18,option.rect.height()-14))
        painter.setBrush(QColor(t[k+'bg']));painter.drawRoundedRect(r,6.5,6.5);painter.setPen(QColor(t[k]));painter.drawText(r,Qt.AlignmentFlag.AlignCenter,fm.elidedText(value,Qt.TextElideMode.ElideRight,int(r.width()-8)));painter.restore()

class Records(QWidget):
    COMPACT_KEYS={'status','outcome','email_status','phone_status','boost_mode','samples','errors','seen','rank','score','coverage','must_have','recorded_at','created','role_family'}
    def __init__(self,columns,theme,search=True):
        super().__init__();self.columns=columns;self.model=RecordModel(columns);self.proxy=QSortFilterProxyModel(self);self.proxy.setSourceModel(self.model);self.proxy.setFilterKeyColumn(-1);self.proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.view=QTableView();self.view.setModel(self.proxy);self.view.setFrameShape(QFrame.Shape.NoFrame);self.view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows);self.view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection);self.view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers);self.view.setShowGrid(False);self.view.setAlternatingRowColors(True);self.view.verticalHeader().hide();self.view.verticalHeader().setDefaultSectionSize(38);hdr=self.view.horizontalHeader();hdr.setMinimumSectionSize(74);hdr.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter);hdr.setHighlightSections(False);self.view.setSortingEnabled(True)
        for i,(_,key) in enumerate(columns):
            if key in ('status','outcome','email_status','phone_status','file_status'):self.view.setItemDelegateForColumn(i,BadgeDelegate(theme,self.view))
            hdr.setSectionResizeMode(i,QHeaderView.ResizeMode.ResizeToContents if key in self.COMPACT_KEYS else QHeaderView.ResizeMode.Stretch)
        l=layout_for(self,gap=6);self.search=QLineEdit();self.search.setPlaceholderText('Search records…');self.search.textChanged.connect(self.proxy.setFilterFixedString)
        if search:l.addWidget(self.search)
        l.addWidget(self.view,1);self.hint=txt('No records loaded','muted');l.addWidget(self.hint)
    def view_state(self):
        return ({row['id'] for row in self.selected() if row.get('id') not in ('',None)},
                self.view.verticalScrollBar().value(),self.search.text())
    def restore_view(self,state):
        ids,scroll,search=state
        self.search.setText(search)
        indices={}
        for i,row in enumerate(self.model.rows):
            ident=row.get('id')
            if ident in ids:indices[ident]=i if ident not in indices else None
        for i in indices.values():
            if i is not None:
                index=self.proxy.mapFromSource(self.model.index(i,0))
                if index.isValid():
                    self.view.selectionModel().select(index,QItemSelectionModel.SelectionFlag.Select|QItemSelectionModel.SelectionFlag.Rows)
        self.view.verticalScrollBar().setValue(scroll)
    def set_rows(self,rows):
        previous=self.view_state()
        if self.model.replace(rows):self.restore_view(previous)
        self.hint.setText(f'{len(rows)} records loaded' if rows else 'No records to display')
    def selected(self):return [dict(self.model.rows[self.proxy.mapToSource(i).row()]) for i in self.view.selectionModel().selectedRows()]

DICE_NAV=[('Apply Jobs','play'),('Résumés','file'),('Job Outcomes','database'),('Settings','settings'),('AI Training','spark'),('AI & Keys','key'),('Keyword Suggestions','tag'),('Logs','list')]
OUT_NAV=[('Dashboard','layers'),('Jobs & Contacts','users'),('Templates & AI','mail'),('Email Config','settings'),('Duplicate Prevention','shield'),('Custom Filters','filter'),('Logs','list')]
DICE_COLS=[('Job title','title'),('Company','company'),('Location','location'),('Outcome','outcome')]
OUT_COLS=[('Job title','title'),('Company','company'),('Recruiter','recruiter'),('Email status','email_status'),('Phone status','phone_status')]
# (field key, label, type, optional choices); settings keys follow the local handoff.
EMP=[('All','ALL'),('Full time','FULLTIME'),('Contract','CONTRACTS'),('Part time','PARTTIME'),('Third party','THIRD_PARTY')]
DATES=[('Any time','ALL'),('Last 24 hours','ONE'),('Last 3 days','THREE'),('Last 7 days','SEVEN'),('Last 14 days','FOURTEEN'),('Last 21 days','TWENTY_ONE')]
WORK=[('Any','ALL'),('Remote','REMOTE'),('On-site','ONSITE'),('Hybrid','HYBRID')]
BANK=[('resume_selection_mode','Selection mode','choice',[('ATS bank','ats'),('Existing matcher','existing'),('Combined','combined')]),('ats_bank_minimum','Minimum ATS alignment','percent'),('ats_bank_coverage','Assessed coverage','percent'),('ats_readability_minimum','Readability floor','percent'),('ats_confidence_minimum','Confidence floor','percent'),('hybrid_legacy_weight','Legacy weight','percent'),('ats_bank_margin','Close-score margin','percent')]

def finite_nonnegative(value):
    """Accept numeric telemetry only; missing/invalid values are unknown."""
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<0:
        return None
    return float(value)


def clock_text(seconds):
    if seconds is None:return '—'
    n=int(max(0,seconds));h,r=divmod(n,3600);m,sec=divmod(r,60)
    return f'{h:02d}:{m:02d}:{sec:02d}'


class RunClock:
    """Per-bot display clock. Worker telemetry is authoritative; no worker control here."""
    def __init__(self):
        self.run_id=None;self.status='offline';self.elapsed=None;self.remaining=None
        self.done=None;self.total=None;self.anchor=time.monotonic();self.retired_ids=set()
    def values(self,now=None):
        now=time.monotonic() if now is None else now
        delta=max(0,now-self.anchor) if self.status=='running' else 0
        elapsed=None if self.elapsed is None else self.elapsed+delta
        remaining=None if self.remaining is None else max(0,self.remaining-delta)
        return elapsed,remaining
    def ingest(self,patch,now=None):
        now=time.monotonic() if now is None else now
        elapsed,remaining=self.values(now);old=self.status
        status=patch.get('status',old);data=patch.get('run_telemetry')
        incoming_id=str(data['run_id']) if isinstance(data,dict) and data.get('run_id') else None
        if incoming_id and incoming_id in self.retired_ids:
            return
        if status in ('offline','ready','idle') or (status in ('preparing','running') and old in ('offline','ready','idle','stopped','completed','failed') and not (old=='preparing' and status=='running')):
            self.run_id=None;elapsed=remaining=None;self.done=self.total=None
        # Complete telemetry sample for the current run; never infer from legacy counters.
        if isinstance(data,dict) and incoming_id and status not in ('offline','ready','idle'):
            if self.run_id and incoming_id!=self.run_id:
                self.retired_ids.add(self.run_id)
                if len(self.retired_ids)>64:self.retired_ids=set(list(self.retired_ids)[-32:])
            self.run_id=incoming_id;elapsed=finite_nonnegative(data.get('elapsed_seconds'));remaining=finite_nonnegative(data.get('remaining_seconds'))
            done=finite_nonnegative(data.get('processed'));total=finite_nonnegative(data.get('total'))
            self.done=int(done) if done is not None and done.is_integer() else None
            self.total=int(total) if total is not None and total.is_integer() else None
            if self.total is not None and self.done is not None and self.done>self.total:self.total=None
        if status in ('stopped','failed'):remaining=None
        if status=='completed' and remaining is not None:remaining=0
        self.elapsed=elapsed;self.remaining=remaining;self.status=status;self.anchor=now
    def percent(self):
        return 100*self.done/self.total if self.done is not None and self.total else None
    def count_text(self):
        if self.done is None:return 'Jobs processed'
        return f'{self.done:,} / {self.total:,} jobs' if self.total is not None else f'{self.done:,} processed'


class PulseDial(QWidget):
    """Compact vector-painted gauge; redraw only when the confirmed progress changes."""
    def __init__(self,theme,clock):
        super().__init__();self.theme=theme;self.clock=clock;self.setFixedSize(156,156);self.setAccessibleName('Run progress');self.last=None
    def refresh(self):
        value=(self.clock.percent(),self.clock.count_text(),self.clock.status)
        if value!=self.last:
            self.last=value;self.setAccessibleDescription(f'{value[0]:.0f}% — {value[1]}' if value[0] is not None else value[1]+' — percentage unknown');self.update()
    def paintEvent(self,event):
        t=self.theme;c=self.clock;p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r=QRectF(14,14,128,128);p.setPen(QPen(QColor(t['track']),1));p.drawEllipse(QRectF(5,5,146,146))
        pen=QPen(QColor(t['track']),10,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap);p.setPen(pen);p.drawEllipse(r)
        pct=c.percent()
        if pct is not None and pct>0:
            grad=QLinearGradient(25,135,130,20);grad.setColorAt(0,QColor(t['gold']));grad.setColorAt(1,QColor(t['goldend']));pen.setBrush(QBrush(grad));p.setPen(pen);p.drawArc(r,90*16,-int(360*16*pct/100))
        p.setPen(QColor(t['accent']));f=QFont('SF Pro Text' if sys.platform=='darwin' else 'Segoe UI');f.setPixelSize(14);f.setWeight(QFont.Weight.DemiBold);p.setFont(f);pulse=QPainterPath();pulse.moveTo(64,47);pulse.lineTo(72,47);pulse.lineTo(76,39);pulse.lineTo(81,55);pulse.lineTo(85,47);pulse.lineTo(92,47);p.setPen(QPen(QColor(t['accent']),1.6,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin));p.drawPath(pulse)
        f.setPixelSize(29);f.setWeight(QFont.Weight.Bold);p.setFont(f);p.setPen(QColor(t['text']));p.drawText(QRectF(12,56,132,40),Qt.AlignmentFlag.AlignCenter,'—' if pct is None else f'{pct:.0f}%')
        f.setPixelSize(11);f.setWeight(QFont.Weight.Normal);p.setFont(f);p.setPen(QColor(t['muted']));p.drawText(QRectF(8,96,140,20),Qt.AlignmentFlag.AlignCenter,p.fontMetrics().elidedText(c.count_text(),Qt.TextElideMode.ElideRight,135));p.end()


class ProgressDock(QWidget):
    """One small upper-right widget, not a full-width status panel."""
    def __init__(self,page):
        super().__init__();self.page=page;self.clock=page.app.run_clocks[page.bot];self.setSizePolicy(QSizePolicy.Policy.Maximum,QSizePolicy.Policy.Preferred)
        l=layout_for(self,False,(0,0,0,0),12);self.dial=PulseDial(page.t,self.clock);l.addWidget(self.dial)
        side,sl=box(True,5);side.setMinimumWidth(168);self.status=txt('Offline','muted');sl.addWidget(self.status)
        self.elapsed=txt('—');self.remaining=txt('—')
        for name,ic,label in [('Elapsed','clock',self.elapsed),('Remaining (est.)','hourglass',self.remaining)]:
            row,rl=box(False,7);rl.addWidget(page.glyph(ic,20,page.t['accent']));words,wl=box(True,0);wl.addWidget(txt(name,'muted'));label.setStyleSheet('font-size:18px;font-weight:700;');wl.addWidget(label);rl.addWidget(words,1);sl.addWidget(row)
        controls,cl=box(False,5)
        for key,name,ic in [('pause','Pause / Resume','pause'),('skip','Skip job','skip'),('stop','Stop','stop')]:
            b=page.btn('',key,ic,'danger' if key=='stop' else None);b.setFixedWidth(42);b.setAccessibleName(name);b.setProperty('controlLabel',name);page.run_buttons[key]=b;cl.addWidget(b)
        sl.addWidget(controls);l.addWidget(side);self.timer=QTimer(self);self.timer.setInterval(1000);self.timer.timeout.connect(self.refresh);self.refresh()
    def showEvent(self,event):super().showEvent(event);self.refresh()
    def hideEvent(self,event):self.timer.stop();super().hideEvent(event)
    def refresh(self):
        t=self.page.t;c=self.clock;e,r=c.values();self.dial.refresh();self.elapsed.setText(clock_text(e));self.remaining.setText('Recalculating' if r==0 and c.status=='running' and c.percent()!=100 else clock_text(r));self.status.setText(c.status.replace('_',' ').title());self.status.setStyleSheet(f'color:{t.get(status_kind(c.status),t["muted"])};font-weight:600;')
        active=self.isVisible() and c.status=='running' and (e is not None or r is not None)
        if active and not self.timer.isActive():self.timer.start()
        elif not active:self.timer.stop()

class WorkspacePage(QWidget):
    def __init__(self,app,bot,name):
        super().__init__();self.app=app;self.bot=bot;self.name=name;self.fields={};self.tables={};self.log_views=[];self.action_buttons=[];self.run_buttons={};self.metrics={};self.metric_cards=[];self.adaptive_layouts=[];self.last_log_seq=0;self.current_status='offline';self._dirty_fields=set();self._dirty_callbacks=[];self._hydrating=False;self._status_pills={};self._handlers={};self.setObjectName('page')
        self.outer=layout_for(self,margins=(0,0,0,0),gap=0);self.scroll=QScrollArea();self.scroll.setWidgetResizable(True);self.outer.addWidget(self.scroll);self.content=QWidget();self.content.setObjectName('page');self.scroll.setWidget(self.content);self.body=layout_for(self.content,margins=(18,10,18,14),gap=11)
        crumb_row,cl=box(False,8);crumb=txt(f'⌂   /   {"Dice" if bot=="dice" else "Nvoids"}   /   {name}','muted');cl.addWidget(crumb,1)
        self.save_badge=pill_label('Synced' if not app.preview else 'Preview','neutral',app.theme);self.save_badge.hide();cl.addWidget(self.save_badge);self.body.addWidget(crumb_row)
    @property
    def t(self):return self.app.theme
    def glyph(self,name,size=20,color=None):
        w=QLabel();w.setFixedSize(size,size);w.setPixmap(icon(name,color or self.t['text'],size).pixmap(QSize(size,size)));return w
    def _set_dirty(self,key):
        if self._hydrating or key in (
            'contacts_query','suggestions_query','username','password','api_key','groq_api_key',
            'training_jd','target_profile_id','scan_profile_id','jd','job_title',
            'review_note','review_verified','review_resume_override','question_category','answer',
            'description','cooldown_email','suggestion_status','outcome_filter',
            'email_status_filter','phone_filter','provider','key_name','question_pattern','answer_text',
        ):return
        self._dirty_fields.add(key)
        if hasattr(self,'save_badge'):
            set_pill_style(self.save_badge,'Unsaved changes','amber',self.t);self.save_badge.show()
        for fn in self._dirty_callbacks:fn()
    def clear_dirty(self,keys=None,state_text=None):
        if keys is None:self._dirty_fields.clear()
        else:self._dirty_fields.difference_update(keys)
        if hasattr(self,'save_badge'):
            if self._dirty_fields:set_pill_style(self.save_badge,'Unsaved changes','amber',self.t);self.save_badge.show()
            elif state_text:set_pill_style(self.save_badge,state_text,'green',self.t);self.save_badge.show()
            else:self.save_badge.hide()
        for fn in self._dirty_callbacks:fn()
    def heading(self,title,sub,ic,actions=None,target=None):
        w,l=box(False,14);l.addWidget(self.glyph(ic,42));c,cl=box(True,3);heading=txt(title,'title');heading.setWordWrap(True);cl.addWidget(heading);s=txt(sub,'muted');s.setWordWrap(True);cl.addWidget(s);l.addWidget(c,1)
        if actions:self.row(target or self.body,w,*actions)
        else:(target or self.body).addWidget(w)
    def btn(self,label,action=None,ic=None,kind=None,payload=None,confirm=None,local=None):
        b=QPushButton(label.replace('&','&&'));b.setCursor(Qt.CursorShape.PointingHandCursor);b.setMinimumHeight(34);b.setSizePolicy(QSizePolicy.Policy.Maximum,QSizePolicy.Policy.Fixed)
        if kind:b.setObjectName(kind)
        if ic:b.setIcon(icon(ic,self.t['onprimary'] if kind=='primary' else self.t['red'] if kind=='danger' else self.t['text'],17,self.t['disabled']));b.setIconSize(QSize(17,17))
        if local:b.clicked.connect(local)
        elif action:
            b.clicked.connect(lambda _=False:self.dispatch(action,payload,confirm));self.action_buttons.append((b,action));b.setEnabled(action in self.app.capabilities(self.bot));b.setToolTip('Requires backend integration' if not b.isEnabled() else '')
        return b
    def dispatch(self,action,payload=None,confirm=None):
        if action=='manual_new' and self.values().get('description','').strip():
            confirm='Discard the current job description and start a blank entry?'
        if action=='contacts_mark_all':
            fields=self.values()
            search=fields.get('contacts_query','').strip()
            outcome=fields.get('email_status_filter','All')
            # Dispatch the exact filters shown in the confirmation, not a new
            # read of the controls or the current page's selected rows.
            payload={'fields':{'contacts_query':search,'email_status_filter':outcome}}
            confirm=(f'Mark eligible phone contacts as called across ALL matching pages?\n'
                     f'Search: {search or "(no search filter)"}\nEmail outcome: {outcome}\n\n'
                     'Only phone status changes. No emails will be drafted or sent.')
        elif action in ('mark_all_drafted','mark_all_sent'):
            target='Drafted' if action=='mark_all_drafted' else 'Sent'
            confirm=(f'Mark all eligible rows in the entire outreach workbook as {target}?\n\n'
                     'This ignores search, filters, selection and page. It can overwrite another recorded status. '
                     'Continue only if you verified this outcome in the mailbox for every affected row.\n\n'
                     'Only local records change. No mailbox drafts or emails are created.')
        if confirm and QMessageBox.question(self,'Confirm',confirm,QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        try:
            data=payload() if callable(payload) else (payload if payload is not None else self.values())
            if action in ('contact_called','contact_skip'):
                if self.values().get('phone_filter')!='Needs Calling':
                    return
                data=dict(data,fields={'phone_filter':'Needs Calling'})
            if not self.app.preview and self.bot=='dice' and action in ('test_login','save_credentials'):
                data={key:data.get(key,'') for key in ('username','password')}
                if not data['username'].strip() or not data['password']:
                    QMessageBox.warning(self,'Dice account','Enter your Dice username and password first.');return
                if action=='save_credentials' and QMessageBox.question(self,'Replace the saved Dice login?',
                        'Save this account in your OS secure credential store? This replaces the previously saved Dice login.',
                        QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
            if not self.app.preview and self.bot=='dice' and action=='test_saved_login':
                data={}
            if action=='manual_new':
                self._dirty_fields.discard('description')
            if not self.app.preview and self.bot=='nvoids' and action=='collect':
                saved=self.app.state['nvoids'].get('fields',{})
                prompt=QMessageBox(self);prompt.setWindowTitle('Collect jobs with the saved search?');prompt.setTextFormat(Qt.TextFormat.PlainText)
                prompt.setText(f"Job titles: {saved.get('nvoids_queries','')}\nLimit per title: {saved.get('nvoids_limit')} (individual query limits take precedence)\n"
                               f"Continuous search: {'On' if saved.get('continuous_mode') else 'Off'}\n\n"
                               "This opens the Nvoids browser and saves matching listings locally. Unsaved edits are not used. No drafts or emails are requested.")
                prompt.setStandardButtons(QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No);prompt.setDefaultButton(QMessageBox.StandardButton.No)
                if prompt.exec()!=QMessageBox.StandardButton.Yes:return
                data={'confirmed_collect':True}
            if not self.app.preview and self.bot=='nvoids' and action=='draft':
                saved=self.app.state['nvoids'].get('fields',{})
                mode=saved.get('send_mode','draft')
                if any(data.get(k)!=saved.get(k) for k in ('send_mode','daily_cap','cycle_cap')):
                    QMessageBox.warning(self,'Batch not started','This action uses the saved delivery mode and caps. Save settings before running.')
                    return
                if mode=='draft':
                    text=(f"Create drafts for eligible saved jobs using {saved.get('email_provider')}?\n"
                          f"Daily limit: {saved['daily_cap'] or 'unlimited'} · Batch limit: {saved['cycle_cap'] or 'unlimited'}\n"
                          f"Résumé: {saved.get('target_resume')}\n"
                          f"Saved CC: {saved.get('cc_email') or 'None'} · Saved BCC: {saved.get('bcc_email') or 'None'}\n"
                          "Uses saved configuration and eligible rows only; per-job recipients and exclusions also apply. "
                          "Unsaved editor changes are not used. No email will be sent.")
                    prompt=QMessageBox(self);prompt.setWindowTitle('Create real mailbox drafts?');prompt.setTextFormat(Qt.TextFormat.PlainText);prompt.setText(text)
                    prompt.setStandardButtons(QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No);prompt.setDefaultButton(QMessageBox.StandardButton.No)
                    if prompt.exec()!=QMessageBox.StandardButton.Yes:return
                    data={k:saved[k] for k in ('send_mode','daily_cap','cycle_cap')}
                    data['confirmed_draft']=True
                else:
                    if QMessageBox.question(self,'Send real recruiter emails?',
                            f"Delivery mode is SEND using {saved.get('email_provider')}.\nThis will send REAL emails from your mailbox. Continue?",
                            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
                    data={k:saved[k] for k in ('send_mode','daily_cap','cycle_cap')}
                    data['confirmed_send']=True
            if not self.app.preview and self.bot=='nvoids' and action=='autopilot':
                saved=self.app.state['nvoids'].get('fields',{})
                mode=saved.get('send_mode','draft')
                if QMessageBox.question(self,'Start Nvoids Auto-Pilot?',
                        f"Collect jobs and process outreach in {mode.upper()} mode using {saved.get('email_provider')}?",
                        QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
                data={'send_mode':mode,'confirmed_autopilot':True}
                if mode=='send':
                    if QMessageBox.question(self,'Confirm real email sending',
                            'Auto-Pilot will SEND real emails in Send mode. Confirm real sending?',
                            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
                    data['confirmed_send']=True
            if not self.app.preview and self.bot=='nvoids' and action=='test_email':
                saved=self.app.state['nvoids'].get('fields',{})
                mode=self.values().get('send_mode',saved.get('send_mode','draft'))
                if mode=='send':
                    if QMessageBox.question(self,'Send mode','Email Config is in SEND mode. This test will send a REAL email. Continue?',
                            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
                    data['confirmed_send']=True
                if not data.get('recipient'):
                    addr,ok=QInputDialog.getText(self,'Test email','Enter recipient email address:')
                    if not ok or not addr.strip():return
                    data['recipient']=addr.strip()
            if not self.app.preview and action=='scan_resume' and not data.get('file_path'):
                fp,_=QFileDialog.getOpenFileName(self,'Select résumé file','','Documents (*.pdf *.docx *.doc *.txt);;All files (*.*)')
                if not fp:return
                data['file_path']=fp
            if not self.app.preview and action=='profile_relink':
                fields=dict(data.get('fields') or {})
                if not fields.get('file_path'):
                    fp,_=QFileDialog.getOpenFileName(self,'Select replacement résumé file','','Documents (*.pdf *.docx *.doc);;All files (*.*)')
                    if not fp:return
                    fields['file_path']=fp
                    data['fields']=fields
            if not self.app.preview and action=='support_report' and not data.get('destination'):
                dest,_=QFileDialog.getSaveFileName(self,'Save redacted support report','career_ops_support_report.json','JSON (*.json)')
                if not dest:return
                data['destination']=dest
            self.app.dispatch(self.bot,action,data)
        except Exception:QMessageBox.warning(self,'Action unavailable','The action was not accepted by the controller. Check the redacted diagnostic log.')
    def panel(self,title,ic=None,tools=None):
        f=QFrame();f.setObjectName('panel');l=layout_for(f,margins=(16,13,16,13),gap=10);h,hl=box(False,10)
        if ic:hl.addWidget(self.glyph(ic,22))
        heading=txt(title,'section');heading.setWordWrap(True);hl.addWidget(heading,1)
        if tools:self.row(l,h,*tools)
        else:l.addWidget(h)
        return f,l
    def row(self,l,*widgets):
        w=AdaptiveRow(10);wl=w.row
        has_inputs=any(item.property('formField') for item in widgets)
        has_header=any(isinstance(item,QWidget) and not isinstance(item,(QPushButton,QToolButton)) and not item.property('formField') and item.layout() is not None for item in widgets)
        only_actions=all(isinstance(item,(QPushButton,QToolButton,QLabel,QCheckBox)) for item in widgets)
        for item in widgets:
            if isinstance(item,(QPushButton,QToolButton)):
                wl.addWidget(item,0,Qt.AlignmentFlag.AlignBottom if has_inputs else Qt.AlignmentFlag.AlignVCenter)
            elif has_header and item.layout() is not None and not item.property('formField'):
                wl.addWidget(item,1)
            elif item.property('formField'):
                wl.addWidget(item,1,Qt.AlignmentFlag.AlignTop)
            else:
                wl.addWidget(item,1 if not isinstance(item,QLabel) else 0)
        if only_actions:wl.addStretch(1)
        l.addWidget(w);return w
    def field(self,key,label,typ='text',choices=None,hint=None):
        wrap,l=box(True,4);wrap.setProperty('formField',True)
        if typ=='bool':
            w=QCheckBox(label);l.addWidget(w)
            w.toggled.connect(lambda *_,k=key:self._set_dirty(k))
        else:
            caption=txt(label,'fieldlabel');caption.setWordWrap(True);l.addWidget(caption)
            if typ=='choice':
                w=QComboBox()
                w.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
                w.setMinimumContentsLength(12)
                for option in choices or []:
                    a,b=option if isinstance(option,tuple) else (option,option);w.addItem(a,b)
                w.currentIndexChanged.connect(lambda *_,k=key:self._set_dirty(k))
            elif typ=='chips':
                w=Chips(self.t)
                orig_commit=w.commit;orig_remove=w.remove
                def _c(oc=orig_commit,k=key):oc();self._set_dirty(k)
                def _r(val,or_=orig_remove,k=key):or_(val);self._set_dirty(k)
                w.commit=_c;w.remove=_r;w.entry.returnPressed.disconnect();w.entry.returnPressed.connect(w.commit)
            elif typ=='multiline':
                w=QPlainTextEdit();w.setMinimumHeight(96);w.setMaximumBlockCount(0)
                w.textChanged.connect(lambda k=key:self._set_dirty(k))
            elif typ in ('int','percent','float'):
                w=QSpinBox() if typ=='int' else QDoubleSpinBox();w.setRange(0,100 if typ=='percent' else 1000000)
                w.setMinimumWidth(115);w.setMaximumWidth(185)
                if typ!='int':w.setDecimals(1)
                w.valueChanged.connect(lambda *_,k=key:self._set_dirty(k))
            else:
                w=QLineEdit()
                if typ=='secret':w.setEchoMode(QLineEdit.EchoMode.Password)
                w.textChanged.connect(lambda *_,k=key:self._set_dirty(k))
            l.addWidget(w)
        if hint:
            h=txt(hint,'hint');h.setWordWrap(True);l.addWidget(h)
        self.fields[key]=w;return wrap
    def form(self,l,specs,cols=2):
        for i in range(0,len(specs),cols):self.row(l,*(self.field(*s) for s in specs[i:i+cols]))
    def values(self):
        result={}
        for k,w in self.fields.items():
            if isinstance(w,Chips):v=w.value()
            elif isinstance(w,QCheckBox):v=w.isChecked()
            elif isinstance(w,QComboBox):v=w.currentData()
            elif isinstance(w,(QSpinBox,QDoubleSpinBox)):v=w.value()
            elif isinstance(w,QPlainTextEdit):v=w.toPlainText()
            else:v=w.text()
            result[k]=v
        return result
    def load_fields(self,values,force=False):
        self._hydrating=True
        try:
            for k,v in values.items():
                if not force and k in self._dirty_fields:continue
                w=self.fields.get(k)
                if w is None or v is None:continue
                if isinstance(w,Chips):w.set_value(v)
                elif isinstance(w,QCheckBox):w.setChecked(v is True)
                elif isinstance(w,QComboBox):
                    i=w.findData(v)
                    if i<0 and v not in ('',None):w.addItem(str(v),v);i=w.count()-1
                    if i>=0:w.setCurrentIndex(i)
                elif isinstance(w,(QSpinBox,QDoubleSpinBox)):
                    try:w.setValue(int(v) if isinstance(w,QSpinBox) else float(v))
                    except (ValueError,TypeError,OverflowError):pass
                elif isinstance(w,QPlainTextEdit):w.setPlainText(', '.join(map(str,v)) if isinstance(v,list) else str(v))
                else:w.setText(', '.join(map(str,v)) if isinstance(v,list) else str(v))
        finally:
            self._hydrating=False
    def records(self,l,key,columns,search=True):
        r=Records(columns,self.t,search);self.tables[key]=r;l.addWidget(r,1);return r
    def log(self,l):
        w=QPlainTextEdit();w.setObjectName('logView');w.setReadOnly(True);w.setMaximumBlockCount(2000);w.setMinimumHeight(125);l.addWidget(w,1);self.log_views.append(w);return w
    def metrics_row(self,items,target=None):
        w=QWidget();l=QGridLayout(w);l.setContentsMargins(0,0,0,0);l.setSpacing(10);self.metric_grid=l
        for key,title,ic,color in items:
            c=QFrame();c.setMinimumHeight(72);c.setObjectName('metricCard');cl=layout_for(c,False,(8,8,8,8),8)
            bg=self.t['purplebg'] if color=='accent' else self.t.get(color+'bg',self.t['hover']);fg=self.t.get('metricpurple' if color=='accent' else color,self.t['text']);circle=QFrame();circle.setFixedSize(30,30);circle.setObjectName('metricIcon');circle.setStyleSheet(f'QFrame#metricIcon {{background:{bg};border:0;border-radius:15px;}}');ci=layout_for(circle,False,(6,6,6,6),0);ci.addWidget(self.glyph(ic,18,fg));cl.addWidget(circle)
            words,wl=box(True,1);v=txt('—','metric');v.setStyleSheet(f'color:{fg};');self.metrics[key]=v;wl.addWidget(v);label=txt(title,'muted');label.setWordWrap(True);wl.addWidget(label);cl.addWidget(words,1);self.metric_cards.append(c)
        (target or self.body).addWidget(w);self.arrange_metrics(len(items))
    def arrange_metrics(self,cols):
        if not self.metric_cards or getattr(self,'metric_cols',0)==cols:return
        self.metric_cols=cols
        while self.metric_grid.count():self.metric_grid.takeAt(0)
        for i in range(6):self.metric_grid.setColumnStretch(i,1 if i<cols else 0)
        for i,c in enumerate(self.metric_cards):self.metric_grid.addWidget(c,i//cols,i%cols)
    def resizeEvent(self,event):
        super().resizeEvent(event)
        narrow=self.width()<1030
        if self.metric_cards:self.arrange_metrics(3 if self.width()<1190 else len(self.metric_cards))
        for l in self.adaptive_layouts:l.setDirection(QBoxLayout.Direction.TopToBottom if narrow else QBoxLayout.Direction.LeftToRight)
        for split in self.findChildren(QSplitter):
            orientation=Qt.Orientation.Vertical if self.width()<950 else Qt.Orientation.Horizontal
            if split.orientation()!=orientation:split.setOrientation(orientation)
    def dashboard(self):
        if self.bot=='dice':
            from core.qt_dice_ui import build_dice_apply_jobs
            build_dice_apply_jobs(self);return
        from core.qt_nvoids_ui import build_nvoids_dashboard
        build_nvoids_dashboard(self)
    def show_job_menu(self,button,records):
        m=QMenu(self);dice=self.bot=='dice'
        m.addAction('Open full list',lambda:self.app.navigate(self.bot,'Job Outcomes' if dice else 'Jobs & Contacts'))
        actions=[('Applied jobs','export_applied'),('Not applied','export_not_applied'),('Excluded jobs','export_excluded'),('Retry eligible selected','retry_selected')] if dice else [('Open Excel','export_jobs'),('Mark all called','contacts_mark_all'),('Mark all drafted','mark_all_drafted'),('Mark all sent','mark_all_sent'),('Scan résumé','scan_resume'),('Load profiles','load_profiles'),('Erase saved job data','erase_jobs'),('Export support report','support_report')]
        for label,key in actions:
            question='Confirm this change to existing records? Backend must verify the exact scope.' if key.startswith('mark_all') or key in ('erase_jobs','retry_selected') else None
            a=m.addAction(label);a.setEnabled(key in self.app.capabilities(self.bot));a.triggered.connect(lambda _=False,k=key,q=question:self.dispatch(k,lambda:{'selected':records.selected(),'fields':self.values()},q))
        m.exec(button.mapToGlobal(button.rect().bottomLeft()))
    def set_run_state(self,state,caps=None):
        changed=state!=self.current_status
        self.current_status=state
        if not self.run_buttons:return
        if changed:
            self.state_label.setText(state.replace('_',' ').title());kind=status_kind(state);t=self.t;self.state_label.setStyleSheet(f'background:{t.get(kind+"bg",t["hover"])};color:{t.get(kind,t["muted"])};border-radius:8px;padding:5px 9px;')
            if hasattr(self,'live_badge'):
                badge_txt='Live' if state=='running' else state.replace('_',' ').title()
                self.live_badge.setText(f'● {badge_txt}')
                self.live_badge.setStyleSheet(f'background:{t.get(kind+"bg",t["neutralbg"])};color:{t.get(kind,t["muted"])};border-radius:10px;padding:3px 9px;font-size:12px;font-weight:650;')
        if caps is None:caps=self.app.capabilities(self.bot)
        for key,b in self.run_buttons.items():
            if key in ('start','collect','draft','autopilot'):
                allow=state in ('ready','idle','stopped','completed','failed','needs_review')
            elif key=='pause':
                allow=state in ('running','paused')
                lbl='Resume' if state=='paused' else 'Pause'
                if b.accessibleName()!=lbl:
                    b.setIcon(icon('play' if state=='paused' else 'pause',self.t['text'],18,self.t['disabled']))
                    b.setAccessibleName(lbl)
            elif key=='skip':allow=state=='running'
            else:allow=state in ('running','paused','needs_review','preparing')
            actual='resume' if key=='pause' and state=='paused' else key
            enabled=allow and actual in caps
            if b.isEnabled()!=enabled:b.setEnabled(enabled)
            b.setToolTip((b.accessibleName() or b.text()) if b.isEnabled() else 'Unavailable in current run state')
        if hasattr(self,'dock'):self.dock.refresh()
        # Pause button is dispatched as pause or resume by MainWindow.dispatch.
    def apply_snapshot(self,patch):
        for k,v in patch.get('counters',{}).items():
            if k in self.metrics:self.metrics[k].setText('—' if v is None else str(v))
        if self.run_buttons:
            for key,w in [('current_role',self.current),('resume',self.resume),('eta',self.eta)]:
                if key in patch:w.setText(str(patch[key] or '—'))
            if 'status' in patch:self.set_run_state(str(patch['status']))
            if 'progress' in patch:
                n=patch['progress'];self.progress.setValue(0 if n is None else max(0,min(100,int(n))));self.progress_text.setText(str(patch.get('progress_text','—' if n is None else f'{n}%')))
        if hasattr(self,'dock'):
            c=self.app.run_clocks[self.bot];pct=c.percent();self.dock.refresh();self.summary_bar.setValue(0 if pct is None else int(pct));self.summary_label.setText(c.count_text() if pct is None else f'{c.count_text()}  ·  {pct:.0f}%')
            snapshot=self.app.state[self.bot];counters=snapshot.get('counters',{})
            for key,w in self.summary_details.items():w.setText('—' if counters.get(key) is None else str(counters[key]))
            self.summary_job.setText('Current role: '+str(snapshot.get('current_role') or '—'));self.summary_resume.setText('Selected résumé: '+str(snapshot.get('resume') or '—'))
        for key,rows in patch.get('tables',{}).items():
            if key in self.tables:self.tables[key].set_rows(rows)
        if 'fields' in patch:
            clean={k:v for k,v in patch['fields'].items() if k not in ('password','api_key','groq_api_key','gmail_app_password')}
            force_keys=set(patch.get('force_fields') or ())
            if force_keys:
                self._dirty_fields.difference_update(force_keys)
            self.load_fields(clean,force=False)
        for fn in self._handlers.values():
            fn(patch)
    def log_event(self,record):
        seq=record.get('_ui_seq',0)
        if seq and seq<=self.last_log_seq:return
        self.last_log_seq=max(self.last_log_seq,seq)
        bf=QTextBlockFormat();bf.setTopMargin(2);bf.setBottomMargin(3)
        level=str(record.get('level','INFO')).upper()
        kind={'MATCH':'blue','CONFIRMED':'green','SUCCESS':'green','REVIEW':'amber','WARN':'amber','WARNING':'amber','ERROR':'red','FAILED':'red'}.get(level,'neutral')
        for w in self.log_views:
            bar=w.verticalScrollBar();follow=w.property('followLive') is not False;pos=bar.value();cursor=w.textCursor();cursor.movePosition(QTextCursor.MoveOperation.End)
            if not w.document().isEmpty():cursor.insertBlock(bf)
            else:cursor.setBlockFormat(bf)
            f=QTextCharFormat();f.setForeground(QColor(self.t['muted']));cursor.insertText(str(record.get('time',''))+'  ',f)
            badge=QTextCharFormat();badge.setBackground(QColor(self.t.get(kind+'bg',self.t['neutralbg'])));badge.setForeground(QColor(self.t.get(kind,self.t['muted'])));badge.setFontWeight(QFont.Weight.DemiBold);cursor.insertText(f' {level[:9]:<9} ',badge)
            msg=QTextCharFormat();msg.setForeground(QColor(self.t['text']));cursor.insertText('  '+str(record.get('message','')),msg)
            if follow:bar.setValue(bar.maximum())
            else:bar.setValue(pos)
    def section(self,title,ic,specs=(),actions=(),cols=2):
        f,l=self.panel(title,ic);self.form(l,list(specs),cols)
        if actions:self.row(l,*[self.btn(*a) for a in actions])
        self.body.addWidget(f);return l
    def table_section(self,title,key,columns,actions=(),ic='database'):
        f,l=self.panel(title,ic);r=self.records(l,key,columns);r.setMinimumHeight(220)
        if actions:self.row(l,*[self.btn(a[0],a[1],payload=lambda r=r:{'selected':r.selected(),'fields':self.values()},confirm=a[2] if len(a)>2 else None) for a in actions])
        self.body.addWidget(f);return r
    def file_field(self,l,key,label):
        b=self.btn('Browse…',local=lambda:self.choose_file(key));b.setFixedWidth(108)
        self.row(l,self.field(key,label),b)
    def choose_file(self,key):
        flt='Documents (*.pdf *.docx *.doc *.txt);;All files (*.*)' if key=='file_path' else ''
        p,_=QFileDialog.getOpenFileName(self,'Choose local file','',flt)
        if p:self.fields[key].setText(p)
    def bank(self,expanded=True):
        specs=list(BANK)+([('apply_best_available_resume','Allow best readable ATS match','bool'),('fallback_to_legacy_keywords','Fall back to keyword matching if ATS holds','bool')] if self.bot=='dice' else [('draft_best_available_resume','Best readable match in draft mode only','bool'),('ats_draft_fallback_minimum','Draft fallback minimum','percent'),('fallback_to_legacy_keywords','Fall back to keyword matching if ATS holds','bool')])
        f,l=self.panel('ATS bank & résumé selection','layers');note=txt('Controls strict evidence gates vs fallback keyword/readable matching across all saved résumés.','hint');note.setWordWrap(True);l.addWidget(note)
        body,bl=box(True,10,(0,0,0,0));self.form(bl,specs,2);self.row(bl,self.btn('Save selection settings','save_settings','save','primary'),self.btn('Check bank files',local=lambda:self.dialog('bank',check=True)),self.btn('Compare résumé bank / Test JD',local=lambda:self.dialog('bank')));body.setVisible(expanded);l.addWidget(body);self.body.addWidget(f);return f
    def dialog(self,kind,check=False):
        dlg=ActionDialog(self,kind);key=(self.bot,kind);dlg.page.load_fields(self.app.dialog_fields.get(key,{}),force=True)
        if check and 'bank_check' in self.app.capabilities(self.bot):dlg.page.dispatch('bank_check')
        elif kind=='audit' and 'profile_audit' in self.app.capabilities(self.bot):dlg.page.dispatch('profile_audit')
        elif kind=='questions' and 'questions_refresh' in self.app.capabilities(self.bot):dlg.page.dispatch('questions_refresh')
        elif kind=='review' and 'review_refresh' in self.app.capabilities(self.bot):dlg.page.dispatch('review_refresh')
        dlg.exec();self.app.dialog_fields[key]=dlg.page.values();dlg.deleteLater()
    def _profile_picker(self,target_key,label='Quick select saved profile'):
        pick=QComboBox();pick.setMinimumContentsLength(18);pick.addItem('— Pick saved profile —','')
        def sync_pick(patch=None):
            rows=self.app.state['dice'].get('tables',{}).get('profiles',[])
            cur=self.fields[target_key].text().strip() if target_key in self.fields else ''
            pick.blockSignals(True);pick.clear();pick.addItem('— Pick saved profile —','')
            for p in rows:
                pid=str(p.get('id','') or '')
                pname=str(p.get('name','') or 'Unnamed')
                if pid:pick.addItem(f'{pname} (ID {pid})',pid)
            idx=pick.findData(cur)
            if idx>=0:pick.setCurrentIndex(idx)
            pick.blockSignals(False)
        pick.currentIndexChanged.connect(lambda *_:self.fields[target_key].setText(str(pick.currentData() or '')) if pick.currentData() and target_key in self.fields else None)
        self._handlers['pick_'+target_key]=sync_pick;sync_pick()
        wrap,wl=box(True,4);wrap.setProperty('formField',True);wl.addWidget(txt(label,'fieldlabel'));wl.addWidget(pick);return wrap
    def build_secondary(self):
        name=self.name;dice=self.bot=='dice';self.heading(name,{
            'Résumés':'Manage actual résumé files, verify local file paths and review matching criteria.',
            'Settings':'Configure account credentials, browser behavior, safeguards and matching thresholds.',
            'AI Training':'Evaluate sample job descriptions and review explicit profile learning feedback.',
            'AI & Keys':'Monitor masked inference keys, rotation strategy and résumé keyword discovery.',
            'Keyword Suggestions':'Review captured keyword suggestions against your actual résumé before approving.',
            'Logs':'Filter chronological runtime events, inspect diagnostics and export redacted support logs.',
            'Job Outcomes':'Filter, inspect and safely retry eligible Dice application records.',
            'Jobs & Contacts':'Search, filter and inspect recruiter leads, match evidence and outreach history.',
            'Templates & AI':'Author email templates, insert variables, validate placeholders and preview output.',
            'Email Config':'Configure your active email provider, credentials, OAuth status and shared Groq key.',
            'Duplicate Prevention':'Inspect active cooldowns, configure dedup windows and safely clear stale records.',
            'Custom Filters':'Manage excluded vendor domains and exact blocked recipient/CC/BCC addresses.'}.get(name,''),dict(DICE_NAV if dice else OUT_NAV).get(name,'file'))
        if dice:
            from core.qt_dice_ui import (
                build_dice_ai_keys, build_dice_ai_training, build_dice_logs,
                build_dice_outcomes, build_dice_resumes, build_dice_settings,
                build_dice_suggestions,
            )
            builders={
                'Résumés':build_dice_resumes,'Settings':build_dice_settings,
                'AI Training':build_dice_ai_training,'AI & Keys':build_dice_ai_keys,
                'Keyword Suggestions':build_dice_suggestions,'Logs':build_dice_logs,
                'Job Outcomes':build_dice_outcomes,
            }
            if name in builders:builders[name](self)
            self.body.addStretch()
            return
        from core.qt_nvoids_ui import build_nvoids_page
        build_nvoids_page(self)
    def clear_fields(self,keys):self.load_fields({k:'' for k in keys},force=True)

class ActionDialog(QDialog):
    """Structured workflow dialogs. Results come from adapter snapshots, never guesses."""
    SUBTITLES={
      'bank':'Compare ATS evidence, keyword coverage, and eligibility across all saved résumés for a job description.',
      'matcher':'Test legacy keyword + semantic scoring against a pasted job description and capture gap suggestions.',
      'audit':'Verify résumé files on disk, header locations, and keyword counts; re-link missing files safely.',
      'questions':'Inspect captured unanswered form questions, enter truthful answers, and approve saved aliases.',
      'add_job':'Paste a job description to extract structured fields, pick the best résumé, and queue a lead.',
      'review':'Inspect held items, review the exact reason and suggested fix, and apply your decision safely.'}
    SPECS={
      'bank':('Compare résumé bank',[('job_title','Listing title','text'),('jd','Complete job description','multiline')],[('Compare all resumes','bank_compare'),('Check bank files','bank_check'),('Prefer selected','bank_prefer'),('Reject selected','bank_reject')],[('Profile','name'),('Alignment','score'),('Coverage','coverage'),('Readability','readability'),('Confidence','confidence'),('Eligibility','status')]),
      'matcher':('Résumé match simulator',[('jd','Job description','multiline')],[('Run match test','matcher_test'),('Save keyword suggestions','matcher_save_suggestions')],[('Rank','rank'),('Profile','name'),('Score','score'),('Coverage','coverage'),('Must-have','must_have')]),
      'audit':('Résumé profile audit',[],[('Refresh audit','profile_audit'),('Re-link selected file','profile_relink'),('Delete selected profile','profile_delete')],[('Profile','name'),('File','file_status'),('Location','location_status'),('Keywords','keyword_status'),('Path','file_path')]),
      'questions':('Review unanswered questions',[('question_category','Category','text'),('answer','Your truthful answer','multiline')],[('Refresh questions','questions_refresh'),('Save answer','question_save'),('Find candidates','question_find'),('Approve association','question_approve'),('Reject association','question_reject'),('Reconfirm','question_reconfirm')],[('Category','category'),('Question','question'),('Answer status','status'),('Choices','choices'),('Seen','seen')]),
      'add_job':('Add Job',[('description','Paste job description','multiline')],[('Extract / Add & Save','add_job'),('New job','manual_new')],[('Title','title'),('Company','company'),('Recruiter','recruiter'),('Email','email'),('Phone','phone'),('Matched résumé','resume'),('Email status','email_status')]),
      'review':('Review held items & suggestions',[],[],[('Title','title'),('Company','company'),('Outcome','outcome'),('Résumé','resume'),('Reason','reason')])}
    def __init__(self,owner,kind):
        super().__init__(owner);self.owner=owner;self.kind=kind;title,specs,actions,columns=self.SPECS[kind]
        if kind=='review' and owner.bot=='nvoids':
            columns=[('Title','title'),('Company','company'),('Outcome','outcome'),('Résumé','resume'),('Suggested','suggested_resume'),('Re-queue','can_requeue'),('Reason','reason')]
        elif kind=='review':
            columns=[('Title','title'),('Company','company'),('Outcome','outcome'),('Résumé','resume'),('Retryable','can_retry'),('Recorded','recorded_at'),('Reason','reason')]
        self.setWindowTitle(title);self.resize(980 if kind=='review' else 940,800 if kind=='review' else 720);self.page=WorkspacePage(owner.app,owner.bot,title);self.page.heading(title,self.SUBTITLES.get(kind,''),'alert' if kind=='review' else 'file');f,l=self.page.panel('Held items' if kind=='review' else 'Details','alert' if kind=='review' else 'file')
        if kind=='review':
            def open_selected_url():
                sel=self.results.selected()
                u=str((sel[0] if sel else {}).get('job_url') or (sel[0] if sel else {}).get('url') or '').strip()
                if u.startswith(('http://','https://')):
                    import webbrowser;webbrowser.open(u)
            self.page.row(l,self.page.btn('Refresh','review_refresh','refresh'),self.page.btn('Open job URL',local=open_selected_url))
        else:
            self.page.form(l,specs,1)
        for i in range(0,len(actions),3):
            self.page.row(l,*[self.page.btn(name,key,'play' if (i==0 and actions[i][1]==key) else None,'primary' if (i==0 and actions[i][1]==key) else None,payload=lambda:{'fields':self.page.values(),'selected':self.results.selected()},confirm='Confirm this change to the selected record(s)?' if key in ('profile_delete','bank_prefer','bank_reject','question_approve','question_reject') else None) for name,key in actions[i:i+3]])
        self.results=self.page.records(l,'dialog_'+kind,columns);self.results.setMinimumHeight(140 if kind=='review' else 175);self.detail=QPlainTextEdit();self.detail.setObjectName('logView');self.detail.setReadOnly(True);self.detail.setMaximumHeight(130 if kind=='review' else 105);self.detail.setPlaceholderText('Select a held item above to inspect the formatted Stop Reason, Résumé evaluation, and Suggestion…' if kind=='review' else '');l.addWidget(self.detail)
        self._verify_pill=None;self._verify_box=None
        if kind=='review':
            profs=['Keep existing / Auto-select' if owner.bot=='dice' else 'Keep existing / Auto-Match']+[str(p.get('name')) for p in owner.app.state['dice'].get('tables',{}).get('profiles',[]) if p.get('name')]
            self.page.form(l,[('review_resume_override','Assign / prefer résumé','choice',profs),('review_note','Your review note / resolution','text')],2)
            if owner.bot=='dice':
                self.page.form(l,[('review_question_pattern','Question pattern (if question-blocked)','text'),('review_answer','Truthful answer (saves for future Dice jobs)','text')],2)
            l.addWidget(self.page.field('review_verified','I checked my mailbox / Dice account first (required for Unconfirmed items or marking Applied/Drafted/Sent)','bool'))
            l.addWidget(self.page.field('review_learn','Apply this review decision so future similar jobs learn automatically (recommended)','bool'))
            self.page.fields['review_learn'].setChecked(True)
            self._verify_pill=pill_label('Not verified yet','neutral',self.owner.t)
            self.page.row(l,self.page.btn('Verify Fix on This JD','review_verify','check',payload=lambda:{'selected':self.results.selected(),'fields':self.page.values()}),self._verify_pill)
            self._verify_box=QPlainTextEdit();self._verify_box.setObjectName('logView');self._verify_box.setReadOnly(True);self._verify_box.setMaximumHeight(92);self._verify_box.setPlaceholderText('Click "Verify Fix on This JD" to test file hash, ATS score/coverage, and answer readiness before re-queuing…');l.addWidget(self._verify_box)
            def on_review_select(*_):
                sel=self.results.selected()
                if not sel:
                    self.detail.clear();return
                x=sel[0]
                lines=[
                    f"PROFILE EVALUATED : {x.get('resume') or 'None / Held'}" + (f"   (Suggested: {x.get('suggested_resume')})" if x.get('suggested_resume') else ''),
                    f"JOB & OUTCOME     : {x.get('title') or '—'} @ {x.get('company') or '—'}   [{x.get('outcome') or '—'}]",
                    f"STOP REASON       : {x.get('reason') or '—'}",
                    f"SUGGESTION        :\n{x.get('suggestion') or 'Inspect details and resolve.'}",
                ]
                if x.get('match_reason'):lines.append(f"MATCH EVIDENCE    : {x['match_reason']}")
                if x.get('resume_decision') and x.get('resume_decision')!='Not recorded':lines.append(f"RESUME ASSESSMENT :\n{x['resume_decision']}")
                if x.get('pending_question'):lines.append(f"PENDING QUESTION  : {x['pending_question']}")
                if x.get('job_url') or x.get('url'):lines.append(f"URL               : {x.get('job_url') or x.get('url')}")
                self.detail.setPlainText('\n'.join(lines))
                if 'review_resume_override' in self.page.fields and x.get('suggested_resume'):
                    cb=self.page.fields['review_resume_override']
                    idx=cb.findData(x['suggested_resume'])
                    if idx>=0:cb.setCurrentIndex(idx)
                if owner.bot=='dice' and 'review_question_pattern' in self.page.fields:
                    self.page.fields['review_question_pattern'].setText(str(x.get('pending_question_pattern') or ''))
            self.results.view.selectionModel().selectionChanged.connect(on_review_select)
            if owner.bot=='dice':
                self.page.row(l,
                    self.page.btn('Approve Safe Retry','review_resolve','play','primary',payload=lambda:{'selected':self.results.selected(),'fields':self.page.values(),'resolution':'retry'},confirm='Save answer/learning (if entered) and re-run selected pre-submit held job(s)?'),
                    self.page.btn('Mark Applied (verified)','review_resolve','check',payload=lambda:{'selected':self.results.selected(),'fields':self.page.values(),'resolution':'mark_applied'},confirm='Confirm this application already succeeded on Dice?'),
                    self.page.btn('Skip / Dismiss','review_resolve','x',payload=lambda:{'selected':self.results.selected(),'fields':self.page.values(),'resolution':'skip'},confirm='Dismiss selected job(s) from review?'),
                    self.page.btn('Unanswered questions…',local=lambda:owner.dialog('questions')))
            else:
                self.page.row(l,
                    self.page.btn('Release & Re-queue','review_resolve','refresh','primary',payload=lambda:{'selected':self.results.selected(),'fields':self.page.values(),'resolution':'requeue'},confirm='Apply résumé override/learning (if enabled) and release selected item(s) back to Pending Sending?'),
                    self.page.btn('Mark Drafted (verified)','review_resolve','file',payload=lambda:{'selected':self.results.selected(),'fields':self.page.values(),'resolution':'mark_drafted'},confirm='Mark selected row(s) Drafted after verifying in your mailbox?'),
                    self.page.btn('Mark Sent (verified)','review_resolve','check',payload=lambda:{'selected':self.results.selected(),'fields':self.page.values(),'resolution':'mark_sent'},confirm='Mark selected row(s) Sent after verifying in your mailbox?'),
                    self.page.btn('Skip / Dismiss','review_resolve','x',payload=lambda:{'selected':self.results.selected(),'fields':self.page.values(),'resolution':'skip'},confirm='Dismiss selected item(s) from outreach review?'))
        else:
            def _format_other_detail(*_):
                sel=self.results.selected()
                if not sel:
                    self.detail.clear();return
                if owner.bot=='dice' and kind!='bank':
                    from core.qt_dice_ui import format_dice_dialog_detail
                    self.detail.setPlainText('\n\n'.join(format_dice_dialog_detail(kind,x) for x in sel))
                else:
                    self.detail.setPlainText('\n'.join(f'{k}: {v}' for x in sel for k,v in x.items()))
            self.results.view.selectionModel().selectionChanged.connect(_format_other_detail)
        self.page.body.addWidget(f,1)
        foot,fl=box(False,0,(18,6,18,12));fl.addStretch();close_btn=self.page.btn('Close',local=self.accept);close_btn.setFixedWidth(120);fl.addWidget(close_btn)
        dlg_l=layout_for(self,gap=0);dlg_l.addWidget(self.page,1);dlg_l.addWidget(foot);owner.app.bridge.snapshot.connect(self.on_snapshot,Qt.ConnectionType.QueuedConnection);self.page.apply_snapshot(owner.app.state[owner.bot])
        if kind=='bank':
            def clear_scores():
                self.results.set_rows([]);self.detail.clear()
            clear_scores()
            self.page.fields['jd'].textChanged.connect(clear_scores)
            self.page.fields['job_title'].textChanged.connect(clear_scores)
        if kind=='add_job':
            owner.app.bridge.snapshot.connect(self._lock_manual_editor,Qt.ConnectionType.QueuedConnection)
        if owner.bot=='nvoids' and kind=='review':
            self.results.setMinimumHeight(80);self.results.setMaximumHeight(130)
            self.detail.setMinimumHeight(50);self.detail.setMaximumHeight(80)
            if self._verify_box is not None:self._verify_box.setMaximumHeight(65)
            self.page.clear_dirty()
    def _lock_manual_editor(self,bot,patch):
        if self.kind=='add_job' and bot==self.owner.bot:
            self.page.fields['description'].setReadOnly('add_job' not in self.owner.app.capabilities(bot))
    def on_snapshot(self,bot,patch):
        if bot==self.owner.bot:
            if self.kind=='bank' and 'bank_input' in patch:
                if tuple(patch['bank_input'])!=(self.page.fields['job_title'].text(),self.page.fields['jd'].toPlainText()):
                    patch={k:v for k,v in patch.items() if k!='tables'}
            self.page.apply_snapshot(patch)
            if self.kind=='bank' and 'bank_input' in patch and patch.get('tables'):
                for i,row in enumerate(self.results.model.rows):
                    if row.get('selected'):
                        index=self.results.proxy.mapFromSource(self.results.model.index(i,0))
                        if index.isValid():self.results.view.selectRow(index.row())
                        break
            if self.kind=='review' and 'review_verify_result' in patch:
                vr=patch['review_verify_result'] or {}
                if self._verify_pill is not None:
                    set_pill_style(self._verify_pill,str(vr.get('pill') or 'Checked'),str(vr.get('kind') or 'neutral'),self.owner.t)
                if self._verify_box is not None:
                    self._verify_box.setPlainText(str(vr.get('report') or ''))
            for button,action in self.page.action_buttons:button.setEnabled(action in self.owner.app.capabilities(bot))

class CareerOpsWindow(QMainWindow):
    """One window; two persistent navigation stacks; no worker lifecycle tied to pages."""
    def __init__(self,adapter=None,preview=False,dark=None):
        super().__init__();self.preview=preview;self.adapter=DisconnectedAdapter() if preview else (adapter or DisconnectedAdapter());self.bridge=Bridge(self)
        if dark is not None:
            self.dark=bool(dark)
        elif not preview and callable(getattr(self.adapter,'initial_theme_mode',None)):
            mode=str(self.adapter.initial_theme_mode() or 'system').strip().lower()
            if mode=='dark':self.dark=True
            elif mode=='light':self.dark=False
            else:
                app=QApplication.instance()
                try:self.dark=bool(app and app.styleHints().colorScheme()==Qt.ColorScheme.Dark)
                except Exception:self.dark=False
        else:
            self.dark=False
        self.theme=dict(DARK if self.dark else LIGHT);self.pages={};self.nav_buttons={};self.bot='dice';self.active={'dice':'Apply Jobs','nvoids':'Dashboard'};self.state={'dice':{},'nvoids':{}};self.events={'dice':[],'nvoids':[]};self.event_seq={'dice':0,'nvoids':0};self.log_pending=False;self.review_queue=[];self.review_open=False;self.dialog_fields={};self._win_prefs={'always_on_top':False,'transparent_mode':False,'opacity_percent':100.0};self.setWindowTitle('Career-Ops — Job Automation Suite'+(' · OFFLINE PREVIEW' if preview else ''));self.resize(1536,1024);self.setMinimumSize(1040,680)
        self.setMinimumSize(880,520)
        screen=self.screen()
        if screen is not None:
            area=screen.availableGeometry()
            self.resize(min(1536,area.width()),min(1024,max(520,area.height()-55)))
        self.bridge.snapshot.connect(self.on_snapshot,Qt.ConnectionType.QueuedConnection);self.bridge.event.connect(self.on_event,Qt.ConnectionType.QueuedConnection);self.bridge.review.connect(self.on_review,Qt.ConnectionType.QueuedConnection);self.bridge.request_finished.connect(self.on_finished,Qt.ConnectionType.QueuedConnection)
        self.run_clocks={b:RunClock() for b in ('dice','nvoids')};self.build_shell();self.navigate('dice','Apply Jobs');self.adapter.bind(self.bridge)
        if preview:self.seed_preview()
    def capabilities(self,bot):
        if self.preview:return ({'start'} if bot=='dice' else {'collect','draft','autopilot'})|{'pause','resume','skip','stop','save_search','save_settings'}
        return set(self.adapter.capabilities(bot))
    def glyph(self,name,color,size):
        w=QLabel();w.setFixedSize(size,size);w.setPixmap(icon(name,color,size).pixmap(QSize(size,size)));return w
    def build_shell(self):
        self.setStyleSheet(stylesheet(self.theme));root=QWidget();root.setObjectName('root');self.setCentralWidget(root);base=layout_for(root,gap=0);header=QFrame();header.setObjectName('header');header.setFixedHeight(68);hl=layout_for(header,False,(24,8,20,8),12);logo=QFrame();logo.setFixedSize(39,39);logo.setStyleSheet(f'background:{self.theme["primary"]};border-radius:9px;');ll=layout_for(logo,False,(8,8,8,8),0);ll.addWidget(self.glyph('layers',self.theme['onprimary'],23));hl.addWidget(logo);brand,bl=box(True,2);bl.addWidget(txt('Career-Ops','brand'));bl.addWidget(txt('Job Automation Suite','muted'));brand.setFixedWidth(168);hl.addWidget(brand);self.command=QLineEdit();self.command.setPlaceholderText('Search or run a command… (' + ('⌘K' if sys.platform=='darwin' else 'Ctrl + K') + ')');self.command.addAction(icon('search',self.theme['muted'],16),QLineEdit.ActionPosition.LeadingPosition);self.command.setMaximumWidth(460);self.command.returnPressed.connect(self.command_search);hl.addWidget(self.command,1);hl.addStretch(1)
        self.status_pills={}
        for b_key,b_label in (('dice','Dice'),('nvoids','Nvoids')):
            pill=QPushButton(f'{b_label}: Offline');pill.setCursor(Qt.CursorShape.PointingHandCursor);pill.setMinimumHeight(30);pill.setToolTip(f'Switch to {b_label} workspace');pill.clicked.connect(lambda _=False,k=b_key:self.navigate(k,self.active[k]));hl.addWidget(pill);self.status_pills[b_key]=pill
        self.header_state=txt('OFFLINE PREVIEW' if self.preview else 'Connecting…','muted');hl.addWidget(self.header_state)
        theme=QPushButton('Light' if self.dark else 'Dark');theme.setCursor(Qt.CursorShape.PointingHandCursor);theme.setIcon(icon('sun' if self.dark else 'moon',self.theme['text'],17,self.theme['disabled']));theme.setToolTip('Switch color theme');theme.clicked.connect(self.toggle_theme);hl.addWidget(theme);base.addWidget(header);body,b=box(False,0);base.addWidget(body,1);sidebar=QFrame();sidebar.setObjectName('sidebar');sidebar.setFixedWidth(264);sl=layout_for(sidebar,margins=(15,22,15,18),gap=8);switch,sw=box(False,6);self.switches={}
        for bot,name,ic in [('dice','Dice','cube'),('nvoids','Nvoids','send')]:
            bt=QPushButton(name);bt.setObjectName('switch');bt.setCursor(Qt.CursorShape.PointingHandCursor);bt.setCheckable(True);bt.setIcon(icon(ic,self.theme['text'],20,self.theme['disabled']));bt.setMinimumHeight(42);bt.clicked.connect(lambda _=False,bot=bot:self.navigate(bot,self.active[bot]));sw.addWidget(bt,1);self.switches[bot]=bt
        sl.addWidget(switch);sl.addSpacing(18);self.nav_stack=QStackedWidget();self.nav_stack.setObjectName('navStack');sl.addWidget(self.nav_stack,1);self.nav_index={}
        for bot,entries in [('dice',DICE_NAV),('nvoids',OUT_NAV)]:
            nw,nl=box(True,5);nl.addWidget(txt('WORKSPACE','caption'));self.nav_buttons[bot]={}
            for name,ic in entries:
                if bot=='dice' and name=='AI Training':nl.addSpacing(16);nl.addWidget(txt('AI & AUTOMATION','caption'))
                bt=QPushButton(name.replace('&','&&'));bt.setObjectName('nav');bt.setCursor(Qt.CursorShape.PointingHandCursor);bt.setCheckable(True);bt.setIcon(icon(ic,self.theme['text'],19,self.theme['disabled']));bt.setIconSize(QSize(19,19));bt.clicked.connect(lambda _=False,bot=bot,name=name:self.navigate(bot,name));nl.addWidget(bt);self.nav_buttons[bot][name]=bt
            nl.addStretch();self.nav_index[bot]=self.nav_stack.addWidget(nw)
        foot,fl=box(True,6);self.bot_states={}
        for bot in ('dice','nvoids'):
            s=txt(('Dice' if bot=='dice' else 'Nvoids')+'  ·  Offline','muted');fl.addWidget(s);self.bot_states[bot]=s;self._update_bot_indicator(bot,str(self.state[bot].get('status','offline')))
        fl.addWidget(txt('Local workspace · '+('fixture data' if self.preview else 'native desktop'),'muted'));sl.addWidget(foot)
        navigation=QScrollArea();navigation.setFrameShape(QFrame.Shape.NoFrame);navigation.setWidgetResizable(True)
        navigation.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff);navigation.setFixedWidth(264)
        sidebar.setMinimumWidth(0);sidebar.setMaximumWidth(16777215)
        navigation.setWidget(sidebar);b.addWidget(navigation);self.stack=QStackedWidget();b.addWidget(self.stack,1);self.shortcut=QShortcut(QKeySequence('Ctrl+K'),self);self.shortcut.activated.connect(self.command.setFocus)
        self._sidebar_scroll=navigation;self._sidebar_layout=sl;self._sync_sidebar_width()
    def _sync_sidebar_width(self):
        nav=getattr(self,'_sidebar_scroll',None);sl=getattr(self,'_sidebar_layout',None)
        if nav is not None and sl is not None:
            w=204 if self.width()<=1140 else 264
            if nav.minimumWidth()!=w or nav.maximumWidth()!=w:
                nav.setFixedWidth(w)
                sl.setContentsMargins(*((10,16,10,14) if w<240 else (15,22,15,18)))
    def resizeEvent(self,event):
        super().resizeEvent(event)
        self._sync_sidebar_width()
    def _update_bot_indicator(self,bot,status):
        if getattr(self,'_indicator_cache',None) is None:self._indicator_cache={}
        if self._indicator_cache.get(bot)==status:return
        self._indicator_cache[bot]=status
        label=status.replace('_',' ').title();bot_name='Dice' if bot=='dice' else 'Nvoids';kind=status_kind(status);t=self.theme
        if bot in self.bot_states:
            self.bot_states[bot].setText(f'●  {bot_name}  ·  {label}')
            self.bot_states[bot].setStyleSheet(f'color:{t.get(kind,t["muted"])};font-size:12.5px;font-weight:600;')
        if bot in getattr(self,'status_pills',{}):
            bg=t.get(kind+'bg',t['neutralbg']);fg=t.get(kind,t['muted'])
            self.status_pills[bot].setText(f'● {bot_name}: {label}')
            self.status_pills[bot].setStyleSheet(f'QPushButton {{background:{bg};color:{fg};border:1px solid {t["line"]};border-radius:15px;padding:0 12px;min-height:30px;font-size:12.5px;font-weight:600;}} QPushButton:hover {{border:1px solid {fg};}}')
    def navigate(self,bot,name):
        if name not in dict(DICE_NAV if bot=='dice' else OUT_NAV):return
        if (bot,name)!=(self.bot,self.active[self.bot]):
            self.statusBar().clearMessage()
        self.bot=bot;self.active[bot]=name;key=(bot,name)
        if key not in self.pages:
            page=WorkspacePage(self,bot,name);self.pages[key]=page
            if name in ('Apply Jobs','Dashboard'):page.dashboard()
            else:page.build_secondary()
            self.stack.addWidget(page);page.apply_snapshot(self.state[bot]);
            for event in self.events[bot][-2000:]:page.log_event(event)
        self.stack.setCurrentWidget(self.pages[key]);self.nav_stack.setCurrentIndex(self.nav_index[bot]);
        for k,button in self.switches.items():button.setChecked(k==bot)
        for k,button in self.nav_buttons[bot].items():button.setChecked(k==name)
        self.command.clear()
    def command_search(self):
        q=self.command.text().strip().lower()
        if not q:return
        hits=[(bot,name) for bot,items in [('dice',DICE_NAV),('nvoids',OUT_NAV)] for name,_ in items if q in name.lower() or q==bot]
        if len(hits)==1:self.navigate(*hits[0]);return
        m=QMenu(self)
        for bot,name in hits:m.addAction(f'{bot.title()} · {name}',lambda bot=bot,name=name:self.navigate(bot,name))
        if not hits:m.addAction('No matching page').setEnabled(False)
        m.exec(self.command.mapToGlobal(self.command.rect().bottomLeft()))
    def dispatch(self,bot,action,payload):
        if action=='pause' and self.state[bot].get('status')=='paused':action='resume'
        if action not in self.capabilities(bot):raise RuntimeError('This action is not connected. No automation was performed.')
        if self.preview:
            status={'start':'running','collect':'running','draft':'running','autopilot':'running','pause':'paused','resume':'running','stop':'stopped'}.get(action)
            if status:self.on_snapshot(bot,{'status':status})
            self.on_finished(bot,{'message':f'Preview only: {action}. No external action performed.'});return
        self.adapter.request(bot,action,copy.deepcopy(payload))
    def on_snapshot(self,bot,patch):
        if bot not in self.state:return
        self.run_clocks[bot].ingest(patch)
        for k,v in patch.items():
            if k in ('counters','tables','fields'):
                if k=='fields':v={key:value for key,value in v.items() if key not in ('password','api_key','groq_api_key','gmail_app_password')}
                self.state[bot].setdefault(k,{}).update(copy.deepcopy(v))
            else:self.state[bot][k]=copy.deepcopy(v)
        if 'status' in patch:self._update_bot_indicator(bot,str(patch['status']))
        if not self.preview:self.header_state.setText('Connected')
        caps=self.capabilities(bot)
        status_now=self.state[bot].get('status','offline')
        for (b,_),page in self.pages.items():
            if b==bot:
                for button,action in page.action_buttons:
                    enabled=action in caps
                    if button.isEnabled()!=enabled:button.setEnabled(enabled)
                page.apply_snapshot(patch)
                if page.run_buttons:page.set_run_state(status_now,caps=caps)
    def on_event(self,bot,event):
        if bot not in self.events:return
        self.event_seq[bot]+=1;event=dict(event);event['_ui_seq']=self.event_seq[bot];self.events[bot].append(event);self.events[bot]=self.events[bot][-2000:]
        if not self.log_pending:self.log_pending=True;QTimer.singleShot(100,self.flush_logs)
    def flush_logs(self):
        self.log_pending=False
        for (bot,_),page in self.pages.items():
            if not page.log_views:continue
            pending=[e for e in self.events[bot] if e['_ui_seq']>page.last_log_seq]
            if not pending:continue
            for w in page.log_views:w.setUpdatesEnabled(False)
            try:
                for event in pending:page.log_event(event)
            finally:
                for w in page.log_views:w.setUpdatesEnabled(True)
            if 'dice_log_counts' in page._handlers:page._handlers['dice_log_counts']()
    def on_finished(self,bot,result):
        act=str(result.get('action') or '')
        record_pages={'contacts_refresh':'Jobs & Contacts','contacts_previous':'Jobs & Contacts',
                      'contacts_next':'Jobs & Contacts','outcomes_refresh':'Job Outcomes'}
        if (result.get('message') and bot==self.bot
                and self.active[bot]==record_pages.get(act,self.active[bot])):
            self.statusBar().showMessage(f'{bot.title()}: {result["message"]}',7000)
        if result.get('ok') and act in ('save_settings','save_search','profile_save','answer_save','template_save','groq_save','key_add','save_credentials'):
            saved_keys={'save_credentials':{'username','password'},'groq_save':{'groq_api_key'},'key_add':{'provider','key_name','api_key'}}.get(act)
            active_page=self.pages.get((bot,self.active.get(bot,'')))
            for (b,_),page in self.pages.items():
                if b==bot:
                    if saved_keys is not None:
                        page.clear_dirty(keys=saved_keys,state_text='Saved' if page is active_page else None)
                    elif page is active_page:
                        page.clear_dirty(state_text='Saved')
                    if act=='save_credentials' and 'password' in page.fields:
                        page.fields['password'].clear()
                        if callable(getattr(page,'_collapse_cred_editor',None)):page._collapse_cred_editor()
                    if act=='profile_save' and callable(getattr(page,'_on_profile_saved',None)):
                        page._on_profile_saved()
                    if act=='groq_save' and 'groq_api_key' in page.fields:
                        page.fields['groq_api_key'].clear()
                        if bot=='nvoids' and callable(getattr(page,'finish_shared_key_edit',None)):
                            page.finish_shared_key_edit()
                    if act=='key_add' and 'api_key' in page.fields:
                        page.fields['api_key'].clear()
    def on_review(self,bot,request):
        if self.preview or bot not in self.state or 'review_response' not in self.capabilities(bot):return
        if not request.get('request_id'):return  # adapter must treat missing/expired response as rejection
        self.review_queue.append((bot,dict(request)))
        if not self.review_open:QTimer.singleShot(0,self.show_next_review)
    def show_next_review(self):
        if self.review_open or not self.review_queue:return
        self.review_open=True;bot,request=self.review_queue.pop(0)
        try:
            q=QMessageBox(self);q.setWindowTitle(f'{bot.title()} · Review required');q.setTextFormat(Qt.TextFormat.PlainText);q.setText(str(request.get('title','Review this action')));q.setInformativeText(str(request.get('message','Review the actual browser or mailbox before approval.')));q.setDetailedText(str(request.get('details','')));q.setStandardButtons(QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No);q.setDefaultButton(QMessageBox.StandardButton.No);approved=q.exec()==QMessageBox.StandardButton.Yes
            self.dispatch(bot,'review_response',{'request_id':request['request_id'],'approved':approved})
        except Exception:self.statusBar().showMessage('Review response not delivered. The controller must fail closed.',7000)
        finally:
            self.review_open=False
            if self.review_queue:QTimer.singleShot(0,self.show_next_review)
    def apply_window_preferences(self,always_on_top=None,transparent_mode=None,opacity_percent=None):
        if always_on_top is not None:
            flag=bool(always_on_top)
            if self._win_prefs['always_on_top']!=flag:
                self._win_prefs['always_on_top']=flag
                was_visible=self.isVisible()
                self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint,flag)
                if was_visible:self.show()
                for (b,n),p in self.pages.items():
                    cb=p.fields.get('always_on_top')
                    if cb is not None and cb.isChecked()!=flag:
                        cb.blockSignals(True);cb.setChecked(flag);cb.blockSignals(False)
        if transparent_mode is not None:self._win_prefs['transparent_mode']=bool(transparent_mode)
        if opacity_percent is not None:
            try:self._win_prefs['opacity_percent']=max(10.0,min(100.0,float(opacity_percent)))
            except (TypeError,ValueError):pass
        opacity=(self._win_prefs['opacity_percent']/100.0) if self._win_prefs['transparent_mode'] else 1.0
        self.setWindowOpacity(max(0.1,min(1.0,opacity)))
    def toggle_theme(self):
        # Rebuild visual-only pages while retaining edited input, clock and event state; adapter/worker identity is untouched.
        values={k:p.values() for k,p in self.pages.items()};dirty={k:set(p._dirty_fields) for k,p in self.pages.items()};active=dict(self.active);current=(self.bot,self.active[self.bot])
        views={key:({name:table.view_state() for name,table in p.tables.items()},p.scroll.verticalScrollBar().value())
               for key,p in self.pages.items()}
        self.shortcut.setEnabled(False);self.shortcut.deleteLater();self.dark=not self.dark;self.theme=dict(DARK if self.dark else LIGHT);old=self.takeCentralWidget();old.hide();old.deleteLater();self.pages={};self.nav_buttons={};self._indicator_cache={};self.build_shell()
        for key,fields in values.items():
            self.navigate(*key)
            page=self.pages[key]
            tables,position=views[key]
            for name,view in tables.items():page.tables[name].restore_view(view)
            page.load_fields(fields,force=True)
            for dk in dirty.get(key,()):page._set_dirty(dk)
            page.scroll.verticalScrollBar().setValue(position)
        self.active.update(active);self.navigate(*current)
        for bot,s in self.state.items():self._update_bot_indicator(bot,str(s.get('status','offline')))
        if not self.preview and callable(getattr(self.adapter,'save_theme_mode',None)):
            self.adapter.save_theme_mode('dark' if self.dark else 'light')
    def closeEvent(self,event):
        request_shutdown = getattr(self.adapter, 'request_shutdown', None)
        if callable(request_shutdown):
            request_shutdown()
        if not self.adapter.can_close():QMessageBox.information(self,'Automation still active','Stop both bots and wait for their workers and provider operations to finish before closing.');event.ignore();return
        event.accept()
    def seed_preview(self, include_events=True):
        d={'status':'ready','counters':{'found':48,'applied':12,'review':1,'failed':3,'skipped':8,'remaining':24},'current_role':'Senior Data Engineer','resume':'Data Engineer · 84/100','eta':'7 min · fixture','progress':None,'progress_text':'—','fields':{'search_queries':['Data Engineer','Python Developer'],'include_keywords':['Python','SQL'],'exclude_keywords':['Senior Manager'],'filter_employment_type':'ALL','filter_posted_date':'ONE','filter_work_setting':'ALL','filter_location':'Raleigh, NC','filter_radius':'30','filter_easy_apply':True,'bot_speed':1.0,'opacity_percent':100,'keep_screen_awake':True,'review_before_submit':True,'job_application_limit':25,'minimum_ats_fit':25,'gen_score_cap':12.0,'unique_score_cap':30.0,'resume_selection_mode':'combined','ats_bank_minimum':60,'ats_bank_coverage':80,'ats_readability_minimum':55,'ats_confidence_minimum':60,'hybrid_legacy_weight':20,'ats_bank_margin':3},'tables':{'outcomes':[{'title':'Data Engineer','company':'Acme Tech','location':'Raleigh, NC','outcome':'Applied','resume':'Data Engineer','ats_score':84,'recorded_at':'Fixture'},{'title':'Python Developer','company':'Orbit Systems','location':'Remote','outcome':'Needs review','resume':'AI Engineer','ats_score':'Missing required answer','recorded_at':'Fixture'},{'title':'Senior Data Engineer','company':'Vertex Labs','location':'Raleigh, NC','outcome':'Skipped','resume':'Default/None','ats_score':'Excluded keyword','recorded_at':'Fixture'}],'profiles':[{'id':'example','name':'Data Engineer','role_family':'data_engineering','file_path':'fixture.pdf','keywords':['Python','SQL'],'unique_keywords':['Airflow'],'boost_mode':'high'}],'suggestions':[{'keyword':'Airflow','profile':'Data Engineer','source':'Example JD','company':'Acme Tech','status':'pending','created':'Fixture'}],'answers':[{'id':'sponsorship','pattern':'require sponsorship','answer':'No','source':'Fixture'}],'keys':[{'id':'0','provider':'Groq','name':'Primary Groq','masked':'gsk_••••demo','status':'Configured'},{'id':'1','provider':'Gemini','name':'Primary Gemini','masked':'AIza••••demo','status':'Verified'}],'inference':[{'provider':'Groq','calls':'0 live · 0 cached','errors':0,'status':'Idle'},{'provider':'Gemini','calls':'0 live · 0 cached','errors':0,'status':'Idle'}],'training':[{'id':'example','name':'Data Engineer','samples':4,'feedback':'2 manual · 2 auto','updated':'Fixture'}]}}
        n={'status':'ready','counters':{'collected':36,'pipeline':18,'drafted':12,'sent':0,'review':4},'current_role':'Machine Learning Engineer','resume':'Auto-Match (AI)','eta':'—','progress':None,'progress_text':'—','fields':{'nvoids_queries':['Data Engineer','AI Engineer'],'my_core_skills':'Python, SQL, Airflow','exclude_keywords':'W2 only','nvoids_limit':100,'nvoids_max_age_hours':12,'min_match_score':30,'daily_cap':25,'cycle_cap':10,'rest_time_mins':15,'send_mode':'draft','email_provider':'gmail_api','require_resume_attachment':True,'target_resume':'Auto-Match (AI)','cooldown_hours':48,'content_dup_days':7,'reservation_timeout_minutes':120,'excluded_vendor_domains':'googlegroups.com,jobs.nvoids.com','template_selection_mode':'random','subject_template':'Application for {job_title}','template':'Hi {recruiter_name},\n\nI am interested in the {job_title} opportunity. My résumé is attached for review.','resume_selection_mode':'combined','ats_bank_minimum':60,'ats_bank_coverage':80,'ats_readability_minimum':55,'ats_confidence_minimum':60,'hybrid_legacy_weight':20,'ats_bank_margin':3},'tables':{'contacts':[{'title':'Data Engineer','company':'Acme Tech','recruiter':'Example contact','email':'recruiter@example.invalid','email_status':'Drafted','phone_status':'Pending','description':'Synthetic visual fixture only.'},{'title':'AI Engineer','company':'Orbit Systems','recruiter':'Example contact','email_status':'Queued','phone_status':'Pending'},{'title':'ML Engineer','company':'Vertex Labs','email_status':'Needs review','phone_status':'Called'}],'templates':[{'id':'example','name':'Initial outreach','subject':'Application for {job_title}','body':'Synthetic fixture only.','status':'Ready'}]}}
        for bot,data in [('dice',d),('nvoids',n)]:
            self.on_snapshot(bot,data)
            if include_events:
                for tm,level,message in [('09:10:04','INFO','Configuration loaded (fixture)'),('09:11:04','MATCH','Data Engineer · 84/100'),('09:12:04','CONFIRMED','Example outcome recorded'),('09:13:04','REVIEW','Required answer missing — blocked'),('09:14:04','INFO','Fixture results displayed locally')]:self.on_event(bot,{'time':tm,'level':level,'message':message})

def seed_gold_demo(window):
    # Explicitly synthetic and only accessible in preview. No automated external operations.
    if not window.preview:raise RuntimeError('Demo requires offline preview')
    window.on_snapshot('dice',{'status':'running','run_telemetry':{'run_id':'fixture-dice','processed':24,'total':48,'elapsed_seconds':462,'remaining_seconds':450},'progress':50,'progress_text':'24 / 48 jobs (50%)'})
    window.on_snapshot('nvoids',{'status':'running','run_telemetry':{'run_id':'fixture-outreach','processed':12,'total':36,'elapsed_seconds':320,'remaining_seconds':640},'progress':33,'progress_text':'12 / 36 jobs (33%)'})

def offline_self_test(window):
    """No real bot modules, records, browser, credentials or email providers are loaded."""
    assert window.preview
    app=QApplication.instance()
    for bot,entries in [('dice',DICE_NAV),('nvoids',OUT_NAV)]:
        for name,_ in entries:
            window.navigate(bot,name);app.processEvents()
            assert window.stack.currentWidget() is window.pages[(bot,name)]
            assert window.nav_stack.currentIndex()==window.nav_index[bot]
    for _ in range(20):
        window.navigate('dice','Apply Jobs');window.navigate('nvoids','Dashboard')
    app.processEvents();assert len(window.pages)==len(DICE_NAV)+len(OUT_NAV);assert window.nav_stack.count()==2
    # Local fixture controls only: verify the two UI states are independent.
    window.dispatch('dice','start',{});window.dispatch('nvoids','collect',{});assert all(window.state[b]['status']=='running' for b in ('dice','nvoids'))
    window.dispatch('dice','pause',{});assert window.state['dice']['status']=='paused' and window.state['nvoids']['status']=='running'
    window.dispatch('dice','pause',{});assert window.state['dice']['status']=='running'
    window.dispatch('nvoids','stop',{});assert window.state['dice']['status']=='running' and window.state['nvoids']['status']=='stopped'
    window.dispatch('dice','stop',{})
    p=window.pages[('dice','Apply Jobs')];p.fields['filter_location'].setText('Unsaved test location');window.navigate('nvoids','Dashboard');window.navigate('dice','Apply Jobs');assert p.fields['filter_location'].text()=='Unsaved test location'
    window.toggle_theme();app.processEvents();assert window.pages[('dice','Apply Jobs')].fields['filter_location'].text()=='Unsaved test location';window.toggle_theme();app.processEvents()
    for kind in ('bank','matcher','audit','questions','add_job','review'):
        owner=window.pages[('nvoids','Jobs & Contacts')] if kind in ('add_job','review') else window.pages[('dice','Résumés')];d=ActionDialog(owner,kind);d.deleteLater()
    d=ActionDialog(window.pages[('dice','Job Outcomes')],'review');d.deleteLater()
    for width,height in ((1366,768),(1280,720),(1536,1024)):
        window.resize(width,height);app.processEvents()
        for bot in ('dice','nvoids'):
            window.navigate(bot,'Apply Jobs' if bot=='dice' else 'Dashboard');app.processEvents();assert window.stack.currentWidget().isVisible()
    window.seed_preview(include_events=False);window.navigate('dice','Apply Jobs');window.flush_logs()
    print('OFFLINE UI SELF-TEST PASSED: pages, navigation, independent fixture state, theme/input retention, dialog construction, resize smoke. Not live engine tests.')

def main(argv=None,adapter=None):
    parser=argparse.ArgumentParser();parser.add_argument('--preview',action='store_true',help='isolated synthetic data, external actions disabled');parser.add_argument('--workspace',choices=['dice','nvoids'],default='dice');parser.add_argument('--capture-dir',type=Path,help='capture both offline preview views and exit');parser.add_argument('--capture-all',action='store_true',help='include all pages in offline screenshot capture');parser.add_argument('--self-test',action='store_true',help='exercise offline UI navigation and states');parser.add_argument('--gold-demo',action='store_true',help='offline running-state visual fixtures');parser.add_argument('--dark',action='store_true',help='start in dark theme');args=parser.parse_args(argv)
    if (args.capture_dir or args.self_test or args.capture_all or args.gold_demo) and not args.preview:parser.error('capture and self-test require --preview')
    if not args.preview and adapter is None:
        from career_ops_adapter import CareerOpsAdapter
        adapter=CareerOpsAdapter()
    app=QApplication.instance() or QApplication(sys.argv[:1]);app.setStyle('Fusion');app.setFont(QFont('SF Pro Text' if sys.platform=='darwin' else 'Segoe UI',10));window=CareerOpsWindow(adapter=None if args.preview else adapter,preview=args.preview,dark=True if args.dark else None);window.navigate(args.workspace,window.active[args.workspace]);window.show()
    if args.gold_demo:seed_gold_demo(window)
    if args.capture_dir or args.self_test:
        def capture():
            try:
                if args.self_test:offline_self_test(window)
                if args.gold_demo:seed_gold_demo(window)
                if args.capture_dir:
                    args.capture_dir.mkdir(parents=True,exist_ok=True)
                    native_id=int(window.winId())
                    for name in ICONS:
                        rendered=icon(name,window.theme['text'],20).pixmap(20,20).toImage()
                        if not any(rendered.pixelColor(x,y).alpha()>0 for x in range(rendered.width()) for y in range(rendered.height())):
                            raise RuntimeError(f'Embedded icon rendered blank: {name}')
                    for bot,entries in [('dice',DICE_NAV),('nvoids',OUT_NAV)]:
                        window.switches[bot].click()
                        if window.bot!=bot:raise RuntimeError('Workspace switch failed')
                        for name,_ in (entries if args.capture_all else entries[:1]):
                            window.navigate(bot,name);window.flush_logs();app.processEvents()
                            visible=[w for w in app.topLevelWidgets() if w.isVisible() and isinstance(w,QMainWindow)]
                            if visible!=[window] or int(window.winId())!=native_id or app is not QApplication.instance():
                                raise RuntimeError('Workspace did not retain one native main window')
                            slug=name.lower().replace(' & ','-').replace(' ','-')
                            if not window.grab().save(str(args.capture_dir/f'career-ops-{bot}-{slug}.png')):
                                raise OSError('Could not save the preview screenshot')
                    print(f'Captured from {app.platformName()}: one QApplication, one QMainWindow, native handle {native_id}; {len(ICONS)} SVG icons rendered.')
                app.exit(0)
            except Exception:
                import traceback;traceback.print_exc();app.exit(1)
        QTimer.singleShot(250,capture)
    return app.exec()

