"""Графический интерфейс zapret-combo (PySide6)."""
from __future__ import annotations

import sys
from typing import Any, Callable

from PySide6.QtCore import (
    QEasingCurve,
    QPropertyAnimation,
    Qt,
    QThread,
    QTimer,
    Signal,
)
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QFrame,
    QGraphicsOpacityEffect,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import client, state
from .constants import APP_NAME, APP_TITLE, APP_VERSION, SETTINGS_HINT
from .settings import Settings, SettingsError
from .strategies import ROLES, ROLE_LABELS, default_strategies_list, validate_args

STYLESHEET = """
QMainWindow, QWidget#root { background-color: #0f172a; }
QWidget#page { background-color: #111c33; }
QLabel { background: transparent; }
QLabel#title { font-size: 22px; font-weight: 700; color: #f8fafc; }
QLabel#subtitle { color: #94a3b8; }
QLabel#hint { color: #94a3b8; }
QLabel#badgeOk {
    background: #166534; color: #dcfce7; padding: 6px 14px;
    border-radius: 8px; font-weight: 600;
}
QLabel#badgeOff {
    background: #7f1d1d; color: #fee2e2; padding: 6px 14px;
    border-radius: 8px; font-weight: 600;
}
QLabel#badgeWarn {
    background: #78350f; color: #fef3c7; padding: 6px 14px;
    border-radius: 8px; font-weight: 600;
}
QFrame#card {
    background: #1e293b; border: 1px solid #334155; border-radius: 10px;
}
QLabel#cardCaption { color: #94a3b8; font-size: 11px; }
QLabel#cardValue { color: #f8fafc; font-size: 15px; font-weight: 600; }
QLabel#warnBanner {
    background: #78350f; color: #fef3c7; border: 1px solid #b45309;
    border-radius: 8px; padding: 8px 12px;
}
QPushButton {
    background: #1e293b; border: 1px solid #334155; border-radius: 8px;
    padding: 8px 14px; color: #e2e8f0;
}
QPushButton:hover { background: #273449; border-color: #475569; }
QPushButton:pressed { background: #0f172a; }
QPushButton:disabled { color: #64748b; border-color: #1e293b; }
QPushButton#primary {
    background: #d97706; border-color: #d97706; color: #ffffff; font-weight: 600;
}
QPushButton#primary:hover { background: #b45309; border-color: #b45309; }
QPushButton#primary:disabled { background: #78350f; border-color: #78350f; color: #fde68a; }
QTabWidget::pane {
    border: 1px solid #334155; border-radius: 10px; background: #111c33; top: -1px;
}
QTabBar::tab {
    background: transparent; color: #94a3b8; padding: 8px 16px; border: none;
}
QTabBar::tab:selected { color: #f8fafc; border-bottom: 2px solid #f59e0b; }
QTabBar::tab:hover { color: #cbd5e1; }
QTableWidget {
    background: #0f172a; alternate-background-color: #14203a;
    border: 1px solid #334155; border-radius: 8px; gridline-color: #1e293b;
    selection-background-color: #b45309; selection-color: #ffffff;
}
QHeaderView::section {
    background: #1e293b; color: #cbd5e1; padding: 6px 8px; border: none;
    border-bottom: 1px solid #334155; font-weight: 600;
}
QPlainTextEdit, QLineEdit, QComboBox {
    background: #0f172a; border: 1px solid #334155; border-radius: 8px;
    padding: 6px 8px; color: #e2e8f0; selection-background-color: #b45309;
}
QComboBox QAbstractItemView {
    background: #1e293b; border: 1px solid #334155;
    selection-background-color: #b45309; color: #e2e8f0;
}
QGroupBox {
    border: 1px solid #334155; border-radius: 10px; margin-top: 10px;
    padding: 10px; background: #111c33;
}
QGroupBox::title {
    subcontrol-origin: margin; left: 12px; padding: 0 6px; color: #94a3b8;
}
QProgressBar {
    border: 1px solid #334155; border-radius: 8px; background: #0f172a;
    text-align: center; height: 18px; color: #e2e8f0;
}
QProgressBar::chunk { background: #d97706; border-radius: 7px; }
QScrollBar:vertical { background: #0f172a; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: #334155; border-radius: 5px; min-height: 24px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QScrollBar:horizontal { background: #0f172a; height: 10px; margin: 0; }
QScrollBar::handle:horizontal { background: #334155; border-radius: 5px; min-width: 24px; }
"""


def _mono() -> QFont:
    f = QFont("monospace")
    f.setStyleHint(QFont.TypeWriter)
    return f


class Worker(QThread):
    done = Signal(dict)

    def __init__(self, fn: Callable[[], dict], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:
        try:
            res = self._fn()
        except Exception as exc:  # noqa: BLE001
            res = {"ok": False, "message": f"{type(exc).__name__}: {exc}", "data": {}}
        self.done.emit(res)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"{APP_TITLE} {APP_VERSION}")
        self.resize(980, 720)
        self.settings = Settings.load()
        self._worker: Worker | None = None
        self._test_worker: Worker | None = None
        self._tray: QSystemTrayIcon | None = None
        self._poll = QTimer(self)
        self._poll.setInterval(700)
        self._poll.timeout.connect(self._poll_progress)
        self._build_ui()
        self._setup_tray()
        self.refresh_status()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh_status)
        self._timer.start(5000)

    # ---------- UI ----------
    def _build_ui(self) -> None:
        root = QWidget(self)
        root.setObjectName("root")
        lay = QVBoxLayout(root)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(12)

        head = QHBoxLayout()
        title = QLabel(APP_TITLE)
        title.setObjectName("title")
        head.addWidget(title)
        sub = QLabel(f"версия {APP_VERSION}")
        sub.setObjectName("subtitle")
        head.addWidget(sub, 0, Qt.AlignBottom)
        head.addStretch(1)
        self.status_badge = QLabel("…")
        self.status_badge.setObjectName("badgeWarn")
        head.addWidget(self.status_badge)
        lay.addLayout(head)

        cards = QHBoxLayout()
        cards.setSpacing(10)
        self._cards: dict[str, QLabel] = {}
        for key, caption in (
            ("service", "СЕРВИС ZAPRET"),
            ("nfqws", "NFQWS"),
            ("tunnel", "ТУННЕЛЬ"),
            ("config", "НАСТРОЙКИ"),
        ):
            frame, val = self._make_card(caption)
            self._cards[key] = val
            cards.addWidget(frame, 1)
        lay.addLayout(cards)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        self.btn_toggle = QPushButton("Включить zapret")
        self.btn_toggle.setObjectName("primary")
        self.btn_toggle.setMinimumHeight(36)
        self.btn_toggle.clicked.connect(self.toggle_service)
        self.btn_apply = QPushButton("Применить настройки")
        self.btn_apply.setMinimumHeight(36)
        self.btn_apply.clicked.connect(self.apply_settings)
        self.btn_restore = QPushButton("Откатить")
        self.btn_restore.setMinimumHeight(36)
        self.btn_restore.clicked.connect(self.restore_config)
        self.btn_refresh = QPushButton("Обновить")
        self.btn_refresh.setMinimumHeight(36)
        self.btn_refresh.clicked.connect(self.refresh_status)
        for b in (self.btn_toggle, self.btn_apply, self.btn_restore):
            btns.addWidget(b)
        btns.addStretch(1)
        btns.addWidget(self.btn_refresh)
        lay.addLayout(btns)

        self.polkit_warn = QLabel(
            "⚠ Не запущен графический polkit-агент (hyprpolkitagent / polkit-gnome / "
            "polkit-kde-agent) — окно ввода пароля при применении настроек не откроется. "
            "Запустите его (или перезайдите в сессию, если он добавлен в автозапуск)."
        )
        self.polkit_warn.setObjectName("warnBanner")
        self.polkit_warn.setWordWrap(True)
        self.polkit_warn.setVisible(False)
        lay.addWidget(self.polkit_warn)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_strategies_tab(), "Стратегии")
        self.tabs.addTab(self._build_settings_tab(), "Маршрутизация")
        self.tabs.addTab(self._build_log_tab(), "Журнал")
        lay.addWidget(self.tabs, 1)
        self.setCentralWidget(root)

    @staticmethod
    def _make_card(caption: str) -> tuple[QFrame, QLabel]:
        frame = QFrame()
        frame.setObjectName("card")
        l = QVBoxLayout(frame)
        l.setContentsMargins(12, 8, 12, 10)
        l.setSpacing(2)
        cap = QLabel(caption)
        cap.setObjectName("cardCaption")
        val = QLabel("—")
        val.setObjectName("cardValue")
        l.addWidget(cap)
        l.addWidget(val)
        return frame, val

    def _build_strategies_tab(self) -> QWidget:
        w = QWidget()
        w.setObjectName("page")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)

        info = QLabel(
            "Проверка запускает каждую стратегию в изолированной таблице nftables "
            "(боевой конфиг не меняется) и смотрит, открывается ли TLS к тестовым хостам. "
            "Затем назначьте рабочие стратегии ролям и нажмите «Применить настройки». "
            "Наведите на строку, чтобы увидеть детали по хостам."
        )
        info.setObjectName("hint")
        info.setWordWrap(True)
        lay.addWidget(info)

        self.tbl = QTableWidget(0, 4)
        self.tbl.setHorizontalHeaderLabels(["Стратегия", "Аргументы", "Проверка", "Успех"])
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tbl.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tbl.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tbl.setWordWrap(False)
        self.tbl.setTextElideMode(Qt.ElideRight)
        self.tbl.setAlternatingRowColors(True)
        self.tbl.setShowGrid(False)
        self.tbl.verticalHeader().setDefaultSectionSize(30)
        self.tbl.verticalHeader().setSectionResizeMode(QHeaderView.Fixed)
        hh = self.tbl.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.Interactive)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.tbl.setColumnWidth(2, 200)
        lay.addWidget(self.tbl, 1)

        self.progress = QProgressBar()
        self.progress.setVisible(False)
        self.progress.setFormat("%v/%m")
        lay.addWidget(self.progress)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.btn_test = QPushButton("Проверить все стратегии")
        self.btn_test.setObjectName("primary")
        self.btn_test.clicked.connect(self.test_strategies)
        self.btn_auto = QPushButton("Автоподбор")
        self.btn_auto.setObjectName("primary")
        self.btn_auto.setToolTip("Прогнать все стратегии по ролям, выбрать лучшие и применить")
        self.btn_auto.clicked.connect(self.auto_tune)
        self.btn_add = QPushButton("Добавить")
        self.btn_add.clicked.connect(self.add_strategy)
        self.btn_del = QPushButton("Удалить")
        self.btn_del.clicked.connect(self.remove_strategy)
        self.btn_reset = QPushButton("Сбросить список")
        self.btn_reset.clicked.connect(self.reset_strategies)
        for b in (self.btn_test, self.btn_auto, self.btn_add, self.btn_del, self.btn_reset):
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)

        roles_box = QGroupBox("Назначение ролей — какие стратегии попадают в конфиг zapret")
        grid = QGridLayout(roles_box)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(6)
        self.role_boxes: dict[str, QComboBox] = {}
        for col, role in enumerate(ROLES):
            lbl = QLabel(ROLE_LABELS.get(role, role))
            lbl.setObjectName("hint")
            lbl.setWordWrap(True)
            cb = QComboBox()
            cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(18)
            cb.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self.role_boxes[role] = cb
            grid.addWidget(lbl, 0, col)
            grid.addWidget(cb, 1, col)
            grid.setColumnStretch(col, 1)
        lay.addWidget(roles_box)

        self._fill_table()
        return w

    def _build_settings_tab(self) -> QWidget:
        w = QWidget()
        w.setObjectName("page")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)

        g0 = QGroupBox("Тестовые хосты для проверки стратегий (по одному на строку)")
        l0 = QVBoxLayout(g0)
        self.ed_hosts = QPlainTextEdit("\n".join(self.settings.test_hosts))
        self.ed_hosts.setFont(_mono())
        self.ed_hosts.setMaximumHeight(76)
        l0.addWidget(self.ed_hosts)
        lay.addWidget(g0)

        g1 = QGroupBox("Прямые диапазоны IPv4 (в обход туннеля, через zapret)")
        l1 = QVBoxLayout(g1)
        self.ed_subnets = QPlainTextEdit("\n".join(self.settings.direct_subnets))
        self.ed_subnets.setFont(_mono())
        self.ed_subnets.setPlaceholderText("один CIDR на строку, например 142.250.0.0/15")
        l1.addWidget(self.ed_subnets)
        lay.addWidget(g1, 3)

        g2 = QGroupBox("Домены для альтернативной стратегии")
        l2 = QVBoxLayout(g2)
        self.ed_domains = QPlainTextEdit("\n".join(self.settings.hostfakesplit_domains))
        self.ed_domains.setFont(_mono())
        self.ed_domains.setPlaceholderText("один домен на строку, например youtubei.googleapis.com")
        l2.addWidget(self.ed_domains)
        lay.addWidget(g2, 1)

        hint = QLabel(SETTINGS_HINT)
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        return w

    def _build_log_tab(self) -> QWidget:
        w = QWidget()
        w.setObjectName("page")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 12, 12, 12)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setFont(_mono())
        lay.addWidget(self.log)
        return w

    # ---------- strategies table ----------
    def _fill_table(self) -> None:
        self.tbl.setRowCount(0)
        for st in self.settings.strategies:
            self._append_row(st["id"], st["name"], st["args"])
        self._refresh_roles()

    def _append_row(self, sid: str, name: str, args: str) -> None:
        r = self.tbl.rowCount()
        self.tbl.insertRow(r)
        it_name = QTableWidgetItem(name)
        it_name.setData(Qt.UserRole, sid)
        it_args = QTableWidgetItem(args)
        it_args.setFont(_mono())
        it_args.setToolTip(args)
        self.tbl.setItem(r, 0, it_name)
        self.tbl.setItem(r, 1, it_args)
        self.tbl.setItem(r, 2, QTableWidgetItem("—"))
        self.tbl.setItem(r, 3, QTableWidgetItem("—"))

    def _refresh_roles(self) -> None:
        items = [
            (self.tbl.item(r, 0).data(Qt.UserRole), self.tbl.item(r, 0).text())
            for r in range(self.tbl.rowCount())
        ]
        for role, cb in self.role_boxes.items():
            cur = self.settings.roles.get(role)
            cb.blockSignals(True)
            cb.clear()
            for sid, name in items:
                cb.addItem(name, sid)
            idx = cb.findData(cur)
            if idx >= 0:
                cb.setCurrentIndex(idx)
            cb.blockSignals(False)

    def _table_strategies(self) -> list[dict[str, str]]:
        out = []
        for r in range(self.tbl.rowCount()):
            out.append(
                {
                    "id": self.tbl.item(r, 0).data(Qt.UserRole),
                    "name": self.tbl.item(r, 0).text(),
                    "args": self.tbl.item(r, 1).text(),
                }
            )
        return out

    def add_strategy(self) -> None:
        from PySide6.QtWidgets import QInputDialog

        args, ok = QInputDialog.getText(
            self, APP_TITLE, "Аргументы nfqws (без --qnum/--user/--new):",
            text="--filter-tcp=443 --dpi-desync=hostfakesplit --dpi-desync-split-pos=1 --dpi-desync-fooling=md5sig",
        )
        if not ok or not args.strip():
            return
        try:
            args = validate_args(args)
        except ValueError as exc:
            QMessageBox.critical(self, APP_TITLE, str(exc))
            return
        name, ok = QInputDialog.getText(self, APP_TITLE, "Название стратегии:", text=args[:48])
        if not ok:
            return
        sid = f"custom{self.tbl.rowCount()}"
        self._append_row(sid, (name or args)[:80], args)
        self._refresh_roles()

    def remove_strategy(self) -> None:
        r = self.tbl.currentRow()
        if r < 0:
            return
        self.tbl.removeRow(r)
        self._refresh_roles()

    def reset_strategies(self) -> None:
        if QMessageBox.question(self, APP_TITLE, "Вернуть стандартный список стратегий?") != QMessageBox.Yes:
            return
        self.settings.strategies = default_strategies_list()
        self.settings.roles = {}
        self._fill_table()

    def test_strategies(self) -> None:
        if self._test_worker is not None and self._test_worker.isRunning():
            self._append_log("проверка уже идёт…")
            return
        strategies = self._table_strategies()
        hosts = [h.strip() for h in self.ed_hosts.toPlainText().splitlines() if h.strip()]
        self.btn_test.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setRange(0, len(strategies))
        self.progress.setValue(0)
        self.progress.setFormat("проверяется… (%v/%m)")
        for r in range(self.tbl.rowCount()):
            it = self.tbl.item(r, 2)
            it.setText("…")
            it.setForeground(QColor("#94a3b8"))
            it.setToolTip("")
            self.tbl.item(r, 3).setText("—")
            self.tbl.item(r, 3).setForeground(QColor("#94a3b8"))
        self._append_log(f"— проверка {len(strategies)} стратегий на {len(hosts)} хостах…")

        w = Worker(lambda: client.call_test_strategies(strategies, hosts), self)
        w.done.connect(self._on_test_done)
        self._test_worker = w
        w.start()
        self._poll.start()

    def auto_tune(self) -> None:
        if (self._test_worker is not None and self._test_worker.isRunning()) or (
            self._worker is not None and self._worker.isRunning()
        ):
            self._append_log("уже выполняется другое действие…")
            return
        try:
            s = self._collect_settings()
        except SettingsError as exc:
            QMessageBox.critical(self, APP_TITLE, f"Проверьте настройки:\n{exc}")
            return
        self.btn_auto.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setRange(0, 0)
        self.progress.setFormat("автоподбор стратегий…")
        self._append_log("— автоподбор: проверяю стратегии по ролям…")
        w = Worker(lambda: client.call_autotune(s), self)
        w.done.connect(self._on_autotune_done)
        self._test_worker = w
        w.start()
        self._poll.start()

    def _on_autotune_done(self, res: dict) -> None:
        self._poll.stop()
        self.btn_auto.setEnabled(True)
        self.progress.setVisible(False)
        data = res.get("data") or {}
        ok = bool(res.get("ok"))
        self._append_log(f"{'OK' if ok else 'ОШИБКА'}: автоподбор: {res.get('message', '')}")
        if not ok:
            QMessageBox.warning(self, APP_TITLE, res.get("message", "автоподбор не удался"))
            return
        roles = data.get("roles") or {}
        self.settings.roles.update(roles)
        for role, sid in roles.items():
            cb = self.role_boxes.get(role)
            if cb is not None:
                idx = cb.findData(sid)
                if idx >= 0:
                    cb.setCurrentIndex(idx)
        results = data.get("results") or []
        flat = []
        for v in results.values() if isinstance(results, dict) else []:
            flat.extend(v)
        for res_row in flat:
            for r in range(self.tbl.rowCount()):
                it = self.tbl.item(r, 0)
                if it and it.data(Qt.UserRole) == res_row.get("id"):
                    self._set_result_row(r, res_row)
        lines = [f"{k}: {v}" for k, v in roles.items()]
        if QMessageBox.question(
            self, APP_TITLE,
            "Автоподбор выбрал: " + ", ".join(lines) + ". Применить и перезапустить zapret?",
        ) == QMessageBox.Yes:
            self.apply_settings()

    def _poll_progress(self) -> None:
        prog = client.read_progress()
        results = prog.get("results") or []
        for i, res in enumerate(results):
            if i >= self.tbl.rowCount():
                break
            self._set_result_row(i, res)
        self.progress.setValue(len(results))
        if prog.get("current"):
            self.progress.setFormat(f"проверяется: {prog['current']} (%v/%m)")

    def _set_result_row(self, row: int, res: dict) -> None:
        ok = bool(res.get("ok"))
        cnt = res.get("ok_count", 0)
        tot = res.get("total", 0)
        probes = res.get("probes") or []
        errs = [
            f"{p.get('host')}: {p.get('err') or 'fail'}"
            for p in probes
            if not p.get("ok")
        ]
        it_chk = self.tbl.item(row, 2)
        if ok:
            it_chk.setText("OK")
            it_chk.setForeground(QColor("#22c55e"))
        elif errs:
            text = errs[0] + (f"  (+{len(errs) - 1})" if len(errs) > 1 else "")
            it_chk.setText(text)
            it_chk.setForeground(QColor("#f87171"))
        else:
            it_chk.setText(str(res.get("error") or "ошибка"))
            it_chk.setForeground(QColor("#f87171"))
        it_chk.setToolTip(
            "\n".join(
                f"{p.get('host')} — {'ok' if p.get('ok') else p.get('err')}"
                for p in probes
            )
            or str(it_chk.text())
        )
        it_cnt = self.tbl.item(row, 3)
        it_cnt.setText(f"{cnt}/{tot}")
        it_cnt.setForeground(QColor("#22c55e" if ok else "#ef4444"))

    def _on_test_done(self, res: dict) -> None:
        self._poll.stop()
        self.btn_test.setEnabled(True)
        self.progress.setVisible(False)
        data = res.get("data") or {}
        results = data.get("results") or []
        for i, r in enumerate(results):
            if i < self.tbl.rowCount():
                self._set_result_row(i, r)
        ok_n = sum(1 for r in results if r.get("ok"))
        self._append_log(f"{'OK' if res.get('ok') else 'ОШИБКА'}: проверка: {res.get('message', '')}")
        if not res.get("ok"):
            QMessageBox.warning(self, APP_TITLE, res.get("message", "ошибка проверки"))
        elif ok_n:
            good = next((r for r in results if r.get("ok")), None)
            if good and QMessageBox.question(
                self, APP_TITLE,
                f"Назначить рабочую стратегию «{good['name']}» её роли и применить?",
            ) == QMessageBox.Yes:
                role = "http" if "--filter-tcp=80" in good["args"] else "tls"
                self.settings.roles[role] = good["id"]
                self._refresh_roles()
                self.apply_settings()

    # ---------- tray ----------
    def _setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        icon = QIcon.fromTheme("security-high", QIcon.fromTheme("network-transmit-receive"))
        self._tray = QSystemTrayIcon(icon, self)
        self._tray.setToolTip(APP_TITLE)
        menu = QMenu()
        act_show = QAction("Открыть", self)
        act_show.triggered.connect(self.show_and_raise)
        act_toggle = QAction("Вкл/выкл zapret", self)
        act_toggle.triggered.connect(self.toggle_service)
        act_quit = QAction("Выход", self)
        act_quit.triggered.connect(QApplication.quit)
        for a in (act_show, act_toggle):
            menu.addAction(a)
        menu.addSeparator()
        menu.addAction(act_quit)
        self._tray.setContextMenu(menu)
        self._tray.activated.connect(self._tray_clicked)
        self._tray.show()

    def _tray_clicked(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.show_and_raise()

    def show_and_raise(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    # ---------- helpers ----------
    def _append_log(self, text: str) -> None:
        self.log.appendPlainText(text)

    def _run(self, label: str, fn: Callable[[], dict]) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._append_log(f"{label}: уже выполняется другое действие…")
            return
        self._append_log(f"— {label}…")
        w = Worker(fn, self)
        w.done.connect(lambda res, lbl=label: self._on_result(lbl, res))
        self._worker = w
        w.start()

    def _on_result(self, label: str, res: dict[str, Any]) -> None:
        ok = bool(res.get("ok"))
        self._append_log(f"{'OK' if ok else 'ОШИБКА'}: {label}: {res.get('message', '')}")
        if not ok:
            QMessageBox.warning(self, APP_TITLE, f"{label}:\n{res.get('message', '')}")
        self.refresh_status()

    # ---------- actions ----------
    def refresh_status(self) -> None:
        st = state.collect()
        active = bool(st.get("service_active"))
        if active:
            self.status_badge.setText("zapret ВКЛЮЧЁН")
            self.status_badge.setObjectName("badgeOk")
        else:
            self.status_badge.setText("zapret ВЫКЛЮЧЕН")
            self.status_badge.setObjectName("badgeOff")
        self.status_badge.style().unpolish(self.status_badge)
        self.status_badge.style().polish(self.status_badge)

        if st.get("warp_active"):
            tunnel = "WARP"
        elif st.get("throne_tun"):
            tunnel = "Throne"
        else:
            tunnel = "нет"

        self._cards["service"].setText("Включён" if active else "Выключен")
        self._cards["service"].setStyleSheet(
            "color:#4ade80;" if active else "color:#f87171;"
        )
        self._cards["nfqws"].setText("работает" if st.get("nfqws_running") else "нет")
        self._cards["nfqws"].setStyleSheet(
            "color:#4ade80;" if st.get("nfqws_running") else "color:#f87171;"
        )
        self._cards["tunnel"].setText(tunnel)
        self._cards["tunnel"].setStyleSheet(
            "color:#4ade80;" if tunnel != "нет" else "color:#fbbf24;"
        )
        self._cards["config"].setText("применены" if st.get("custom_installed") else "не применены")
        self._cards["config"].setStyleSheet(
            "color:#4ade80;" if st.get("custom_installed") else "color:#fbbf24;"
        )

        self.btn_toggle.setText("Выключить zapret" if active else "Включить zapret")
        need_polkit = (
            not st.get("is_root")
            and bool(st.get("pkexec_available"))
            and not bool(st.get("polkit_agent"))
        )
        self.polkit_warn.setVisible(need_polkit)
        if self._tray is not None:
            self._tray.setToolTip(f"{APP_TITLE}: {'ВКЛ' if active else 'выкл'}")

    def toggle_service(self) -> None:
        action = "stop" if state.collect().get("service_active") else "start"
        self._run(f"systemctl {action} zapret", lambda a=action: client.call(a))

    def _collect_settings(self) -> Settings:
        roles = {role: cb.currentData() for role, cb in self.role_boxes.items()}
        s = Settings(
            direct_subnets=self.ed_subnets.toPlainText().splitlines(),
            hostfakesplit_domains=self.ed_domains.toPlainText().splitlines(),
            strategies=self._table_strategies(),
            roles={k: v for k, v in roles.items() if v},
            test_hosts=[h.strip() for h in self.ed_hosts.toPlainText().splitlines() if h.strip()],
        )
        return s.normalized()

    def apply_settings(self) -> None:
        try:
            s = self._collect_settings()
            if not s.direct_subnets:
                raise SettingsError("Список прямых диапазонов пуст")
        except SettingsError as exc:
            QMessageBox.critical(self, APP_TITLE, f"Проверьте настройки:\n{exc}")
            return
        s.save()
        self.settings = s
        self._run("применение настроек (нужен пароль)", lambda: client.call_apply(s))

    def restore_config(self) -> None:
        if QMessageBox.question(
            self, APP_TITLE, "Восстановить исходный конфиг zapret и убрать наш скрипт?"
        ) != QMessageBox.Yes:
            return
        self._run("откат конфигурации (нужен пароль)", lambda: client.call("restore"))


def _apply_palette(app: QApplication) -> None:
    pal = app.palette()
    pal.setColor(QPalette.Window, QColor("#0f172a"))
    pal.setColor(QPalette.WindowText, QColor("#e2e8f0"))
    pal.setColor(QPalette.Base, QColor("#0f172a"))
    pal.setColor(QPalette.AlternateBase, QColor("#14203a"))
    pal.setColor(QPalette.Text, QColor("#e2e8f0"))
    pal.setColor(QPalette.Button, QColor("#1e293b"))
    pal.setColor(QPalette.ButtonText, QColor("#e2e8f0"))
    pal.setColor(QPalette.Highlight, QColor("#d97706"))
    pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.ToolTipBase, QColor("#1e293b"))
    pal.setColor(QPalette.ToolTipText, QColor("#e2e8f0"))
    app.setPalette(pal)


def main() -> int:
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName(APP_NAME)
    _apply_palette(app)
    app.setStyleSheet(STYLESHEET)
    w = MainWindow()
    w.show()
    return app.exec()
