"""Графический интерфейс zapret-combo (PySide6)."""
from __future__ import annotations

import sys
from typing import Any, Callable

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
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

BADGE_OK = "background-color:#166534; color:#dcfce7; padding:5px 12px; border-radius:7px; font-weight:600;"
BADGE_OFF = "background-color:#7f1d1d; color:#fee2e2; padding:5px 12px; border-radius:7px; font-weight:600;"
BADGE_WARN = "background-color:#78350f; color:#fef3c7; padding:5px 12px; border-radius:7px; font-weight:600;"
MUTED = "color:#9ca3af;"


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
        self.resize(900, 680)
        self.settings = Settings.load()
        self._worker: Worker | None = None
        self._test_worker: Worker | None = None
        self._tray: QSystemTrayIcon | None = None
        self._build_ui()
        self._setup_tray()
        self.refresh_status()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh_status)
        self._timer.start(4000)

    # ---------- UI ----------
    def _build_ui(self) -> None:
        root = QWidget(self)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(10)

        head = QHBoxLayout()
        title = QLabel(APP_TITLE)
        title.setStyleSheet("font-size:20px; font-weight:700;")
        head.addWidget(title)
        head.addStretch(1)
        self.status_badge = QLabel("…")
        self.status_badge.setStyleSheet(BADGE_WARN)
        head.addWidget(self.status_badge)
        lay.addLayout(head)

        self.state_details = QLabel("")
        self.state_details.setStyleSheet(MUTED)
        lay.addWidget(self.state_details)

        btns = QHBoxLayout()
        self.btn_toggle = QPushButton("Включить zapret")
        self.btn_toggle.setMinimumHeight(34)
        self.btn_toggle.clicked.connect(self.toggle_service)
        self.btn_apply = QPushButton("Применить настройки")
        self.btn_apply.setMinimumHeight(34)
        self.btn_apply.clicked.connect(self.apply_settings)
        self.btn_restore = QPushButton("Откатить")
        self.btn_restore.clicked.connect(self.restore_config)
        self.btn_refresh = QPushButton("Обновить")
        self.btn_refresh.clicked.connect(self.refresh_status)
        for b in (self.btn_toggle, self.btn_apply, self.btn_restore, self.btn_refresh):
            btns.addWidget(b)
        lay.addLayout(btns)

        tabs = QTabWidget()
        tabs.addTab(self._build_strategies_tab(), "Стратегии")
        tabs.addTab(self._build_settings_tab(), "Маршрутизация")
        tabs.addTab(self._build_log_tab(), "Журнал")
        lay.addWidget(tabs, 1)
        self.setCentralWidget(root)

    def _build_strategies_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)

        info = QLabel(
            "Проверка запускает каждую стратегию в изолированной таблице nftables "
            "(боевой конфиг не меняется) и смотрит, открывается ли TLS к тестовым хостам. "
            "Затем назначьте рабочие стратегии ролям и нажмите «Применить настройки»."
        )
        info.setWordWrap(True)
        info.setStyleSheet(MUTED)
        lay.addWidget(info)

        self.tbl = QTableWidget(0, 5)
        self.tbl.setHorizontalHeaderLabels(["Стратегия", "Аргументы", "Результат", "Успех", "Роль"])
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tbl.setEditTriggers(QAbstractItemView.NoEditTriggers)
        hh = self.tbl.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        lay.addWidget(self.tbl, 1)

        self.progress = QProgressBar()
        self.progress.setVisible(False)
        lay.addWidget(self.progress)

        row = QHBoxLayout()
        self.btn_test = QPushButton("Проверить все стратегии")
        self.btn_test.clicked.connect(self.test_strategies)
        self.btn_add = QPushButton("Добавить")
        self.btn_add.clicked.connect(self.add_strategy)
        self.btn_del = QPushButton("Удалить")
        self.btn_del.clicked.connect(self.remove_strategy)
        self.btn_reset = QPushButton("Сбросить список")
        self.btn_reset.clicked.connect(self.reset_strategies)
        for b in (self.btn_test, self.btn_add, self.btn_del, self.btn_reset):
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)

        roles_box = QGroupBox("Назначение ролей (какая стратегия применяется)")
        rl = QHBoxLayout(roles_box)
        self.role_boxes: dict[str, QComboBox] = {}
        for role in ROLES:
            col = QVBoxLayout()
            lbl = QLabel(ROLE_LABELS.get(role, role))
            lbl.setWordWrap(True)
            col.addWidget(lbl)
            cb = QComboBox()
            cb.setMinimumWidth(220)
            self.role_boxes[role] = cb
            col.addWidget(cb)
            rl.addLayout(col)
        lay.addWidget(roles_box)

        self._fill_table()
        return w

    def _build_settings_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)

        g0 = QGroupBox("Тестовые хосты для проверки стратегий (по одному на строку)")
        l0 = QVBoxLayout(g0)
        self.ed_hosts = QPlainTextEdit("\n".join(self.settings.test_hosts))
        self.ed_hosts.setMaximumHeight(80)
        l0.addWidget(self.ed_hosts)
        lay.addWidget(g0)

        g1 = QGroupBox("Прямые диапазоны IPv4 (в обход Throne, через zapret)")
        l1 = QVBoxLayout(g1)
        self.ed_subnets = QPlainTextEdit("\n".join(self.settings.direct_subnets))
        self.ed_subnets.setPlaceholderText("один CIDR на строку, например 142.250.0.0/15")
        l1.addWidget(self.ed_subnets)
        lay.addWidget(g1, 3)

        g2 = QGroupBox("Домены для альтернативной стратегии (роль «TLS 443 — для списка доменов»)")
        l2 = QVBoxLayout(g2)
        self.ed_domains = QPlainTextEdit("\n".join(self.settings.hostfakesplit_domains))
        self.ed_domains.setPlaceholderText("один домен на строку, например youtubei.googleapis.com")
        l2.addWidget(self.ed_domains)
        lay.addWidget(g2, 1)

        hint = QLabel(SETTINGS_HINT)
        hint.setWordWrap(True)
        hint.setStyleSheet(MUTED)
        lay.addWidget(hint)
        return w

    def _build_log_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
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
        self.tbl.setItem(r, 0, it_name)
        self.tbl.setItem(r, 1, QTableWidgetItem(args))
        self.tbl.setItem(r, 2, QTableWidgetItem("—"))
        self.tbl.setItem(r, 3, QTableWidgetItem("—"))

    def _refresh_roles(self) -> None:
        items = [
            (self.tbl.item(r, 0).data(Qt.UserRole), self.tbl.item(r, 0).text())
            for r in range(self.tbl.rowCount())
        ]
        for role, cb in self.role_boxes.items():
            cur = self.settings.roles.get(role)
            cb.clear()
            for sid, name in items:
                cb.addItem(name, sid)
            idx = cb.findData(cur)
            if idx >= 0:
                cb.setCurrentIndex(idx)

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
        for r in range(self.tbl.rowCount()):
            self.tbl.item(r, 2).setText("…")
            self.tbl.item(r, 3).setText("")
        self._append_log(f"— проверка {len(strategies)} стратегий на {len(hosts)} хостах…")

        w = Worker(lambda: client.call_test_strategies(strategies, hosts), self)
        w.done.connect(self._on_test_done)
        self._test_worker = w
        w.start()

        self._poll = QTimer(self)
        self._poll.timeout.connect(self._poll_progress)
        self._poll.start(700)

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
        detail = "; ".join(
            f"{p.get('host')}: {'ok' if p.get('ok') else p.get('err', 'fail')}" for p in probes
        )
        self.tbl.item(row, 2).setText(detail or res.get("error", "—"))
        it = self.tbl.item(row, 3)
        it.setText(f"{cnt}/{tot}")
        it.setForeground(QColor("#22c55e" if ok else "#ef4444"))

    def _on_test_done(self, res: dict) -> None:
        if getattr(self, "_poll", None) is not None:
            self._poll.stop()
        self.btn_test.setEnabled(True)
        self.progress.setVisible(False)
        self.progress.setFormat("%v/%m")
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
            # предложить назначить первую полностью рабочую стратегию ролям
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
            self.status_badge.setStyleSheet(BADGE_OK)
        else:
            self.status_badge.setText("zapret ВЫКЛЮЧЕН")
            self.status_badge.setStyleSheet(BADGE_OFF)
        if st.get("warp_active"):
            tunnel = "WARP"
        elif st.get("throne_tun"):
            tunnel = "Throne"
        else:
            tunnel = "нет"
        bits = [
            "автозапуск: " + ("да" if st.get("service_enabled") else "нет"),
            "nfqws: " + ("работает" if st.get("nfqws_running") else "нет"),
            "туннель: " + tunnel,
            "настройки: " + ("применены" if st.get("custom_installed") else "не применены"),
        ]
        self.state_details.setText("  •  ".join(bits))
        self.btn_toggle.setText("Выключить zapret" if active else "Включить zapret")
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


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName(APP_NAME)
    w = MainWindow()
    w.show()
    return app.exec()
