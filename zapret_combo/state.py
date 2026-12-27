"""Чтение состояния zapret без root-прав."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from .constants import (
    CUSTOM_SCRIPT_PATH,
    SERVICE_NAME,
    ZAPRET_CONFIG,
    ZAPRET_CONFIG_BACKUP,
    ZAPRET_HOME,
)


def _run(cmd: list[str], timeout: float = 5.0) -> tuple[int, str]:
    try:
        p = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout, check=False
        )
        return p.returncode, (p.stdout or "").strip()
    except Exception as exc:  # noqa: BLE001
        return 1, f"{type(exc).__name__}: {exc}"


def service_state() -> tuple[bool, bool]:
    """(active, enabled)."""
    rc_a, out_a = _run(["systemctl", "is-active", SERVICE_NAME])
    active = out_a.splitlines()[-1].strip() == "active" if out_a else rc_a == 0
    rc_e, out_e = _run(["systemctl", "is-enabled", SERVICE_NAME])
    enabled = out_e.splitlines()[-1].strip() == "enabled" if out_e else rc_e == 0
    return active, enabled


def nfqws_running() -> bool:
    try:
        for p in Path("/proc").iterdir():
            if not p.name.isdigit():
                continue
            try:
                cmd = (p / "cmdline").read_bytes().replace(b"\0", b" ").decode(
                    "utf-8", "replace"
                )
            except OSError:
                continue
            if "nfqws" in cmd and "--qnum" in cmd:
                return True
    except OSError:
        pass
    return False


POLKIT_AGENT_MARKERS = (
    "hyprpolkitagent",
    "polkit-gnome-authentication-agent",
    "polkit-kde-authentication-agent",
    "lxpolkit",
    "mate-polkit",
    "polkit-mate",
    "polkit-auth-agent",
)


def polkit_agent_running() -> bool:
    """Есть ли в сессии графический polkit-агент (иначе pkexec спросит /dev/tty)."""
    try:
        for p in Path("/proc").iterdir():
            if not p.name.isdigit():
                continue
            try:
                cmd = (p / "cmdline").read_bytes().replace(b"\0", b" ").decode(
                    "utf-8", "replace"
                )
            except OSError:
                continue
            for marker in POLKIT_AGENT_MARKERS:
                if marker in cmd:
                    return True
    except OSError:
        pass
    return False


def zapret_installed() -> bool:
    return ZAPRET_HOME.is_dir() and (ZAPRET_HOME / "init.d" / "sysv" / "zapret").is_file()


def custom_installed() -> bool:
    try:
        return CUSTOM_SCRIPT_PATH.is_file()
    except OSError:
        return False


def config_present() -> bool:
    return ZAPRET_CONFIG.is_file()


def has_backup() -> bool:
    return ZAPRET_CONFIG_BACKUP.is_file()


def collect() -> dict:
    active, enabled = service_state()
    return {
        "zapret_installed": zapret_installed(),
        "service_active": active,
        "service_enabled": enabled,
        "nfqws_running": nfqws_running(),
        "custom_installed": custom_installed(),
        "config_present": config_present(),
        "backup_present": has_backup(),
        "throne_tun": Path("/sys/class/net/throne-tun").exists(),
        "warp_active": Path("/sys/class/net/CloudflareWARP").exists(),
        "pkexec_available": bool(shutil.which("pkexec")),
        "polkit_agent": polkit_agent_running(),
        "sudo_available": bool(shutil.which("sudo")),
        "is_root": os.geteuid() == 0,
    }


def to_json(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False)
