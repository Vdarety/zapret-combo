"""Точка входа CLI zapret-combo."""
from __future__ import annotations

import argparse
import json
import sys

from .constants import APP_TITLE, APP_VERSION
from . import client, state
from .settings import Settings


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="zapret-combo", description=f"{APP_TITLE} {APP_VERSION}")
    p.add_argument("--version", action="store_true", help="показать версию")
    sub = p.add_subparsers(dest="cmd")

    sub.add_parser("gui", help="запустить графический интерфейс (по умолчанию)")
    sub.add_parser("status", help="показать состояние zapret")
    sub.add_parser("apply", help="применить конфигурацию из настроек пользователя")
    sub.add_parser("restore", help="восстановить исходный конфиг zapret")
    for a in ("start", "stop", "restart", "enable", "disable"):
        sub.add_parser(a, help=f"systemctl {a} zapret")
    sub.add_parser("helper", help="внутренняя команда для root-helper")
    return p


def _print_status() -> int:
    print(json.dumps(state.collect(), ensure_ascii=False, indent=2))
    return 0


def _print_result(res: dict) -> int:
    if res.get("ok"):
        print("OK:", res.get("message", ""))
        return 0
    print("ОШИБКА:", res.get("message", ""), file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "helper":
        from . import helper
        return helper.main(argv[1:])

    parser = build_parser()
    ns = parser.parse_args(argv)
    if ns.version:
        print(f"{APP_TITLE} {APP_VERSION}")
        return 0

    cmd = ns.cmd or "gui"

    if cmd == "gui":
        from . import gui
        return gui.main()
    if cmd == "status":
        return _print_status()
    if cmd == "apply":
        s = Settings.load()
        return _print_result(client.call("apply", s))
    if cmd == "restore":
        return _print_result(client.call("restore"))
    if cmd in ("start", "stop", "restart", "enable", "disable"):
        return _print_result(client.call(cmd))
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
