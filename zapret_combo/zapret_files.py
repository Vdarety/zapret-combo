"""Генерация конфигурации zapret (config + custom.d скрипт).

Все функции чистые: принимают текст/настройки и возвращают текст.
Так их можно тестировать и переиспользовать и в GUI, и в root-helper.
"""
from __future__ import annotations

import re
from typing import Iterable

from .constants import (
    DESYNC_MARK,
    DESYNC_MARK_POSTNAT,
    DIRECT_MARK,
    FILTER_MARK,
    MANAGED_MARKER,
    THRONE_BYPASS_MARK,
)
from .settings import Settings
from .strategies import ROLE_HTTP, ROLE_TLS, ROLE_TLS_ALT

_CUSTOM_TEMPLATE = """# @MARKER@ (не редактируйте вручную — файл перезаписывается)
#
# Схема «Throne + zapret»:
# Throne (sing-box) заворачивает исходящий IPv4 TCP/UDP в свой TUN и проксирует.
# Его правила nftables пропускают дальше пакеты с меткой 0x2024
# ("meta mark & 0x00002025 == 0x00002024"), а ip rule пропускает таблицу 2022.
#
# Этот скрипт помечает трафик к Google/YouTube и Discord меткой
# FILTER_MARK (0x10000000) + 0x2024 (обход Throne), чтобы он шёл напрямую
# через nfqws (zapret). Пакеты, сгенерированные самим nfqws (DESYNC_MARK),
# тоже получают 0x2024, чтобы Throne их не перехватывал.

ZDIRECT_SUBNETS4="@SUBNETS@"
ZDIRECT_MARK="@DIRECT_MARK@"
THRONE_BYPASS_MARK="@BYPASS_MARK@"

zapret_custom_firewall_nft()
{
\tlocal subnets dm="${DESYNC_MARK:-0x40000000}"

\tnft_create_set zdirect "type ipv4_addr; size 65536; flags interval; auto-merge;"
\tnft_flush_set zdirect
\tif [ -n "$ZDIRECT_SUBNETS4" ]; then
\t\tmake_comma_list subnets $ZDIRECT_SUBNETS4
\t\tnft_add_set_element zdirect "$subnets"
\tfi

\tnft add chain inet $ZAPRET_NFT_TABLE zdirect '{ type route hook output priority raw; policy accept; }' 2>/dev/null
\tnft flush chain inet $ZAPRET_NFT_TABLE zdirect

\tnft_add_rule zdirect "meta mark & $dm != 0 meta mark set meta mark | $THRONE_BYPASS_MARK return comment \\"nfqws generated: bypass throne\\""
\tif [ -n "$ZDIRECT_SUBNETS4" ]; then
\t\tnft_add_rule zdirect "meta mark & 0x00002027 == 0 ip daddr @zdirect meta l4proto tcp tcp dport { 80, 443 } meta mark set meta mark | $ZDIRECT_MARK counter comment \\"direct via zapret\\""
\tfi
}

zapret_custom_firewall_nft_flush()
{
\tnft delete chain inet $ZAPRET_NFT_TABLE zdirect 2>/dev/null
\tnft_del_set zdirect 2>/dev/null
}
"""

_UDP_LINE = "--filter-udp=443 --dpi-desync=fake --dpi-desync-repeats=6 <HOSTLIST_NOAUTO>"


def render_custom_script(settings: Settings) -> str:
    """Содержимое /opt/zapret/init.d/sysv/custom.d/50-zapret-combo."""
    return (
        _CUSTOM_TEMPLATE.replace("@MARKER@", MANAGED_MARKER)
        .replace("@SUBNETS@", " ".join(settings.direct_subnets))
        .replace("@DIRECT_MARK@", f"{DIRECT_MARK:#x}")
        .replace("@BYPASS_MARK@", f"{THRONE_BYPASS_MARK:#010x}")
    )


def _role_args(settings: Settings, role: str) -> str | None:
    sid = settings.roles.get(role, "")
    for st in settings.strategies:
        if st.get("id") == sid:
            return str(st.get("args") or "")
    return None


def _insert_hostlist_domains(args: str, domains: str) -> str:
    token = f"--hostlist-domains={domains}"
    if "--hostlist-domains=" in args:
        return re.sub(r"--hostlist-domains=\S+", lambda _m: token, args, count=1)
    marker = "--filter-tcp=443"
    if marker in args:
        return args.replace(marker, f"{marker} {token}", 1)
    return f"{marker} {token} {args}"


def render_nfqws_opt(settings: Settings) -> str:
    """Значение переменной NFQWS_OPT для /opt/zapret/config."""
    http = _role_args(settings, ROLE_HTTP)
    tls = _role_args(settings, ROLE_TLS)
    alt = _role_args(settings, ROLE_TLS_ALT)
    domains = ",".join(settings.hostfakesplit_domains)

    lines = ['NFQWS_OPT="']
    if http:
        lines.append(f"{http} <HOSTLIST> --new")
    if alt and domains:
        lines.append(f"{_insert_hostlist_domains(alt, domains)} --new")
    if tls:
        lines.append(f"{tls} <HOSTLIST> --new")
    lines.append(_UDP_LINE)
    lines.append('"')
    return "\n".join(lines)


def _set_var(text: str, name: str, value: str) -> str:
    """Заменить строку NAME=... на NAME=value. Если её нет — дописать в конец."""
    pat = re.compile(rf"(?m)^[ \t]*{re.escape(name)}=[^\n]*$")
    line = f"{name}={value}"
    if pat.search(text):
        return pat.sub(lambda _m: line, text, count=1)
    if text.endswith("\n") or not text:
        return text + line + "\n"
    return text + "\n" + line + "\n"


def patch_config(text: str, settings: Settings) -> str:
    """Вернуть исправленный текст /opt/zapret/config (идемпотентно)."""
    t = text

    t = _set_var(t, "NFQWS_ENABLE", "1")
    t = _set_var(t, "TPWS_ENABLE", "0")
    t = _set_var(t, "MODE_FILTER", "none")
    t = _set_var(t, "FILTER_MARK", f"{FILTER_MARK:#x}")
    t = _set_var(t, "DESYNC_MARK", f"{DESYNC_MARK:#x}")
    t = _set_var(t, "DESYNC_MARK_POSTNAT", f"{DESYNC_MARK_POSTNAT:#x}")
    t = _set_var(t, "NFQWS_PORTS_TCP", "80,443")
    t = _set_var(t, "NFQWS_PORTS_UDP", "443")
    t = _set_var(t, "NFQWS_TCP_PKT_IN", "0")
    t = _set_var(t, "NFQWS_UDP_PKT_IN", "0")

    opt = render_nfqws_opt(settings)
    m = re.search(r'(?ms)^NFQWS_OPT="(?:[^"\\]|\\.)*"', t)
    if m:
        t = t[: m.start()] + opt + t[m.end() :]
    else:
        tail = "" if (t.endswith("\n") or not t) else "\n"
        t = t + tail + "\n" + opt + "\n"

    return t


def is_managed_config(text: str) -> bool:
    return f"# BEGIN {MANAGED_MARKER}" in text


def subnet_list_text(subnets: Iterable[str]) -> str:
    return " ".join(subnets)
