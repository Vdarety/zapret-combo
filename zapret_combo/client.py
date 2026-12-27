"""Клиент к root-helper: вызов через pkexec (или напрямую от root)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import Any

from .constants import HELPER_INSTALL_PATH
from .settings import Settings


def _run_helper_via_pkexec(args: list[str], stdin_text: str, timeout: float = 90.0) -> dict[str, Any]:
    cmd = ["pkexec", str(HELPER_INSTALL_PATH), *args]
    try:
        p = subprocess.run(
            cmd, input=stdin_text, capture_output=True, text=True, timeout=timeout, check=False
        )
    except FileNotFoundError:
        return {"ok": False, "message": "pkexec не найден (установите polkit)", "data": {}}
    except subprocess.TimeoutExpired:
        return {"ok": False, "message": "истёк таймаут ожидания helper", "data": {}}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "message": f"{type(exc).__name__}: {exc}", "data": {}}

    out = (p.stdout or "").strip()
    for line in reversed(out.splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            parsed = json.loads(line)
            if isinstance(parsed, dict) and "ok" in parsed:
                return parsed
        except ValueError:
            continue
    msg = (p.stderr or out or f"код {p.returncode}").strip()
    return {"ok": False, "message": f"helper вернул неожиданный ответ: {msg[:400]}", "data": {}}


def _run_helper_direct(args: list[str], stdin_text: str) -> dict[str, Any]:
    """Прямой вызов helper-модуля (когда GUI уже запущен от root)."""
    from . import helper  # локальный импорт, чтобы не тянуть всё без нужды

    in_backup = sys.stdin
    try:
        sys.stdin = type("S", (), {"read": staticmethod(lambda: stdin_text)})()  # type: ignore[assignment]
        cmd = args[0] if args else "status"
        if cmd == "status":
            res = helper.action_status()
        elif cmd == "apply":
            res = helper.action_apply(json.loads(stdin_text) if stdin_text.strip() else {})
        elif cmd == "restore":
            res = helper.action_restore()
        elif cmd in ("start", "stop", "restart", "enable", "disable"):
            res = helper.action_service(cmd)
        else:
            res = helper.Result(False, f"неизвестная команда: {cmd}")
        return {"ok": res.ok, "message": res.message, "data": res.data}
    finally:
        sys.stdin = in_backup


def call(action: str, settings: Settings | None = None) -> dict[str, Any]:
    """Выполнить действие через привилегированный helper."""
    stdin_text = ""
    if settings is not None:
        stdin_text = json.dumps(settings.normalized().to_dict(), ensure_ascii=False)
    args = [action]

    if os.geteuid() == 0:
        return _run_helper_direct(args, stdin_text)

    helper_path = str(HELPER_INSTALL_PATH)
    if os.path.isfile(helper_path):
        return _run_helper_via_pkexec(args, stdin_text)

    # fallback для разработки: python3 -m zapret_combo.helper под pkexec
    pkg_parent = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cmd = ["pkexec", "env", f"PYTHONPATH={pkg_parent}", sys.executable, "-m", "zapret_combo.helper", *args]
    try:
        p = subprocess.run(cmd, input=stdin_text, capture_output=True, text=True, timeout=90.0, check=False)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "message": f"{type(exc).__name__}: {exc}", "data": {}}
    out = (p.stdout or "").strip()
    for line in reversed(out.splitlines()):
        try:
            parsed = json.loads(line)
            if isinstance(parsed, dict) and "ok" in parsed:
                return parsed
        except ValueError:
            continue
    return {"ok": False, "message": (p.stderr or out or f"код {p.returncode}")[:400], "data": {}}
