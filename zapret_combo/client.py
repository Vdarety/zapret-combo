"""Клиент к root-helper: вызов через pkexec (или напрямую от root)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import Any

from .constants import HELPER_INSTALL_PATH, TEST_PROGRESS_FILE
from .settings import Settings


def _parse_helper_output(stdout: str, stderr: str, rc: int) -> dict[str, Any]:
    out = (stdout or "").strip()
    for line in reversed(out.splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            parsed = json.loads(line)
        except ValueError:
            continue
        if isinstance(parsed, dict) and "ok" in parsed:
            return parsed
    msg = (stderr or out or f"код {rc}").strip()
    low = msg.lower()
    if "error creating textual authentication agent" in low or "no authentication agent" in low:
        return {
            "ok": False,
            "message": "Не запущен графический polkit-агент: окно ввода пароля не может "
            "открыться. Запустите hyprpolkitagent (или polkit-gnome / "
            "polkit-kde-agent) и повторите.",
            "data": {},
        }
    if rc == 126 or "dismissed" in low or "not authorized" in low:
        return {"ok": False, "message": "Ввод пароля отменён.", "data": {}}
    if rc == 127 or "not found" in low:
        return {"ok": False, "message": f"pkexec не запустил helper: {msg[:300]}", "data": {}}
    return {"ok": False, "message": f"helper вернул неожиданный ответ: {msg[:400]}", "data": {}}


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
    return _parse_helper_output(p.stdout or "", p.stderr or "", p.returncode)


def _run_helper_direct(args: list[str], stdin_text: str) -> dict[str, Any]:
    """Прямой вызов helper-модуля (когда GUI уже запущен от root)."""
    from . import helper

    cmd = args[0] if args else "status"
    data = json.loads(stdin_text) if stdin_text.strip() else {}
    if cmd == "status":
        res = helper.action_status()
    elif cmd == "apply":
        res = helper.action_apply(data)
    elif cmd == "restore":
        res = helper.action_restore()
    elif cmd == "test-strategies":
        res = helper.action_test_strategies(data)
    elif cmd == "autotune":
        res = helper.action_autotune(data)
    elif cmd in ("start", "stop", "restart", "enable", "disable"):
        res = helper.action_service(cmd)
    else:
        res = helper.Result(False, f"неизвестная команда: {cmd}")
    return {"ok": res.ok, "message": res.message, "data": res.data}


def call(action: str, payload: dict[str, Any] | None = None, timeout: float = 120.0) -> dict[str, Any]:
    """Выполнить действие через привилегированный helper."""
    stdin_text = json.dumps(payload, ensure_ascii=False) if payload else ""
    args = [action]

    if os.geteuid() == 0:
        return _run_helper_direct(args, stdin_text)

    if os.path.isfile(str(HELPER_INSTALL_PATH)):
        return _run_helper_via_pkexec(args, stdin_text, timeout=timeout)

    # fallback для разработки: python3 -m zapret_combo.helper под pkexec
    pkg_parent = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cmd = ["pkexec", "env", f"PYTHONPATH={pkg_parent}", sys.executable, "-m",
           "zapret_combo.helper", *args]
    try:
        p = subprocess.run(cmd, input=stdin_text, capture_output=True, text=True,
                           timeout=timeout, check=False)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "message": f"{type(exc).__name__}: {exc}", "data": {}}
    return _parse_helper_output(p.stdout or "", p.stderr or "", p.returncode)


def call_apply(settings: Settings) -> dict[str, Any]:
    return call("apply", settings.normalized().to_dict())


def call_test_strategies(
    strategies: list[dict[str, str]], hosts: list[str], timeout: float = 3.0
) -> dict[str, Any]:
    payload = {"strategies": strategies, "hosts": hosts, "timeout": timeout}
    # проверка длится долго: таймаут щедрый
    return call("test-strategies", payload, timeout=max(120.0, 30.0 * len(strategies)))


def call_autotune(settings: Settings) -> dict[str, Any]:
    return call("autotune", settings.normalized().to_dict(), timeout=900.0)


def read_progress() -> dict[str, Any]:
    """Прочитать файл прогресса проверки (пишет helper)."""
    try:
        raw = TEST_PROGRESS_FILE.read_text(encoding="utf-8")
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}
