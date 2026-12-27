"""Каталог стратегий nfqws и их роли."""
from __future__ import annotations

import re
from dataclasses import dataclass

ROLE_HTTP = "http"
ROLE_TLS = "tls"
ROLE_TLS_ALT = "tls_alt"
ROLES = (ROLE_HTTP, ROLE_TLS_ALT, ROLE_TLS)
ROLE_LABELS = {
    ROLE_HTTP: "HTTP (80)",
    ROLE_TLS_ALT: "TLS 443 — для списка доменов",
    ROLE_TLS: "TLS 443 — основная",
}

ARGS_RE = re.compile(r"^[A-Za-z0-9 _.,:=+/@-]+$")
FORBIDDEN_TOKENS = ("--qnum", "--user", "--daemon", "--pidfile", "--dpi-desync-fwmark", "--new")


@dataclass(frozen=True)
class StrategyDef:
    id: str
    name: str
    args: str


DEFAULT_STRATEGIES: tuple[StrategyDef, ...] = (
    StrategyDef(
        "http_fake_ms",
        "HTTP: fake,multisplit (method+2; md5sig)",
        "--filter-tcp=80 --dpi-desync=fake,multisplit --dpi-desync-split-pos=method+2 --dpi-desync-fooling=md5sig",
    ),
    StrategyDef(
        "tls_mdo_badseq",
        "TLS: fake,multidisorder (1,midsld; badseq+md5sig)",
        "--filter-tcp=443 --dpi-desync=fake,multidisorder --dpi-desync-split-pos=1,midsld --dpi-desync-fooling=badseq,md5sig",
    ),
    StrategyDef(
        "tls_mdo_md5",
        "TLS: fake,multidisorder (1,midsld; md5sig)",
        "--filter-tcp=443 --dpi-desync=fake,multidisorder --dpi-desync-split-pos=1,midsld --dpi-desync-fooling=md5sig",
    ),
    StrategyDef(
        "tls_ms_badseq",
        "TLS: fake,multisplit (1,midsld; badseq+md5sig)",
        "--filter-tcp=443 --dpi-desync=fake,multisplit --dpi-desync-split-pos=1,midsld --dpi-desync-fooling=badseq,md5sig",
    ),
    StrategyDef(
        "tls_ms_md5",
        "TLS: fake,multisplit (1,midsld; md5sig)",
        "--filter-tcp=443 --dpi-desync=fake,multisplit --dpi-desync-split-pos=1,midsld --dpi-desync-fooling=md5sig",
    ),
    StrategyDef(
        "tls_fakeddisorder",
        "TLS: fakeddisorder (1; md5sig)",
        "--filter-tcp=443 --dpi-desync=fakeddisorder --dpi-desync-split-pos=1 --dpi-desync-fooling=md5sig",
    ),
    StrategyDef(
        "tls_hostfakesplit",
        "TLS: hostfakesplit (1; md5sig)",
        "--filter-tcp=443 --dpi-desync=hostfakesplit --dpi-desync-split-pos=1 --dpi-desync-fooling=md5sig",
    ),
    StrategyDef(
        "tls_mdo_datanoack",
        "TLS: fake,multidisorder (1,midsld; datanoack)",
        "--filter-tcp=443 --dpi-desync=fake,multidisorder --dpi-desync-split-pos=1,midsld --dpi-desync-fooling=datanoack",
    ),
)

DEFAULT_ROLES: dict[str, str] = {
    ROLE_HTTP: "http_fake_ms",
    ROLE_TLS: "tls_mdo_badseq",
    ROLE_TLS_ALT: "tls_hostfakesplit",
}


def default_strategies_list() -> list[dict[str, str]]:
    return [{"id": s.id, "name": s.name, "args": s.args} for s in DEFAULT_STRATEGIES]


def validate_args(args: str) -> str:
    """Проверить аргументы одной стратегии (один профиль nfqws)."""
    a = " ".join(str(args).split())
    if not a.startswith("-"):
        raise ValueError("аргументы должны начинаться с --filter-tcp=... или --filter-udp=...")
    if not ARGS_RE.match(a):
        raise ValueError("недопустимые символы в аргументах")
    for bad in FORBIDDEN_TOKENS:
        if bad in a:
            raise ValueError(f"уберите {bad} из аргументов (задаётся автоматически)")
    return a
