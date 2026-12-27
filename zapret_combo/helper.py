"""Привилегированный helper zapret-combo (запускается от root).

Выполняет изменения реальной системы: резервная копия конфига zapret,
запись сгенерированного конфига и custom.d-скрипта, управление службой
zapret, откат. Всегда печатает в stdout одну строку JSON-результата.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .constants import (
    BACKUP_DIR,
    CUSTOM_SCRIPT_PATH,
    LEGACY_SCRIPT_NAMES,
    SERVICE_NAME,
    STATE_DIR,
    ZAPRET_CONFIG,
    ZAPRET_CONFIG_BACKUP,
    ZAPRET_CUSTOM_DIR,
)
from . import state as state_mod
from .settings import Settings, SettingsError
from .zapret_files import patch_config, render_custom_script


def _run(cmd: list[str], timeout: float = 30.0) -> tuple[int, str]:
    try:
        p = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout, check=False
        )
        out = (p.stdout or "") + (p.stderr or "")
        return p.returncode, out.strip()
    except Exception as exc:  # noqa: BLE001
        return 1, f"{type(exc).__name__}: {exc}"


def _require_root() -> None:
    if os.geteuid() != 0:
        raise PermissionError("helper должен запускаться от root")


@dataclass
class Result:
    ok: bool
    message: str = ""
    data: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps(
            {"ok": self.ok, "message": self.message, "data": self.data},
            ensure_ascii=False,
        )


def _ensure_backup() -> None:
    """Один раз сохранить оригинальный конфиг zapret."""
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    orig_dir_copy = BACKUP_DIR / "zapret.config.orig"
    if ZAPRET_CONFIG.is_file() and not ZAPRET_CONFIG_BACKUP.is_file():
        shutil.copy2(ZAPRET_CONFIG, ZAPRET_CONFIG_BACKUP)
    if ZAPRET_CONFIG_BACKUP.is_file() and not orig_dir_copy.is_file():
        shutil.copy2(ZAPRET_CONFIG_BACKUP, orig_dir_copy)


def _move_legacy_scripts() -> list[str]:
    """Убрать старые скрипты из custom.d (zapret выполняет ВСЕ файлы каталога)."""
    moved: list[str] = []
    if not ZAPRET_CUSTOM_DIR.is_dir():
        return moved
    dst_dir = BACKUP_DIR / "custom.d-legacy"
    for name in LEGACY_SCRIPT_NAMES:
        p = ZAPRET_CUSTOM_DIR / name
        if p.exists():
            dst_dir.mkdir(parents=True, exist_ok=True)
            dst = dst_dir / name
            if dst.exists():
                dst.unlink()
            shutil.move(str(p), str(dst))
            moved.append(name)
    return moved


def _atomic_write(path: Path, text: str, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.chmod(tmp, mode)
    tmp.replace(path)


def _service(action: str) -> tuple[bool, str]:
    rc, out = _run(["systemctl", action, SERVICE_NAME], timeout=60.0)
    return rc == 0, out


def _service_restart() -> tuple[bool, str]:
    ok1, out1 = _service("restart")
    if not ok1:
        # fallback: daemon-reload и ещё одна попытка
        _run(["systemctl", "daemon-reload"])
        ok1, out1b = _service("restart")
        out1 = out1 + " | " + out1b
    return ok1, out1


def action_apply(settings_data: dict[str, Any]) -> Result:
    _require_root()
    if not ZAPRET_CONFIG.is_file():
        return Result(False, f"не найден {ZAPRET_CONFIG} (установлен ли zapret?)")
    try:
        settings = Settings.from_dict(settings_data).normalized()
    except SettingsError as exc:
        return Result(False, f"некорректные настройки: {exc}")

    _ensure_backup()
    moved_legacy = _move_legacy_scripts()

    # backups текущего конфига перед изменением (ротация: last)
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copy2(ZAPRET_CONFIG, BACKUP_DIR / "zapret.config.last")
    except OSError:
        pass

    try:
        original = ZAPRET_CONFIG.read_text(encoding="utf-8")
        patched = patch_config(original, settings)
        _atomic_write(ZAPRET_CONFIG, patched, 0o644)

        ZAPRET_CUSTOM_DIR.mkdir(parents=True, exist_ok=True)
        script = render_custom_script(settings)
        _atomic_write(CUSTOM_SCRIPT_PATH, script, 0o644)

        # сохранить копию настроек рядом с бэкапами (для прозрачности)
        _atomic_write(
            BACKUP_DIR / "settings.applied.json",
            json.dumps(settings.to_dict(), ensure_ascii=False, indent=2) + "\n",
        )
    except Exception as exc:  # noqa: BLE001
        return Result(False, f"ошибка записи: {type(exc).__name__}: {exc}")

    ok, out = _service_restart()
    data = {
        "legacy_moved": moved_legacy,
        "service_ok": ok,
        "service_output": out[-2000:],
    }
    if not ok:
        return Result(False, f"конфиг применён, но сервис не перезапустился: {out[:500]}", data)
    return Result(True, "Конфигурация применена, zapret перезапущен", data)


def action_restore() -> Result:
    _require_root()
    if CUSTOM_SCRIPT_PATH.exists():
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copy2(CUSTOM_SCRIPT_PATH, BACKUP_DIR / "50-zapret-combo.removed")
        CUSTOM_SCRIPT_PATH.unlink()
    restored = False
    for candidate in (ZAPRET_CONFIG_BACKUP, BACKUP_DIR / "zapret.config.orig"):
        if candidate.is_file():
            shutil.copy2(candidate, ZAPRET_CONFIG)
            restored = True
            break
    ok, out = _service_restart()
    data = {"config_restored": restored, "service_ok": ok, "service_output": out[-2000:]}
    if not restored:
        return Result(False, "резервная копия конфига не найдена; custom-скрипт убран", data)
    return Result(True, "Исходный конфиг восстановлен, zapret перезапущен", data)


def action_service(action: str) -> Result:
    _require_root()
    if action not in ("start", "stop", "restart", "enable", "disable"):
        return Result(False, f"неизвестное действие: {action}")
    ok, out = _run(["systemctl", action, SERVICE_NAME], timeout=60.0)
    data = {"action": action, "output": out[-2000:]}
    if not ok:
        return Result(False, f"systemctl {action} {SERVICE_NAME}: {out[:500]}", data)
    return Result(True, f"systemctl {action} {SERVICE_NAME}: ok", data)


def action_status() -> Result:
    data = state_mod.collect()
    return Result(True, "", data)


def _read_stdin_json() -> dict[str, Any]:
    raw = sys.stdin.read()
    if not raw.strip():
        return {}
    try:
        v = json.loads(raw)
        return v if isinstance(v, dict) else {}
    except ValueError:
        return {}


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print(Result(False, "usage: helper.py <status|apply|restore|start|stop|restart|enable|disable>").to_json())
        return 2
    cmd = argv[0]
    try:
        if cmd == "status":
            res = action_status()
        elif cmd == "apply":
            res = action_apply(_read_stdin_json())
        elif cmd == "restore":
            res = action_restore()
        elif cmd in ("start", "stop", "restart", "enable", "disable"):
            res = action_service(cmd)
        else:
            res = Result(False, f"неизвестная команда: {cmd}")
    except PermissionError as exc:
        res = Result(False, str(exc))
    except Exception as exc:  # noqa: BLE001
        res = Result(False, f"{type(exc).__name__}: {exc}")
    print(res.to_json())
    return 0 if res.ok else 1


if __name__ == "__main__":
    sys.exit(main())
