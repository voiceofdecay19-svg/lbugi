"""Extra full-window screens: DATA (analysis results), SYSTEM (live monitors) and the boot overlay."""
from __future__ import annotations

import time

import psutil
from PyQt6.QtCore import QRectF, Qt, QTimer
from PyQt6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPen
from PyQt6.QtWidgets import (
    QAbstractItemView, QComboBox, QHBoxLayout, QHeaderView, QLabel, QTableWidget,
    QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget,
)

from nexus import (
    CorrMap, ChartCanvas, F, Gauge, GlassButton, HoloPanel, KpiCard, LiveLine, N, NavTabs,
    NxProgressBar, col, qss_combo,
)

_KIND_COLOR = {"num": "#00d4ff", "cat": "#b45cff", "date": "#ffb300", "text": "#5d6b82"}
_CHART_LABEL = {"hist": "HISTOGRAM", "line": "TREND", "bar": "TOP VALUES", "donut": "SHARE"}


def _table_qss() -> str:
    return f"""
        QTableWidget {{
            background: transparent; color: {N.TEXT}; border: none; gridline-color: transparent;
            selection-background-color: #2a1650; selection-color: {N.TEXT};
            alternate-background-color: rgba(255,255,255,6);
        }}
        QHeaderView::section {{
            background: transparent; color: {N.TEXT_DIM}; border: none;
            border-bottom: 1px solid #241446; padding: 3px 6px; font-weight: bold;
        }}
        QTableWidget::item {{ padding: 2px 6px; border: none; }}
        QScrollBar:vertical {{ background: transparent; width: 6px; }}
        QScrollBar::handle:vertical {{ background: #4a2a90; border-radius: 3px; min-height: 20px; }}
        QScrollBar:horizontal {{ background: transparent; height: 6px; }}
        QScrollBar::handle:horizontal {{ background: #4a2a90; border-radius: 3px; }}
        QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
    """


def _make_table(headers: list[str]) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels(headers)
    t.setFont(F(8))
    t.verticalHeader().setVisible(False)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setShowGrid(False)
    t.setAlternatingRowColors(True)
    t.setStyleSheet(_table_qss())
    t.horizontalHeader().setStretchLastSection(True)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    t.verticalHeader().setDefaultSectionSize(22)
    return t


class DataScreen(QWidget):
    """Everything the data_analysis tool precomputed, drawn with animated charts."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._payload: dict | None = None
        self._col: str = ""
        self._kinds: list[str] = []
        self._ins_queue: list[str] = []

        self._content = QWidget(self)
        root = QVBoxLayout(self._content)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        # KPI row
        krow = QHBoxLayout()
        krow.setSpacing(8)
        self.k_rows = KpiCard("ROWS", "violet")
        self.k_cols = KpiCard("COLUMNS", "cyan")
        self.k_miss = KpiCard("MISSING", "amber")
        self.k_dupe = KpiCard("DUPLICATES", "red")
        self.k_file = KpiCard("DATASET", "green")
        for k in (self.k_rows, self.k_cols, self.k_miss, self.k_dupe, self.k_file):
            krow.addWidget(k)
        root.addLayout(krow)

        # middle: chart + column table
        mid = QHBoxLayout()
        mid.setSpacing(8)
        chart = HoloPanel("VISUALISATION", "violet", scanning=True)
        top = QHBoxLayout()
        self.combo = QComboBox()
        self.combo.setFont(F(8))
        self.combo.setFixedHeight(28)
        self.combo.setMinimumWidth(170)
        self.combo.setStyleSheet(qss_combo(N.VARIANTS["violet"]))
        self.combo.currentTextChanged.connect(self._on_combo)
        top.addWidget(self.combo)
        top.addStretch()
        self.tabs = NavTabs(["—"], "violet")
        self.tabs.changed.connect(self._on_kind)
        top.addWidget(self.tabs)
        chart.body.addLayout(top)
        self.chart = ChartCanvas("violet")
        chart.body.addWidget(self.chart, 1)
        mid.addWidget(chart, 3)

        cols = HoloPanel("COLUMNS", "cyan")
        self.cols_tbl = _make_table(["COLUMN", "TYPE", "NULL", "SUMMARY"])
        self.cols_tbl.itemSelectionChanged.connect(self._on_row)
        cols.body.addWidget(self.cols_tbl)
        mid.addWidget(cols, 2)
        root.addLayout(mid, 5)

        # bottom: insights, correlation, preview
        bot = QHBoxLayout()
        bot.setSpacing(8)
        ins = HoloPanel("INSIGHTS", "amber")
        self.ins_box = QTextEdit()
        self.ins_box.setReadOnly(True)
        self.ins_box.setFont(F(8.5))
        self.ins_box.setStyleSheet(f"QTextEdit {{ background: transparent; color: {N.TEXT}; border: none; }}")
        ins.body.addWidget(self.ins_box)
        bot.addWidget(ins, 3)

        corr = HoloPanel("CORRELATIONS", "blue")
        self.corr = CorrMap()
        corr.body.addWidget(self.corr)
        bot.addWidget(corr, 3)

        prev = HoloPanel("PREVIEW", "green")
        self.prev_tbl = _make_table(["—"])
        prev.body.addWidget(self.prev_tbl)
        bot.addWidget(prev, 4)
        root.addLayout(bot, 3)

        # empty state
        self._empty = QWidget(self)
        el = QVBoxLayout(self._empty)
        el.setAlignment(Qt.AlignmentFlag.AlignCenter)
        t1 = QLabel("NO DATASET LOADED")
        t1.setFont(F(15, True, "display", 4))
        t1.setStyleSheet(f"color: {N.VARIANTS['violet']};")
        t1.setAlignment(Qt.AlignmentFlag.AlignCenter)
        t2 = QLabel("Drop a CSV, Excel or JSON file on the HUD screen,\nthen say “analyse this”.")
        t2.setFont(F(9))
        t2.setAlignment(Qt.AlignmentFlag.AlignCenter)
        t2.setStyleSheet(f"color: {N.TEXT_DIM};")
        el.addWidget(t1)
        el.addWidget(t2)
        self._content.hide()

        self._ins_tmr = QTimer(self)
        self._ins_tmr.setInterval(380)
        self._ins_tmr.timeout.connect(self._next_insight)

    def resizeEvent(self, e):
        self._content.setGeometry(self.rect())
        self._empty.setGeometry(self.rect())
        super().resizeEvent(e)

    # ── loading a payload ───────────────────────────────────────────────────
    def set_payload(self, p: dict):
        self._payload = p
        self._empty.hide()
        self._content.show()

        self.k_rows.set_value(p["rows"], 0, "", p["file"])
        self.k_cols.set_value(p["cols"], 0, "", "fields")
        self.k_miss.set_value(p["missing_pct"], 1, "%", "of all cells")
        self.k_dupe.set_value(p["dupes"], 0, "", "repeated rows")
        self.k_file.set_text(p["file"][:14], p["size"])

        t = self.cols_tbl
        t.blockSignals(True)
        t.setRowCount(len(p["columns"]))
        for r, c in enumerate(p["columns"]):
            vals = [c["name"], c["kind"].upper(), str(c["nulls"]), c.get("summary", "")]
            for k, v in enumerate(vals):
                it = QTableWidgetItem(v)
                if k == 1:
                    it.setForeground(QBrush(QColor(_KIND_COLOR.get(c["kind"], N.TEXT))))
                t.setItem(r, k, it)
        t.resizeColumnsToContents()
        t.blockSignals(False)

        self.combo.blockSignals(True)
        self.combo.clear()
        self.combo.addItems([c["name"] for c in p["columns"]])
        self.combo.blockSignals(False)

        if p.get("corr"):
            self.corr.set_data(p["corr"]["cols"], p["corr"]["matrix"])
        else:
            self.corr.set_data([], [])

        pt = self.prev_tbl
        pt.setColumnCount(len(p["preview_cols"]))
        pt.setHorizontalHeaderLabels(p["preview_cols"])
        pt.setRowCount(len(p["preview"]))
        for r, row in enumerate(p["preview"]):
            for k, v in enumerate(row):
                pt.setItem(r, k, QTableWidgetItem(v))
        pt.resizeColumnsToContents()

        self.ins_box.clear()
        self._ins_queue = list(p["insights"])
        self._ins_tmr.start()

        self._select(p.get("focus") or p["columns"][0]["name"])

    def _next_insight(self):
        if not self._ins_queue:
            self._ins_tmr.stop()
            return
        txt = self._ins_queue.pop(0).replace("<", "&lt;")
        self.ins_box.append(f'<span style="color:{N.VARIANTS["amber"]}">◆</span> {txt}<br>')

    # ── selection plumbing ─────────────────────────────────────────────────
    def _on_combo(self, name: str):
        if name and name != self._col:
            self._select(name)

    def _on_row(self):
        rows = self.cols_tbl.selectionModel().selectedRows()
        if rows and self._payload:
            name = self._payload["columns"][rows[0].row()]["name"]
            if name != self._col:
                self._select(name)

    def _select(self, name: str):
        if not self._payload:
            return
        info = next((c for c in self._payload["columns"] if c["name"] == name), None)
        if info is None:
            return
        self._col = name
        self.combo.blockSignals(True)
        self.combo.setCurrentText(name)
        self.combo.blockSignals(False)
        names = [c["name"] for c in self._payload["columns"]]
        self.cols_tbl.blockSignals(True)
        self.cols_tbl.selectRow(names.index(name))
        self.cols_tbl.blockSignals(False)
        self._kinds = [k for k in ("hist", "line", "bar", "donut") if k in info["charts"]]
        if not self._kinds:
            self.chart.set_data("bar", [], [])
            self.tabs.set_labels(["—"])
            return
        self.tabs.set_labels([_CHART_LABEL[k] for k in self._kinds])
        self._draw(info, self._kinds[0])

    def _on_kind(self, i: int):
        info = next((c for c in self._payload["columns"] if c["name"] == self._col), None) if self._payload else None
        if info and 0 <= i < len(self._kinds):
            self._draw(info, self._kinds[i])

    def _draw(self, info: dict, kind: str):
        labels, values = info["charts"][kind]
        variant = {"num": "cyan", "cat": "violet", "date": "amber"}.get(info["kind"], "violet")
        self.chart.set_data(kind, labels, values, variant)


class SystemScreen(QWidget):
    """Live CPU / memory / network history, disks and the busiest processes."""

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        row = QHBoxLayout()
        row.setSpacing(8)
        self._lines: dict[str, LiveLine] = {}
        self._gauges: dict[str, Gauge] = {}
        for key, title, var in (("cpu", "CPU LOAD", "violet"), ("mem", "MEMORY", "blue"), ("net", "NETWORK  MB/s", "green")):
            panel = HoloPanel(title, var, scanning=(key == "cpu"))
            inner = QHBoxLayout()
            inner.setSpacing(6)
            ln = LiveLine(var, n=60)
            self._lines[key] = ln
            inner.addWidget(ln, 1)
            if key != "net":
                g = Gauge(key.upper(), variant=var)
                g.setFixedSize(110, 90)
                self._gauges[key] = g
                inner.addWidget(g)
            panel.body.addLayout(inner)
            row.addWidget(panel)
        root.addLayout(row, 3)

        bot = QHBoxLayout()
        bot.setSpacing(8)
        procs = HoloPanel("TOP PROCESSES", "cyan")
        self.tbl = _make_table(["PROCESS", "CPU %", "MEM %"])
        procs.body.addWidget(self.tbl)
        bot.addWidget(procs, 3)

        disks = HoloPanel("STORAGE", "amber")
        self._disk_bars: list[tuple[str, NxProgressBar]] = []
        try:
            for part in psutil.disk_partitions(all=False)[:6]:
                try:
                    use = psutil.disk_usage(part.mountpoint)
                except Exception:
                    continue
                bar = NxProgressBar(part.mountpoint[:14], "amber")
                bar.set_value(use.percent, f"{use.used / 1e9:.0f}/{use.total / 1e9:.0f} GB")
                disks.body.addWidget(bar)
                self._disk_bars.append((part.mountpoint, bar))
        except Exception:
            pass
        disks.body.addStretch()
        bot.addWidget(disks, 2)
        root.addLayout(bot, 4)

        self._last_net = (time.time(), psutil.net_io_counters())
        self._tmr = QTimer(self)
        self._tmr.setInterval(1000)
        self._tmr.timeout.connect(self._tick)
        self._tmr.start()
        psutil.cpu_percent(None)

    def _tick(self):
        if not self.isVisible():
            return
        cpu = psutil.cpu_percent(None)
        mem = psutil.virtual_memory().percent
        self._lines["cpu"].push(cpu, 100)
        self._lines["mem"].push(mem, 100)
        self._gauges["cpu"].set_value(cpu)
        self._gauges["mem"].set_value(mem)
        now, io = time.time(), psutil.net_io_counters()
        t0, io0 = self._last_net
        dt = max(0.2, now - t0)
        mbs = ((io.bytes_recv - io0.bytes_recv) + (io.bytes_sent - io0.bytes_sent)) / dt / 1e6
        self._last_net = (now, io)
        self._lines["net"].push(mbs, 1.0)
        # processes
        rows = []
        for pr in psutil.process_iter(["name", "cpu_percent", "memory_percent"]):
            try:
                i = pr.info
                rows.append((i["name"] or "?", i["cpu_percent"] or 0.0, i["memory_percent"] or 0.0))
            except Exception:
                continue
        rows.sort(key=lambda r: (r[1], r[2]), reverse=True)
        rows = rows[:10]
        self.tbl.setRowCount(len(rows))
        for r, (nm, c, m) in enumerate(rows):
            for k, v in enumerate((nm[:28], f"{c:.1f}", f"{m:.1f}")):
                self.tbl.setItem(r, k, QTableWidgetItem(v))


class BootOverlay(QWidget):
    """Typed start-up sequence that fades out; click to skip."""

    _LINES = [
        "HEXED CORE ................ ONLINE",
        "NEURAL LINK ............... NEGOTIATING",
        "AUDIO PIPELINE ............ CALIBRATED",
        "TOOLBELT (19 MODULES) ..... ARMED",
        "MEMORY .................... RESTORED",
        "GOOD TO SEE YOU.",
    ]

    def __init__(self, parent=None, on_done=None):
        super().__init__(parent)
        self._on_done = on_done
        self._t0 = time.time()
        self._alpha = 1.0
        self._leaving = False
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._tmr = QTimer(self)
        self._tmr.setInterval(30)
        self._tmr.timeout.connect(self._tick)
        self._tmr.start()

    def mousePressEvent(self, e):
        self._leaving = True

    def _tick(self):
        el = time.time() - self._t0
        if el > 3.0:
            self._leaving = True
        if self._leaving:
            self._alpha -= 0.08
            if self._alpha <= 0:
                self._tmr.stop()
                self.hide()
                if self._on_done:
                    self._on_done()
                self.deleteLater()
                return
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        a = max(0.0, self._alpha)
        W, H = self.width(), self.height()
        p.fillRect(self.rect(), col(N.VOID, int(252 * a)))
        el = time.time() - self._t0
        c = N.VARIANTS["violet"]
        p.setFont(F(30, True, "display", 14))
        p.setPen(QPen(col(c, int(255 * a)), 1))
        p.drawText(QRectF(0, H / 2 - 120, W, 60), Qt.AlignmentFlag.AlignCenter, "HEXED")
        p.setFont(F(9, False, "mono", 1.5))
        n_lines = min(len(self._LINES), int(el / 0.42))
        for i in range(n_lines):
            last = i == len(self._LINES) - 1
            p.setPen(QPen(col(N.VARIANTS["green"] if not last else c, int(235 * a)), 1))
            p.drawText(QRectF(0, H / 2 - 40 + i * 20, W, 18), Qt.AlignmentFlag.AlignCenter, self._LINES[i])
        # progress bar
        bw = min(360, W * 0.5)
        x0, y0 = (W - bw) / 2, H / 2 + 100
        frac = min(1.0, el / 2.6)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(col(N.GRID, int(255 * a))))
        p.drawRoundedRect(QRectF(x0, y0, bw, 4), 2, 2)
        g = QLinearGradient(x0, 0, x0 + bw, 0)
        g.setColorAt(0.0, col(c, int(120 * a)))
        g.setColorAt(1.0, col("#ff3df2", int(255 * a)))
        p.setBrush(QBrush(g))
        p.drawRoundedRect(QRectF(x0, y0, bw * frac, 4), 2, 2)
