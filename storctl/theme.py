"""Colors, fonts and the Qt stylesheet. One color per tier, used everywhere."""
from pathlib import Path

from PySide6.QtGui import QColor, QFont, QPalette

ASSETS = Path(__file__).resolve().parent.parent / "assets"

BG = "#1B1E23"
SURFACE = "#22262C"
RAISED = "#2A2F37"
LINE = "#343A44"
TEXT = "#E7EAEE"
MUTED = "#98A1AD"

TIER_COLOR = {"safe": "#4FC1B0", "rebuild": "#E5AE4A", "personal": "#E7766C", "system": "#66758A"}
DANGER = "#E7766C"


def font(size=10, weight=QFont.Normal, tabular=False):
    f = QFont("Noto Sans", size)
    f.setWeight(weight)
    if tabular and hasattr(QFont, "setFeature"):
        f.setFeature(QFont.Tag("tnum"), 1)
    return f


def palette():
    p = QPalette()
    for role, c in ((QPalette.Window, BG), (QPalette.Base, SURFACE), (QPalette.AlternateBase, RAISED),
                    (QPalette.Text, TEXT), (QPalette.WindowText, TEXT), (QPalette.ButtonText, TEXT),
                    (QPalette.Button, RAISED), (QPalette.Highlight, "#33414A"),
                    (QPalette.HighlightedText, TEXT), (QPalette.ToolTipBase, RAISED),
                    (QPalette.ToolTipText, TEXT), (QPalette.PlaceholderText, MUTED)):
        p.setColor(role, QColor(c))
    p.setColor(QPalette.Disabled, QPalette.Text, QColor("#5E6672"))
    p.setColor(QPalette.Disabled, QPalette.WindowText, QColor("#5E6672"))
    p.setColor(QPalette.Disabled, QPalette.ButtonText, QColor("#5E6672"))
    return p


def stylesheet():
    a = ASSETS.as_posix()
    return f"""
QWidget {{ color: {TEXT}; }}
QMainWindow, QDialog {{ background: {BG}; }}
QLabel#muted {{ color: {MUTED}; }}
QToolTip {{ background: {RAISED}; color: {TEXT}; border: 1px solid {LINE}; padding: 6px 8px; border-radius: 6px; }}

/* sidebar */
QWidget#sidebar {{ background: {SURFACE}; border-right: 1px solid {LINE}; }}
QPushButton#nav {{
    text-align: left; padding: 10px 14px 10px 16px; border: none; border-left: 3px solid transparent;
    border-radius: 0; background: transparent; color: {MUTED};
}}
QPushButton#nav:hover {{ background: {RAISED}; color: {TEXT}; }}
QPushButton#nav:checked {{ background: {BG}; color: {TEXT}; }}
QPushButton#nav[tier="safe"]:checked {{ border-left-color: {TIER_COLOR['safe']}; }}
QPushButton#nav[tier="rebuild"]:checked {{ border-left-color: {TIER_COLOR['rebuild']}; }}
QPushButton#nav[tier="personal"]:checked {{ border-left-color: {TIER_COLOR['personal']}; }}
QPushButton#nav[tier="protect"]:checked {{ border-left-color: {TEXT}; }}

/* buttons */
QPushButton {{
    background: {RAISED}; border: 1px solid {LINE}; border-radius: 7px; padding: 7px 14px;
}}
QPushButton:hover {{ background: #323843; }}
QPushButton:focus {{ border-color: {MUTED}; }}
QPushButton:disabled {{ color: #5E6672; background: {SURFACE}; }}
QPushButton#primary {{ background: {TIER_COLOR['safe']}; color: #10302B; border: none; font-weight: 600; padding: 8px 18px; }}
QPushButton#primary:hover {{ background: #63CFBF; }}
QPushButton#primary:focus {{ border: 2px solid {TEXT}; }}
QPushButton#primary:disabled {{ background: {RAISED}; color: #5E6672; }}
QPushButton#primary[tier="personal"] {{ background: {TIER_COLOR['personal']}; color: #3A1512; }}
QPushButton#primary[tier="personal"]:hover {{ background: #EE8A81; }}
QPushButton#primary[tier="rebuild"] {{ background: {TIER_COLOR['rebuild']}; color: #3A2A08; }}
QPushButton#primary[tier="rebuild"]:hover {{ background: #EDBE64; }}
QPushButton#primary[tier]:disabled {{ background: {RAISED}; color: #5E6672; }}
QPushButton#ghost {{ background: transparent; border: 1px solid {LINE}; color: {MUTED}; }}
QPushButton#ghost:hover {{ color: {TEXT}; border-color: {MUTED}; }}

/* list */
QTreeWidget {{
    background: {BG}; border: none; outline: none; alternate-background-color: {BG};
}}
QTreeWidget::item {{ height: 30px; border: none; }}
QTreeWidget::item:hover {{ background: {SURFACE}; }}
QTreeWidget::item:selected {{ background: #262C33; color: {TEXT}; }}
QTreeView::branch:has-children:closed {{ image: url({a}/branch-closed.svg); }}
QTreeView::branch:has-children:open {{ image: url({a}/branch-open.svg); }}
QTreeView::indicator {{ width: 16px; height: 16px; }}
QTreeView::indicator:unchecked {{ border: 1.5px solid #5E6672; border-radius: 4px; background: transparent; }}
QTreeView::indicator:unchecked:hover {{ border-color: {MUTED}; }}
QTreeView::indicator:checked {{ image: url({a}/check.svg); }}
QTreeView::indicator:indeterminate {{ image: url({a}/partial.svg); }}
QHeaderView::section {{
    background: {BG}; color: {MUTED}; border: none; border-bottom: 1px solid {LINE};
    padding: 6px 8px; font-weight: 600;
}}

QTextBrowser, QPlainTextEdit {{ background: {SURFACE}; border: 1px solid {LINE}; border-radius: 10px; padding: 10px; }}
QSplitter::handle {{ background: {LINE}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {LINE}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #4A525E; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {LINE}; border-radius: 4px; min-width: 30px; }}

QFrame#card {{ background: {SURFACE}; border: 1px solid {LINE}; border-radius: 12px; }}
QWidget#footer {{ background: {SURFACE}; border-top: 1px solid {LINE}; }}
"""
