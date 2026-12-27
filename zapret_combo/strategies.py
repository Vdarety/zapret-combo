"""Каталог стратегий nfqws и их роли."""
from __future__ import annotations

import re
from dataclasses import dataclass

ROLE_HTTP = "http"
ROLE_TLS = "tls"
ROLE_TLS_ALT = "tls_alt"
ROLE_UDP = "udp"
ROLES = (ROLE_HTTP, ROLE_TLS_ALT, ROLE_TLS, ROLE_UDP)
ROLE_LABELS = {
    ROLE_HTTP: "HTTP (80)",
    ROLE_TLS_ALT: "TLS 443 — список доменов",
    ROLE_TLS: "TLS 443 — основная",
    ROLE_UDP: "UDP (QUIC/Discord)",
}

ARGS_RE = re.compile(r"^[A-Za-z0-9 _.,:=+/@*-]+$")
FORBIDDEN_TOKENS = ("--qnum", "--user", "--daemon", "--pidfile", "--dpi-desync-fwmark", "--new")

FAKE_DIR = "/opt/zapret/files/fake"


@dataclass(frozen=True)
class StrategyDef:
    id: str
    name: str
    args: str


DEFAULT_STRATEGIES: tuple[StrategyDef, ...] = (
    StrategyDef(
        "tls_hostfakesplit",
        "TLS hostfakesplit (1; md5sig)",
        "--filter-tcp=443 --dpi-desync=hostfakesplit --dpi-desync-split-pos=1 --dpi-desync-fooling=md5sig",
    ),
    StrategyDef(
        "tls_hfs_alt1",
        "TLS hostfakesplit altorder=1 (1; md5sig)",
        "--filter-tcp=443 --dpi-desync=hostfakesplit --dpi-desync-split-pos=1 --dpi-desync-hostfakesplit-mod=altorder=1 --dpi-desync-fooling=md5sig",
    ),
    StrategyDef(
        "tls_hfs_mid",
        "TLS hostfakesplit midhost=midsld (1; md5sig)",
        "--filter-tcp=443 --dpi-desync=hostfakesplit --dpi-desync-split-pos=1 --dpi-desync-hostfakesplit-midhost=midsld --dpi-desync-fooling=md5sig",
    ),
    StrategyDef(
        "tls_hfs_alt1_mid",
        "TLS hostfakesplit altorder=1 midhost=midsld (1; md5sig)",
        "--filter-tcp=443 --dpi-desync=hostfakesplit --dpi-desync-split-pos=1 --dpi-desync-hostfakesplit-midhost=midsld --dpi-desync-hostfakesplit-mod=altorder=1 --dpi-desync-fooling=md5sig",
    ),
    StrategyDef(
        "tls_hfs_badseq",
        "TLS hostfakesplit (1; badseq+md5sig)",
        "--filter-tcp=443 --dpi-desync=hostfakesplit --dpi-desync-split-pos=1 --dpi-desync-fooling=badseq,md5sig",
    ),
    StrategyDef(
        "tls_mdo_badseq",
        "TLS fake+multidisorder (1,midsld; badseq+md5sig)",
        "--filter-tcp=443 --dpi-desync=fake,multidisorder --dpi-desync-split-pos=1,midsld --dpi-desync-fooling=badseq,md5sig",
    ),
    StrategyDef(
        "tls_mdo_md5",
        "TLS fake+multidisorder (1,midsld; md5sig)",
        "--filter-tcp=443 --dpi-desync=fake,multidisorder --dpi-desync-split-pos=1,midsld --dpi-desync-fooling=md5sig",
    ),
    StrategyDef(
        "tls_mdo_ts",
        "TLS fake+multidisorder (1,midsld; ts+md5sig)",
        "--filter-tcp=443 --dpi-desync=fake,multidisorder --dpi-desync-split-pos=1,midsld --dpi-desync-fooling=ts,md5sig",
    ),
    StrategyDef(
        "tls_mdo_datanoack",
        "TLS fake+multidisorder (1,midsld; datanoack)",
        "--filter-tcp=443 --dpi-desync=fake,multidisorder --dpi-desync-split-pos=1,midsld --dpi-desync-fooling=datanoack",
    ),
    StrategyDef(
        "tls_mdo_ttl",
        "TLS fake+multidisorder ttl (1,midsld; ttl=4)",
        "--filter-tcp=443 --dpi-desync=fake,multidisorder --dpi-desync-split-pos=1,midsld --dpi-desync-fooling=none --dpi-desync-ttl=4",
    ),
    StrategyDef(
        "tls_mdo_autottl",
        "TLS fake+multidisorder autottl (1,midsld)",
        "--filter-tcp=443 --dpi-desync=fake,multidisorder --dpi-desync-split-pos=1,midsld --dpi-desync-fooling=none --dpi-desync-autottl=2:3-20",
    ),
    StrategyDef(
        "tls_ms_badseq",
        "TLS fake+multisplit (1,midsld; badseq+md5sig)",
        "--filter-tcp=443 --dpi-desync=fake,multisplit --dpi-desync-split-pos=1,midsld --dpi-desync-fooling=badseq,md5sig",
    ),
    StrategyDef(
        "tls_ms_md5",
        "TLS fake+multisplit (1,midsld; md5sig)",
        "--filter-tcp=443 --dpi-desync=fake,multisplit --dpi-desync-split-pos=1,midsld --dpi-desync-fooling=md5sig",
    ),
    StrategyDef(
        "tls_ms_split2",
        "TLS fake+multisplit (1,2,sniext+1; md5sig)",
        "--filter-tcp=443 --dpi-desync=fake,multisplit --dpi-desync-split-pos=1,2,sniext+1 --dpi-desync-fooling=md5sig",
    ),
    StrategyDef(
        "tls_fakeddisorder",
        "TLS fakeddisorder (1; md5sig)",
        "--filter-tcp=443 --dpi-desync=fakeddisorder --dpi-desync-split-pos=1 --dpi-desync-fooling=md5sig",
    ),
    StrategyDef(
        "tls_fakeddisorder_12",
        "TLS fakeddisorder (1,2; badseq+md5sig)",
        "--filter-tcp=443 --dpi-desync=fakeddisorder --dpi-desync-split-pos=1,2 --dpi-desync-fooling=badseq,md5sig",
    ),
    StrategyDef(
        "tls_fakedsplit",
        "TLS fakedsplit (1; md5sig)",
        "--filter-tcp=443 --dpi-desync=fakedsplit --dpi-desync-split-pos=1 --dpi-desync-fooling=md5sig",
    ),
    StrategyDef(
        "tls_kyber_pad",
        "TLS fake+multidisorder + fake-tls-mod padencap",
        "--filter-tcp=443 --dpi-desync=fake,multidisorder --dpi-desync-split-pos=1,midsld --dpi-desync-fooling=badseq,md5sig --dpi-desync-fake-tls-mod=padencap",
    ),
    StrategyDef(
        "tls_syndata",
        "TLS fake+syndata (2; md5sig)",
        "--filter-tcp=443 --dpi-desync=fake,syndata --dpi-desync-split-pos=2 --dpi-desync-fooling=md5sig",
    ),
    StrategyDef(
        "http_fake_ms",
        "HTTP fake+multisplit (method+2; md5sig)",
        "--filter-tcp=80 --dpi-desync=fake,multisplit --dpi-desync-split-pos=method+2 --dpi-desync-fooling=md5sig",
    ),
    StrategyDef(
        "http_mdo",
        "HTTP multidisorder (method+2; md5sig)",
        "--filter-tcp=80 --dpi-desync=multidisorder --dpi-desync-split-pos=method+2 --dpi-desync-fooling=md5sig",
    ),
    StrategyDef(
        "http_ms_ed",
        "HTTP fake+multisplit (method+2,host+1; md5sig)",
        "--filter-tcp=80 --dpi-desync=fake,multisplit --dpi-desync-split-pos=method+2,host+1 --dpi-desync-fooling=md5sig",
    ),
    StrategyDef(
        "udp_quic",
        "UDP/443 QUIC fake (repeats=6)",
        "--filter-udp=443 --dpi-desync=fake --dpi-desync-repeats=6",
    ),
    StrategyDef(
        "udp_quic_fake",
        "UDP/443 QUIC fake с фейковым Initial",
        f"--filter-udp=443 --dpi-desync=fake --dpi-desync-fake-quic={FAKE_DIR}/quic_initial_www_google_com.bin --dpi-desync-repeats=4",
    ),
    StrategyDef(
        "udp_discord_voice",
        "UDP Discord Voice (fake IP discovery)",
        f"--filter-udp=1024-65535 --filter-l7=discord,stun --dpi-desync=fake --dpi-desync-fake-discord={FAKE_DIR}/discord-ip-discovery-with-port.bin --dpi-desync-repeats=2",
    ),
)

DEFAULT_ROLES: dict[str, str] = {
    ROLE_HTTP: "http_fake_ms",
    ROLE_TLS: "tls_hostfakesplit",
    ROLE_TLS_ALT: "tls_mdo_datanoack",
    ROLE_UDP: "udp_quic",
}


def default_strategies_list() -> list[dict[str, str]]:
    return [{"id": s.id, "name": s.name, "args": s.args} for s in DEFAULT_STRATEGIES]


def is_udp_strategy(args: str) -> bool:
    return "--filter-udp=" in args


def strategy_port(args: str) -> int:
    m = re.search(r"--filter-tcp=(\d+)", args)
    return int(m.group(1)) if m else 443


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
