"""Графический интерфейс zapret-combo (PySide6)."""
from __future__ import annotations

import sys
from typing import Any, Callable

from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSystemTrayIcon,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import client, state
from .constants import APP_NAME, APP_TITLE, APP_VERSION, SETTINGS_HINT
from .settings import Settings, SettingsError

STATUS_OK = "background-color:#1b5e20; color:white; padding:4px 10px; border-radius:6px;"
STATUS_OFF = "background-color:#7f1d1d; color:white; padding:4px 10px; border-radius:6px;"
STATUS_UNKNOWN = "background-color:#44403c; color:white; padding:4px 10px; border-radius:6px;"


class Worker(QThread):
    done = Signal(dict)

    def __init__(self, fn: Callable[[], dict], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:  # noqa: D401
        try:
            res = self._fn()
        except Exception as exc:  # noqa: BLE001
            res = {"ok": False, "message": f"{type(exc).__name__}: {exc}", "data": {}}
        self.done.emit(res)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"{APP_TITLE} {APP_VERSION}")
        self.resize(760, 560)
        self.settings = Settings.load()
        self._worker: Worker | None = None
        self._tray: QSystemTrayIcon | None = None
        self._build_ui()
        self._setup_tray()
        self.refresh_status()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh_status)
        self._timer.start(5000)

    # ---------- UI ----------
    def _build_ui(self) -> None:
        root = QWidget(self)
        lay = QVBoxLayout(root)

        top = QHBoxLayout()
        self.status_label = QLabel("Проверка состояния…")
        self.status_label.setStyleSheet(STATUS_UNKNOWN)
        top.addWidget(self.status_label)
        top.addStretch(1)
        self.state_details = QLabel("")
        top.addWidget(self.state_details)
        lay.addLayout(top)

        btns = QHBoxLayout()
        self.btn_toggle = QPushButton("Включить zapret")
        self.btn_toggle.clicked.connect(self.toggle_service)
        self.btn_apply = QPushButton("Применить настройки")
        self.btn_apply.clicked.connect(self.apply_settings)
        self.btn_restore = QPushButton("Откатить")
        self.btn_restore.clicked.connect(self.restore_config)
        self.btn_refresh = QPushButton("Обновить")
        self.btn_refresh.clicked.connect(self.refresh_status)
        for b in (self.btn_toggle, self.btn_apply, self.btn_restore, self.btn_refresh):
            btns.addWidget(b)
        lay.addLayout(btns)

        tabs = QTabWidget()
        tabs.addTab(self._build_settings_tab(), "Настройки")
        tabs.addTab(self._build_log_tab(), "Журнал")
        lay.addWidget(tabs, 1)
        self.setCentralWidget(root)

    def _build_settings_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        g1 = QGroupBox("Прямые диапазоны IPv4 (в обход Throne, через zapret)")
        l1 = QVBoxLayout(g1)
        self.ed_subnets = QPlainTextEdit("\n".join(self.settings.direct_subnets))
        self.ed_subnets.setPlaceholderText("один CIDR на строку, например 142.250.0.0/15")
        l1.addWidget(self.ed_subnets)
        lay.addWidget(g1, 3)

        g2 = QGroupBox("Домены для альтернативной стратегии (hostfakesplit)")
        l2 = QVBoxLayout(g2)
        self.ed_domains = QPlainTextEdit("\n".join(self.settings.hostfakesplit_domains))
        self.ed_domains.setPlaceholderText("один домен на строку, например youtubei.googleapis.com")
        l2.addWidget(self.ed_domains)
        lay.addWidget(g2, 1)

        hint = QLabel(SETTINGS_HINT)
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#a8a29e;")
        lay.addWidget(hint)
        return w

    def _build_log_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        lay.addWidget(self.log)
        return w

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
        act_apply = QAction("Применить настройки", self)
        act_apply.triggered.connect(self.apply_settings)
        act_quit = QAction("Выход", self)
        act_quit.triggered.connect(QApplication.quit)
        for a in (act_show, act_toggle, act_apply):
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
            self._append_log(f"{label}: уже выполняется другое действие, подождите…")
            return
        self._append_log(f"— {label}…")
        w = Worker(fn, self)
        w.done.connect(lambda res, lbl=label: self._on_result(lbl, res))
        self._worker = w
        w.start()

    def _on_result(self, label: str, res: dict[str, Any]) -> None:
        ok = bool(res.get("ok"))
        msg = res.get("message") or ""
        self._append_log(f"{'OK' if ok else 'ОШИБКА'}: {label}: {msg}")
        if not ok:
            QMessageBox.warning(self, APP_TITLE, f"{label}:\n{msg}")
        self.refresh_status()

    # ---------- actions ----------
    def refresh_status(self) -> None:
        st = state.collect()
        active = bool(st.get("service_active"))
        enabled = bool(st.get("service_enabled"))
        nfq = bool(st.get("nfqws_running"))
        if active:
            self.status_label.setText("zapret ВКЛЮЧЁН")
            self.status_label.setStyleSheet(STATUS_OK)
        else:
            self.status_label.setText("zapret ВЫКЛЮЧЕН")
            self.status_label.setStyleSheet(STATUS_OFF)
        bits = [
            "автозапуск: " + ("да" if enabled else "нет"),
            "nfqws: " + ("работает" if nfq else "нет"),
            "zapret установлен: " + ("да" if st.get("zapret_installed") else "нет"),
            "настройки: " + ("применены" if st.get("custom_installed") else "не применены"),
        ]
        self.state_details.setText(" | ".join(bits))
        self.btn_toggle.setText("Выключить zapret" if active else "Включить zapret")
        if self._tray is not None:
            self._tray.setToolTip(f"{APP_TITLE}: {'ВКЛ' if active else 'выкл'}")

    def toggle_service(self) -> None:
        st = state.collect()
        action = "stop" if st.get("service_active") else "start"
        self._run(f"systemctl {action} zapret", lambda a=action: client.call(a))

    def apply_settings(self) -> None:
        try:
            s = Settings(
                direct_subnets=self.ed_subnets.toPlainText().splitlines(),
                hostfakesplit_domains=self.ed_domains.toPlainText().splitlines(),
            ).normalized()
            if not s.direct_subnets:
                raise SettingsError("Список прямых диапазонов пуст")
        except SettingsError as exc:
            QMessageBox.critical(self, APP_TITLE, f"Проверьте настройки:\n{exc}")
            return
        s.save()
        self.settings = s
        self._run("применение настроек (нужен пароль)", lambda: client.call("apply", s))

    def restore_config(self) -> None:
        if QMessageBox.question(self, APP_TITLE, "Восстановить исходный конфиг zapret и убрать наш скрипт?") != QMessageBox.Yes:
            return
        self._run("откат конфигурации (нужен пароль)", lambda: client.call("restore"))


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName(APP_NAME)
    w = MainWindow()
    w.show()
    return app.exec()
