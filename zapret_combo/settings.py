"""Пользовательские настройки zapret-combo."""
from __future__ import annotations

import ipaddress
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .constants import (
    DEFAULT_DIRECT_SUBNETS,
    DEFAULT_HOSTFAKESPLIT_DOMAINS,
    DEFAULT_TEST_HOSTS,
    USER_SETTINGS_FILE,
)
from .strategies import (
    DEFAULT_ROLES,
    ROLES,
    ROLE_HTTP,
    ROLE_UDP,
    default_strategies_list,
    validate_args,
)

HOSTNAME_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9._-]{0,252}[A-Za-z0-9])?$")
STRATEGY_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


class SettingsError(ValueError):
    """Некорректные значения настроек."""


def _coerce_list(value: Any) -> list[str] | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value.replace(",", " ").split()
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value]
    raise SettingsError("Ожидался список значений")


def validate_subnets(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for raw in values:
        s = str(raw).strip()
        if not s or s.startswith("#"):
            continue
        try:
            net = ipaddress.ip_network(s, strict=False)
        except ValueError as exc:
            raise SettingsError(f"Некорректный диапазон: {s!r}") from exc
        if net.version != 4:
            raise SettingsError(f"Поддерживаются только IPv4-диапазоны: {s}")
        text = str(net)
        if text not in seen:
            seen.add(text)
            result.append(text)
    return result


def validate_domains(values: list[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for raw in values:
        s = str(raw).strip().lower().lstrip(".").rstrip(".")
        if not s:
            continue
        if not HOSTNAME_RE.match(s):
            raise SettingsError(f"Некорректный домен: {raw!r}")
        if s not in seen:
            seen.add(s)
            result.append(s)
    return result


def _normalize_strategies(items: Any) -> list[dict[str, str]]:
    result: list[dict[str, str]] = []
    seen: set[str] = set()
    if not isinstance(items, (list, tuple)):
        items = []
    for i, raw in enumerate(items):
        if isinstance(raw, str):
            raw = {"args": raw}
        if not isinstance(raw, dict):
            continue
        args = str(raw.get("args") or "").strip()
        if not args:
            continue
        sid = str(raw.get("id") or "").strip()
        if not STRATEGY_ID_RE.match(sid) or sid in seen:
            sid = f"s{i}"
            while sid in seen:
                sid += "x"
        name = str(raw.get("name") or "").strip() or args[:48]
        try:
            args = validate_args(args)
        except ValueError as exc:
            raise SettingsError(f"стратегия {name!r}: {exc}") from exc
        seen.add(sid)
        result.append({"id": sid, "name": name[:80], "args": args})
    if not result:
        result = default_strategies_list()
    return result


def _merge_strategies(items: Any) -> list[dict[str, str]]:
    """Настройки пользователя + недостающие стратегии из каталога по умолчанию."""
    given = _normalize_strategies(items) if items else []
    known = {s["id"] for s in given}
    merged = list(given)
    for d in default_strategies_list():
        if d["id"] not in known:
            merged.append(d)
    return merged


def _normalize_roles(roles: Any, strategies: list[dict[str, str]]) -> dict[str, str]:
    ids = {s["id"] for s in strategies}
    roles = roles if isinstance(roles, dict) else {}
    out: dict[str, str] = {}
    for role in ROLES:
        want = "--filter-tcp=80" if role == ROLE_HTTP else (
            "--filter-udp=" if role == ROLE_UDP else "--filter-tcp=443"
        )
        v = str(roles.get(role) or "")
        if v in ids and any(s["id"] == v and want in s["args"] for s in strategies):
            out[role] = v
            continue
        d = DEFAULT_ROLES.get(role, "")
        if d in ids:
            out[role] = d
            continue
        pick = next((s["id"] for s in strategies if want in s["args"]), None)
        out[role] = pick or strategies[0]["id"]
    return out


def _normalize_test_hosts(values: Any) -> list[str]:
    hosts = validate_domains([str(v) for v in (values or [])])
    return hosts or list(DEFAULT_TEST_HOSTS)


@dataclass
class Settings:
    direct_subnets: list[str] = field(default_factory=lambda: list(DEFAULT_DIRECT_SUBNETS))
    hostfakesplit_domains: list[str] = field(
        default_factory=lambda: list(DEFAULT_HOSTFAKESPLIT_DOMAINS)
    )
    strategies: list[dict[str, str]] = field(default_factory=default_strategies_list)
    roles: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_ROLES))
    test_hosts: list[str] = field(default_factory=lambda: list(DEFAULT_TEST_HOSTS))

    def normalized(self) -> "Settings":
        strategies = _normalize_strategies(self.strategies)
        return Settings(
            direct_subnets=validate_subnets(self.direct_subnets),
            hostfakesplit_domains=validate_domains(self.hostfakesplit_domains),
            strategies=strategies,
            roles=_normalize_roles(self.roles, strategies),
            test_hosts=_normalize_test_hosts(self.test_hosts),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "direct_subnets": list(self.direct_subnets),
            "hostfakesplit_domains": list(self.hostfakesplit_domains),
            "strategies": [dict(s) for s in self.strategies],
            "roles": dict(self.roles),
            "test_hosts": list(self.test_hosts),
        }

    @classmethod
    def from_dict(cls, data: Any) -> "Settings":
        data = data if isinstance(data, dict) else {}
        subnets = _coerce_list(data.get("direct_subnets"))
        domains = _coerce_list(data.get("hostfakesplit_domains"))
        return cls(
            direct_subnets=list(DEFAULT_DIRECT_SUBNETS) if subnets is None else subnets,
            hostfakesplit_domains=list(DEFAULT_HOSTFAKESPLIT_DOMAINS)
            if domains is None
            else domains,
            strategies=_merge_strategies(data.get("strategies")),
            roles=data.get("roles") if isinstance(data.get("roles"), dict) else dict(DEFAULT_ROLES),
            test_hosts=data.get("test_hosts") or list(DEFAULT_TEST_HOSTS),
        )

    @classmethod
    def load(cls, path: Path | None = None) -> "Settings":
        path = path or USER_SETTINGS_FILE
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return cls()
        try:
            return cls.from_dict(raw).normalized()
        except SettingsError:
            return cls()

    def save(self, path: Path | None = None) -> None:
        path = path or USER_SETTINGS_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(
            json.dumps(self.normalized().to_dict(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        tmp.replace(path)
        if os.geteuid() == 0:
            try:
                import pwd
                st = path.parent.stat()
                os.chown(path, st.st_uid, st.st_gid)
            except OSError:
                pass
