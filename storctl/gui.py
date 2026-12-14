"""Storage Manager: the desktop app on top of the storctl engine."""
import html
import re
import sys
import time

from PySide6.QtCore import QRectF, QThread, QUrl, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QDesktopServices, QFont, QIcon, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QDialog, QDialogButtonBox, QFrame, QHBoxLayout, QHeaderView, QLabel,
    QMainWindow, QPlainTextEdit, QPushButton, QSplitter, QStackedWidget, QStyle, QStyledItemDelegate,
    QStyleOptionViewItem, QTextBrowser, QToolTip, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from . import clean, history, rules, theme
from .theme import BG, LINE, MUTED, SURFACE, TEXT, TIER_COLOR, font
from .util import disk_free, human, short

TIERS = [
    ("safe", "Safe caches", "These rebuild themselves. Everything safe to clear is already ticked."),
    ("rebuild", "Rebuildable", "Can be rebuilt or downloaded again, but that takes time. Tick only what you don't need."),
    ("personal", "Your files", "Your own files, biggest first. They go to the Trash, so you can undo; "
                               "the space comes back when you empty the Trash."),
]
ITEM = Qt.UserRole
FREES = Qt.UserRole + 1


def repolish(w):
    w.style().unpolish(w)
    w.style().polish(w)


class Worker(QThread):
    progress = Signal(str)
    finished_with = Signal(object)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        self.finished_with.emit(self.fn(self.progress.emit))


# --- the disk map: what the partition is made of -----------------------------
class DiskMap(QWidget):
    """Full-width bar of the partition. Ticked items show hatched: that part becomes free."""

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(30)
        self.setMouseTracking(True)
        self.total, self.segs, self.sel, self.hit = 1, [], {}, []

    def set_data(self, total, segs, sel):
        self.total, self.segs, self.sel = max(total, 1), segs, sel
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 4.5, -0.5, -4.5)
        shape = QPainterPath()
        shape.addRoundedRect(r, 7, 7)
        p.fillPath(shape, QColor(SURFACE))
        p.setClipPath(shape)
        self.hit = []
        x = r.left()
        for key, label, size, color in self.segs:
            w = r.width() * size / self.total
            if w < 0.5:
                continue
            seg = QRectF(x, r.top(), w, r.height())
            p.fillRect(seg, QColor(color))
            chosen = min(self.sel.get(key, 0), size)
            if chosen:
                sw = max(2.0, r.width() * chosen / self.total)
                part = QRectF(x + w - sw, r.top(), sw, r.height())
                p.fillRect(part, QColor(color).darker(170))
                p.fillRect(part, QBrush(QColor(color), Qt.BDiagPattern))
            p.fillRect(QRectF(x + w - 1, r.top(), 2, r.height()), QColor(BG))
            self.hit.append((seg, f"{label}: {human(size)}" + (f"\n{human(chosen)} ticked to clean" if chosen else "")))
            x += w
        free = QRectF(x, r.top(), r.right() - x, r.height())
        self.hit.append((free, f"Free: {human(self.total * free.width() / r.width())}"))
        p.setClipping(False)
        p.setPen(QPen(QColor(LINE), 1))
        p.drawPath(shape)

    def mouseMoveEvent(self, e):
        for rect, text in self.hit:
            if rect.contains(e.position()):
                QToolTip.showText(e.globalPosition().toPoint(), text, self)
                return
        QToolTip.hideText()


# --- sidebar -------------------------------------------------------------------
class NavButton(QPushButton):
    def __init__(self, tier, title):
        super().__init__()
        self.setObjectName("nav")
        self.setProperty("tier", tier)
        self.setCheckable(True)
        self.setMinimumHeight(60)
        dot = TIER_COLOR.get(tier, TEXT)
        self.title = QLabel(f"<span style='color:{dot}'>●</span>&nbsp; {html.escape(title)}")
        self.title.setFont(font(10.5, QFont.DemiBold))
        self.sub = QLabel("")
        self.sub.setFont(font(9, tabular=True))
        self.sub.setStyleSheet(f"color:{MUTED}; padding-left: 19px;")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 8, 12, 8)
        lay.setSpacing(2)
        for lbl in (self.title, self.sub):
            lbl.setAttribute(Qt.WA_TransparentForMouseEvents)
            lay.addWidget(lbl)


# --- one tier: list + details --------------------------------------------------
class FreesDelegate(QStyledItemDelegate):
    """Draws a size bar in the tier's color behind the 'Frees' number."""

    def __init__(self, page):
        super().__init__(page)
        self.page = page

    def paint(self, p, opt, idx):
        frees = idx.data(FREES)
        o = QStyleOptionViewItem(opt)
        self.initStyleOption(o, idx)
        text, o.text = o.text, ""
        o.widget.style().drawControl(QStyle.CE_ItemViewItem, o, p, o.widget)
        enabled = bool(opt.state & QStyle.State_Enabled)
        r = QRectF(opt.rect).adjusted(6, 8, -6, -8)
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        c = QColor(TIER_COLOR[self.page.tier])
        c.setAlpha(70 if enabled else 22)
        p.setBrush(c)
        if frees is not None and self.page.max_frees:
            p.drawRoundedRect(QRectF(r.left(), r.top(), max(3.0, r.width() * frees / self.page.max_frees), r.height()), 3, 3)
        p.setPen(QColor(TEXT if enabled and frees is not None else MUTED if enabled else "#5E6672"))
        p.setFont(font(9.5, QFont.Normal if frees is not None else QFont.DemiBold, tabular=True))
        p.drawText(QRectF(opt.rect).adjusted(6, 0, -10, 0), Qt.AlignRight | Qt.AlignVCenter, text)
        p.restore()


class TierPage(QWidget):
    changed = Signal()

    def __init__(self, tier, blurb):
        super().__init__()
        self.tier = tier
        self.max_frees = 0
        intro = QLabel(blurb)
        intro.setObjectName("muted")
        intro.setWordWrap(True)

        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Name", "Size", "Frees", "Notes"])
        self.tree.setUniformRowHeights(True)
        self.tree.setIndentation(18)
        self.tree.setTextElideMode(Qt.ElideMiddle)
        self.tree.setItemDelegateForColumn(2, FreesDelegate(self))
        h = self.tree.header()
        h.setSectionResizeMode(0, QHeaderView.Stretch)
        h.setSectionResizeMode(1, QHeaderView.Fixed)
        h.setSectionResizeMode(2, QHeaderView.Fixed)
        h.setSectionResizeMode(3, QHeaderView.Interactive)
        h.setStretchLastSection(False)
        h.resizeSection(1, 86)
        h.resizeSection(2, 130)
        h.resizeSection(3, 190)
        self.tree.itemChanged.connect(lambda *_: self.changed.emit())
        self.tree.currentItemChanged.connect(self.show_details)
        self.tree.itemDoubleClicked.connect(lambda *_: self.open_folder())

        self.details = QTextBrowser()
        self.details.setOpenLinks(False)
        self.details.document().setDefaultStyleSheet(
            f"h3 {{ font-size: 13pt; margin-bottom: 6px; }} p {{ line-height: 140%; }}"
            f"code {{ font-family: 'JetBrains Mono'; font-size: 9pt; color: {TEXT}; }}"
            f".muted {{ color: {MUTED}; }} .warn {{ color: {theme.DANGER}; }}")
        self.open_btn = QPushButton("Show in file manager")
        self.open_btn.setObjectName("ghost")
        self.open_btn.clicked.connect(self.open_folder)
        self.open_btn.setEnabled(False)
        side = QWidget()
        sl = QVBoxLayout(side)
        sl.setContentsMargins(12, 0, 0, 0)
        sl.addWidget(self.details, 1)
        sl.addWidget(self.open_btn, alignment=Qt.AlignRight)

        split = QSplitter(Qt.Horizontal)
        split.setHandleWidth(1)
        split.addWidget(self.tree)
        split.addWidget(side)
        split.setStretchFactor(0, 5)
        split.setStretchFactor(1, 2)
        split.setSizes([700, 330])

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 12)
        lay.setSpacing(12)
        lay.addWidget(intro)
        lay.addWidget(split, 1)
        self.empty_details()

    def empty_details(self):
        self.details.setHtml("<p class='muted'>Pick a row to see what it is, how to get it back, "
                             "and every step cleaning it takes.</p>")

    def load(self, items):
        self.tree.blockSignals(True)
        self.tree.clear()
        self.max_frees = max((i.frees for i in items), default=0)
        groups = {}
        for it in items:
            groups.setdefault(it.group, []).append(it)
        for name, members in sorted(groups.items(), key=lambda g: -sum(i.frees for i in g[1])):
            g = QTreeWidgetItem(self.tree, [f"{name}   {len(members)}", human(sum(i.size for i in members)),
                                            human(sum(i.frees for i in members)), ""])
            g.setFont(0, font(10, QFont.DemiBold))
            g.setFlags(g.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsAutoTristate)
            g.setCheckState(0, Qt.Unchecked)
            for col in (1, 2):
                g.setFont(col, font(9.5, QFont.DemiBold, tabular=True))
                g.setTextAlignment(col, Qt.AlignRight | Qt.AlignVCenter)
                g.setForeground(col, QColor(MUTED))
            for it in sorted(members, key=lambda i: -i.frees):
                row = QTreeWidgetItem(g, [it.title, human(it.size), human(it.frees), it.blocked or it.info])
                row.setData(0, ITEM, it)
                row.setData(2, FREES, it.frees)
                row.setToolTip(0, short(it.path) if it.path else it.title)
                row.setToolTip(3, it.blocked or it.info)
                row.setFont(1, font(9.5, tabular=True))
                row.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
                row.setForeground(1, QColor(MUTED))
                row.setForeground(3, QColor(TIER_COLOR["rebuild"] if it.blocked else MUTED))
                if it.blocked:
                    row.setFlags(row.flags() & ~Qt.ItemIsUserCheckable)
                    row.setDisabled(True)
                else:
                    row.setCheckState(0, Qt.Checked if it.default_on else Qt.Unchecked)
            g.setExpanded(len(groups) <= 3 or len(members) <= 8)
        self.tree.blockSignals(False)
        if not items:
            QTreeWidgetItem(self.tree, ["Nothing here right now."]).setDisabled(True)
        self.empty_details()
        self.changed.emit()

    def selected(self):
        out = []
        for gi in range(self.tree.topLevelItemCount()):
            g = self.tree.topLevelItem(gi)
            for ci in range(g.childCount()):
                row = g.child(ci)
                if row.checkState(0) == Qt.Checked and not row.isDisabled():
                    out.append(row.data(0, ITEM))
        return out

    def current(self):
        row = self.tree.currentItem()
        return row.data(0, ITEM) if row else None

    def show_details(self, *_):
        it = self.current()
        self.open_btn.setEnabled(bool(it and it.path))
        if not it:
            return self.empty_details()
        color = TIER_COLOR[it.tier]
        steps = "".join(f"<li><code>{html.escape(s)}</code></li>" for s in it.plan())
        blocked = f"<p class='warn'>Can't be cleaned right now. {html.escape(it.blocked)}</p>" if it.blocked else ""
        shared = "" if it.size - it.frees < max(10 * 1024**2, it.size // 50) else \
            (f"<p class='muted'>{human(it.size)} on disk, but only {human(it.frees)} comes back: "
             f"the rest is shared with other folders.</p>")
        where = f"<p class='muted'>{html.escape(short(it.path))}</p>" if it.path else ""
        self.details.setHtml(
            f"<h3>{html.escape(it.title)}</h3>"
            f"<p><span style='color:{color}; font-size:16pt; font-weight:600'>{human(it.frees)}</span>"
            f"<span class='muted'>&nbsp; comes back</span></p>"
            f"{blocked}<p>{re.sub(r'`([^`]+)`', r'<code>\1</code>', html.escape(it.why))}</p>{shared}{where}"
            f"<p class='muted' style='margin-top:12px'>Cleaning it will:</p><ol>{steps}</ol>")

    def open_folder(self):
        it = self.current()
        if it and it.path:
            target = it.path if it.path.is_dir() else it.path.parent
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(target)))


# --- protection ---------------------------------------------------------------
class ProtectionPage(QWidget):
    def __init__(self):
        super().__init__()
        card = QFrame()
        card.setObjectName("card")
        title = QLabel("Keep the package cache small")
        title.setFont(font(13, QFont.DemiBold))
        body = QLabel(
            "After every install, update or removal, pacman keeps only the newest 2 versions of each "
            "package, so you can still roll back one update, and drops cached copies of packages you "
            "removed. It runs on its own: no more clearing the pacman cache by hand.")
        body.setWordWrap(True)
        body.setObjectName("muted")
        self.state = QLabel()
        self.state.setFont(font(10.5, QFont.DemiBold))
        self.button = QPushButton()
        self.button.clicked.connect(self.toggle)
        self.note = QLabel()
        self.note.setObjectName("muted")
        self.note.setWordWrap(True)
        where = QLabel(f"Adds one file: <code>{clean.HOOK_DST}</code>. Asks for your password once.")
        where.setObjectName("muted")
        hook = QPlainTextEdit(readOnly=True)
        hook.setPlainText(clean.HOOK_SRC.read_text())
        hook.setFont(QFont("JetBrains Mono", 9))
        hook.setFixedHeight(290)

        row = QHBoxLayout()
        row.addWidget(self.state)
        row.addStretch(1)
        row.addWidget(self.button)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(22, 20, 22, 20)
        cl.setSpacing(10)
        cl.addWidget(title)
        cl.addWidget(body)
        cl.addSpacing(6)
        cl.addLayout(row)
        cl.addWidget(self.note)
        cl.addSpacing(6)
        cl.addWidget(where)
        cl.addWidget(hook)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 12)
        intro = QLabel("Stop space from piling up again.")
        intro.setObjectName("muted")
        lay.addWidget(intro)
        lay.addSpacing(4)
        lay.addWidget(card)
        lay.addStretch(1)
        self.refresh()

    def refresh(self, message=""):
        s = clean.hook_state()
        dot = {"on": TIER_COLOR["safe"], "off": MUTED, "outdated": TIER_COLOR["rebuild"]}[s]
        label = {"on": "On", "off": "Off", "outdated": "On, but an older version"}[s]
        self.state.setText(f"<span style='color:{dot}'>●</span>&nbsp; {label}")
        self.button.setText({"on": "Turn off", "off": "Turn on", "outdated": "Update"}[s])
        self.button.setObjectName("ghost" if s == "on" else "primary")
        repolish(self.button)
        self.button.setEnabled(True)
        self.note.setText(message)

    def toggle(self):
        turn_on = clean.hook_state() != "on"
        self.button.setEnabled(False)
        self.note.setText("Waiting for your password…")
        self.worker = Worker(lambda _say: clean.set_hook(turn_on))
        self.worker.finished_with.connect(lambda res: self.refresh(
            ("Turned on. It runs after your next pacman update." if turn_on else "Turned off.")
            if res[0] else res[1]))
        self.worker.start()


# --- dialogs -------------------------------------------------------------------
class ConfirmDialog(QDialog):
    def __init__(self, parent, items, tier):
        super().__init__(parent)
        personal = tier == "personal"
        self.setWindowTitle("Check before cleaning")
        self.resize(780, 540)
        head = QLabel(f"<span style='font-size:14pt; font-weight:600'>{len(items)} items, "
                      f"{human(sum(i.frees for i in items))} comes back</span>")
        sub = QLabel(("Files go to the Trash; empty it to get the space back. " if personal else "")
                     + "This is everything that will happen, in order.")
        sub.setObjectName("muted")
        text = QPlainTextEdit(readOnly=True)
        text.setFont(QFont("JetBrains Mono", 9))
        lines = []
        for it in items:
            lines.append(f"{it.title}  ({human(it.frees)})")
            lines += [f"    {s}" for s in it.plan()]
        if any(i.root_commands for i in items):
            lines.append("\nSystem items ask for your password once, through the usual KDE prompt.")
        text.setPlainText("\n".join(lines))
        buttons = QDialogButtonBox()
        cancel = buttons.addButton("Cancel", QDialogButtonBox.RejectRole)
        go = buttons.addButton("Move to Trash" if personal else "Clean now", QDialogButtonBox.AcceptRole)
        go.setObjectName("primary")
        go.setProperty("tier", tier)
        cancel.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(8)
        lay.addWidget(head)
        lay.addWidget(sub)
        lay.addWidget(text, 1)
        lay.addWidget(buttons)


class RunDialog(QDialog):
    """Shows the cleaning log live, then the result."""

    def __init__(self, parent, items, personal):
        super().__init__(parent)
        self.personal = personal
        self.setWindowTitle("Cleaning")
        self.resize(780, 500)
        self.summary = QLabel("<span style='font-size:14pt; font-weight:600'>Cleaning…</span>")
        self.log = QPlainTextEdit(readOnly=True)
        self.log.setFont(QFont("JetBrains Mono", 9))
        self.close_btn = QPushButton("Close")
        self.close_btn.setEnabled(False)
        self.close_btn.clicked.connect(self.accept)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.addWidget(self.summary)
        lay.addWidget(self.log, 1)
        lay.addWidget(self.close_btn, alignment=Qt.AlignRight)
        self.worker = Worker(lambda say: clean.clean(items, say=say))
        self.worker.progress.connect(self.log.appendPlainText)
        self.worker.finished_with.connect(self.done_cleaning)
        self.worker.start()

    def done_cleaning(self, result):
        report, freed = result
        bad = [it for it, ok, _ in report if not ok]
        self.log.appendPlainText("")
        for it, ok, msg in report:
            self.log.appendPlainText(f"{'✓' if ok else '✗'} {it.title}: {msg}")
        what = "Moved to Trash." if self.personal else f"Freed {human(max(freed, 0))}."
        self.summary.setText(f"<span style='font-size:14pt; font-weight:600'>{what}</span>"
                             + (f"<span style='color:{MUTED}'>&nbsp; {len(bad)} skipped, see below.</span>" if bad else ""))
        self.setWindowTitle("Done")
        self.close_btn.setEnabled(True)
        self.close_btn.setObjectName("primary")
        repolish(self.close_btn)
        self.close_btn.setFocus()

    def reject(self):  # Esc does nothing while it's still running
        if self.close_btn.isEnabled():
            super().reject()


# --- main window ------------------------------------------------------------
class Main(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Storage Manager")
        self.resize(1180, 780)
        self.items = []

        # header
        self.free_label = QLabel()
        self.after_label = QLabel()
        self.after_label.setFont(font(10, tabular=True))
        self.scan_btn = QPushButton("Scan again")
        self.scan_btn.setObjectName("ghost")
        self.scan_btn.clicked.connect(self.scan)
        self.map = DiskMap()
        self.legend = QLabel()
        self.legend.setFont(font(9, tabular=True))
        top = QHBoxLayout()
        top.addWidget(self.free_label)
        top.addStretch(1)
        top.addWidget(self.after_label)
        top.addSpacing(14)
        top.addWidget(self.scan_btn)
        header = QWidget()
        hl = QVBoxLayout(header)
        hl.setContentsMargins(24, 18, 24, 14)
        hl.setSpacing(8)
        hl.addLayout(top)
        hl.addWidget(self.map)
        hl.addWidget(self.legend)

        # sidebar + pages
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(232)
        sl = QVBoxLayout(sidebar)
        sl.setContentsMargins(0, 10, 0, 10)
        sl.setSpacing(2)
        self.stack = QStackedWidget()
        self.nav = QButtonGroup(self)
        self.nav.setExclusive(True)
        self.pages, self.navs = {}, {}
        for i, (tier, title, blurb) in enumerate(TIERS):
            page = TierPage(tier, blurb)
            page.changed.connect(self.update_selection)
            self.pages[tier] = page
            self.stack.addWidget(page)
            b = NavButton(tier, title)
            self.navs[tier] = b
            self.nav.addButton(b, i)
            sl.addWidget(b)
        sl.addSpacing(14)
        rule = QFrame()
        rule.setFixedHeight(1)
        rule.setStyleSheet(f"background:{LINE}; margin: 0 16px;")
        sl.addWidget(rule)
        sl.addSpacing(14)
        self.protect = ProtectionPage()
        self.stack.addWidget(self.protect)
        pb = NavButton("protect", "Protection")
        self.nav.addButton(pb, len(TIERS))
        self.navs["protect"] = pb
        sl.addWidget(pb)
        sl.addStretch(1)
        self.navs["safe"].setChecked(True)
        self.nav.idClicked.connect(self.go_to)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        body.addWidget(sidebar)
        body.addWidget(self.stack, 1)

        # footer
        footer = QWidget()
        footer.setObjectName("footer")
        self.status = QLabel()
        self.status.setObjectName("muted")
        self.sel_label = QLabel()
        self.sel_label.setFont(font(10, tabular=True))
        self.clean_btn = QPushButton()
        self.clean_btn.setObjectName("primary")
        self.clean_btn.clicked.connect(self.clean_selected)
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(24, 10, 24, 10)
        fl.addWidget(self.status, 1)
        fl.addWidget(self.sel_label)
        fl.addSpacing(14)
        fl.addWidget(self.clean_btn)

        central = QWidget()
        lay = QVBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(header)
        sep = QFrame()
        sep.setFixedHeight(1)
        sep.setStyleSheet(f"background:{LINE};")
        lay.addWidget(sep)
        lay.addLayout(body, 1)
        lay.addWidget(footer)
        self.setCentralWidget(central)

        self.update_header()
        self.scan()

    # navigation
    def go_to(self, i):
        self.stack.setCurrentIndex(i)
        self.update_selection()

    def current_page(self):
        w = self.stack.currentWidget()
        return w if isinstance(w, TierPage) else None

    # header
    def update_header(self, selected=None):
        total, used, free = disk_free()
        self.free_label.setText(
            f"<span style='font-size:24pt; font-weight:600'>{human(free)}</span>"
            f"<span style='color:{MUTED}; font-size:12pt'>&nbsp; free of {human(total)}</span>")
        sums = {t: sum(i.frees for i in self.items if i.tier == t) for t, *_ in TIERS}
        other = max(used - sum(sums.values()), 0)
        segs = [("system", "System and other files", other, TIER_COLOR["system"])]
        segs += [(t, name, sums[t], TIER_COLOR[t]) for t, name in
                 (("personal", "Your files"), ("rebuild", "Rebuildable"), ("safe", "Safe caches"))]
        sel = {}
        page = self.current_page()
        if page and selected:
            sel[page.tier] = sum(i.frees for i in selected)
        self.map.set_data(total, segs, sel)
        parts = [f"<span style='color:{c}'>●</span>&nbsp;{n} {human(s)}" for _, n, s, c in segs if s or not self.items]
        parts.append(f"<span style='color:{MUTED}'>○</span>&nbsp;Free {human(free)}")
        self.legend.setText(f"<span style='color:{MUTED}'>" + "&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;".join(parts) + "</span>")
        gain = sum(sel.values())
        self.after_label.setText(
            f"<span style='color:{MUTED}'>After cleaning the ticked items: </span>"
            f"<b>{human(free + gain)} free</b>" if gain else "")

    # scanning
    def scan(self):
        self.scan_btn.setEnabled(False)
        self.clean_btn.setEnabled(False)
        self.stack.setEnabled(False)
        self.worker = Worker(lambda say: rules.scan(progress=say))
        self.worker.progress.connect(self.status.setText)
        self.worker.finished_with.connect(self.scan_done)
        self.worker.start()

    def scan_done(self, items):
        self.items = items
        history.record(items)
        for tier, title, _ in TIERS:
            mine = [i for i in items if i.tier == tier]
            self.pages[tier].load(mine)
            self.navs[tier].sub.setText(f"{human(sum(i.frees for i in mine))} in {len(mine)} items")
        s = clean.hook_state()
        self.navs["protect"].sub.setText({"on": "Package cache: kept small", "off": "Package cache: not protected",
                                          "outdated": "Needs an update"}[s])
        self.stack.setEnabled(True)
        self.scan_btn.setEnabled(True)
        self.status.setText(f"Scanned at {time.strftime('%H:%M')}." + self.growth_note())
        self.update_selection()

    def growth_note(self):
        prev = history.previous()
        if not prev:
            return ""
        now = {i.id: i.size for i in self.items}
        names = {i.id: i.title for i in self.items}
        grew = sorted(((now[k] - v, k) for k, v in prev["sizes"].items() if k in now), reverse=True)
        top = [(d, names[k]) for d, k in grew[:2] if d > 200 * 1024**2]
        when = time.strftime("%d %b", time.localtime(prev["ts"]))
        return f"  Grew since {when}: " + ", ".join(f"{n} +{human(d)}" for d, n in top) + "." if top else ""

    # selection + cleaning
    def update_selection(self, *_):
        page = self.current_page()
        sel = page.selected() if page else []
        self.update_header(sel)
        if not page:
            self.sel_label.setText("")
            self.clean_btn.hide()
            return
        self.clean_btn.show()
        n = len(sel)
        noun = "item" if n == 1 else "items"
        self.sel_label.setText(f"<span style='color:{MUTED}'>{n} ticked, </span><b>{human(sum(i.frees for i in sel))}</b>"
                               f"<span style='color:{MUTED}'> comes back</span>")
        self.clean_btn.setText(f"Move {n} {noun} to Trash" if page.tier == "personal" else f"Clean {n} {noun}")
        self.clean_btn.setProperty("tier", page.tier)
        repolish(self.clean_btn)
        self.clean_btn.setEnabled(n > 0 and self.scan_btn.isEnabled())

    def clean_selected(self):
        page = self.current_page()
        items = page.selected() if page else []
        if not items or ConfirmDialog(self, items, page.tier).exec() != QDialog.Accepted:
            return
        RunDialog(self, items, page.tier == "personal").exec()
        self.scan()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Storage Manager")
    app.setDesktopFileName("storage-manager")
    app.setStyle("Fusion")
    app.setPalette(theme.palette())
    app.setFont(font(10))
    app.setStyleSheet(theme.stylesheet())
    app.setWindowIcon(QIcon(str(theme.ASSETS / "storage-manager.svg")))
    w = Main()
    w.show()
    sys.exit(app.exec())
