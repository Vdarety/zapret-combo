"""Пользовательские настройки zapret-combo."""
from __future__ import annotations

import ipaddress
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .constants import (
    DEFAULT_DIRECT_SUBNETS,
    DEFAULT_HOSTFAKESPLIT_DOMAINS,
    USER_SETTINGS_FILE,
)

HOSTNAME_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9._-]{0,252}[A-Za-z0-9])?$")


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


@dataclass
class Settings:
    direct_subnets: list[str] = field(default_factory=lambda: list(DEFAULT_DIRECT_SUBNETS))
    hostfakesplit_domains: list[str] = field(
        default_factory=lambda: list(DEFAULT_HOSTFAKESPLIT_DOMAINS)
    )

    def normalized(self) -> "Settings":
        return Settings(
            direct_subnets=validate_subnets(self.direct_subnets),
            hostfakesplit_domains=validate_domains(self.hostfakesplit_domains),
        )

    def to_dict(self) -> dict[str, list[str]]:
        return {
            "direct_subnets": list(self.direct_subnets),
            "hostfakesplit_domains": list(self.hostfakesplit_domains),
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
