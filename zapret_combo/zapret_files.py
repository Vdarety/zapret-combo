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
    NFQWS_EXTRA_MARK,
    WARP_BYPASS_MARK,
    WARP_RULE_MASK,
    WARP_RULE_PRIORITY,
    WARP_TABLE,
)
from .settings import Settings
from .strategies import ROLE_HTTP, ROLE_TLS, ROLE_TLS_ALT, ROLE_UDP

WARP_COMMENT = "zapret-combo-warp-bypass"
WARP_INPUT_COMMENT = "zapret-combo-warp-established"

_CUSTOM_TEMPLATE = """# @MARKER@ (не редактируйте вручную — файл перезаписывается)
#
# Схема «прямой обход + туннель»:
# весь обычный трафик идёт через туннель (Throne/sing-box или Cloudflare WARP),
# а трафик к Google/YouTube и Discord идёт НАПРЯМУЮ через nfqws (zapret).
#
# Обход туннеля делается метками, которые понимают сами туннели:
#   * Throne: nft-цепочки пропускают пакеты с меткой 0x2024
#     ("meta mark & 0x00002025 == 0x00002024"), ip rule не использует таблицу 2022;
#   * WARP: ip rule "not from all fwmark 0x100cf lookup 65743" и собственный
#     firewall с policy drop — поэтому добавляем своё правило маршрутизации
#     (fwmark 0x100cf/0x100cf -> main) и accept в цепочке WARP.
#
# Прямые пакеты получают FILTER_MARK (0x10000000, для nfqws) + обе метки обхода.
# Пакеты, сгенерированные самим nfqws (DESYNC_MARK), тоже получают метки обхода.

ZDIRECT_SUBNETS4="@SUBNETS@"
ZDIRECT_MARK="@DIRECT_MARK@"
NFQWS_EXTRA_MARK="@NFQWS_EXTRA_MARK@"
WARP_BYPASS_MARK="@BYPASS_MARK@"
WARP_RULE_MASK="@RULE_MASK@"
WARP_RULE_PRIORITY=@RULE_PRIORITY@

# Маршрут для локально сгенерированных пакетов выбирается ДО nft-хука output,
# поэтому одной метки мало: нужны правила маршрутизации по адресату (to <cidr>).
# Правило по fwmark оставляем для сокетов с SO_MARK и для пакетов самого nfqws.
zapret_combo_warp_rule_del()
{
	local net
	while ip rule del fwmark $WARP_BYPASS_MARK/$WARP_RULE_MASK lookup main 2>/dev/null; do :; done
	for net in $ZDIRECT_SUBNETS4; do
		while ip rule del to $net ipproto tcp lookup main 2>/dev/null; do :; done
		while ip rule del to $net lookup main 2>/dev/null; do :; done
	done
}

# ВАЖНО: приоритет наших правил ДОЛЖЕН быть меньше, чем у правила WARP
# ("not from all fwmark 0x100cf lookup 65743"). WARP при обновлении меняет
# приоритет (32765 -> 32759), поэтому берём 32750.
# Прямыми делаем только TCP (80/443): UDP (QUIC/голос Discord) остаётся в туннеле.
zapret_combo_warp_rule_add()
{
	local net
	zapret_combo_warp_rule_del
	ip rule add fwmark $WARP_BYPASS_MARK/$WARP_RULE_MASK lookup main priority $WARP_RULE_PRIORITY 2>/dev/null
	for net in $ZDIRECT_SUBNETS4; do
		ip rule add to $net ipproto tcp lookup main priority $WARP_RULE_PRIORITY 2>/dev/null
	done
}

zapret_combo_warp_accept_del()
{
	local h
	for h in $(nft -a list chain inet @WARP_TABLE@ output 2>/dev/null | sed -n 's/.*@WARP_COMMENT@.*handle \\([0-9]*\\).*/\\1/p'); do
		nft delete rule inet @WARP_TABLE@ output handle $h 2>/dev/null
	done
	for h in $(nft -a list chain inet @WARP_TABLE@ input 2>/dev/null | sed -n 's/.*@WARP_INPUT_COMMENT@.*handle \\([0-9]*\\).*/\\1/p'); do
		nft delete rule inet @WARP_TABLE@ input handle $h 2>/dev/null
	done
}

zapret_combo_warp_accept_add()
{
	nft list table inet @WARP_TABLE@ >/dev/null 2>&1 || return 0
	zapret_combo_warp_accept_del
	# прямой трафик уходит через wlan0 -> его ответы приходят мимо WARP,
	# а в цепочке input у WARP политика drop.
	nft insert rule inet @WARP_TABLE@ input ct state established,related accept comment @WARP_INPUT_COMMENT@ 2>/dev/null
	nft insert rule inet @WARP_TABLE@ output "meta mark & $WARP_RULE_MASK == $WARP_BYPASS_MARK accept comment \"@WARP_COMMENT@\"" 2>/dev/null
}

zapret_custom_firewall_nft()
{
	local subnets dm="${DESYNC_MARK:-0x40000000}"

	nft_create_set zdirect "type ipv4_addr; size 65536; flags interval; auto-merge;"
	nft_flush_set zdirect
	if [ -n "$ZDIRECT_SUBNETS4" ]; then
		make_comma_list subnets $ZDIRECT_SUBNETS4
		nft_add_set_element zdirect "$subnets"
	fi

	nft add chain inet $ZAPRET_NFT_TABLE zdirect '{ type route hook output priority raw; policy accept; }' 2>/dev/null
	nft flush chain inet $ZAPRET_NFT_TABLE zdirect

	nft_add_rule zdirect "meta mark & $dm != 0 meta mark set meta mark | $NFQWS_EXTRA_MARK return comment \\"nfqws generated: bypass tunnel\\""
	if [ -n "$ZDIRECT_SUBNETS4" ]; then
		nft_add_rule zdirect "meta mark & $WARP_RULE_MASK != $WARP_BYPASS_MARK ip daddr @zdirect meta l4proto tcp tcp dport { 80, 443 } meta mark set meta mark | $ZDIRECT_MARK counter comment \\"direct via zapret\\""
	fi

	zapret_combo_warp_rule_add
	zapret_combo_warp_accept_add
}

zapret_custom_firewall_nft_flush()
{
	nft delete chain inet $ZAPRET_NFT_TABLE zdirect 2>/dev/null
	nft_del_set zdirect 2>/dev/null
	zapret_combo_warp_accept_del
	zapret_combo_warp_rule_del
}
"""

_UDP_LINE = "--filter-udp=443 --dpi-desync=fake --dpi-desync-repeats=6 <HOSTLIST_NOAUTO>"


def render_custom_script(settings: Settings) -> str:
    """Содержимое /opt/zapret/init.d/sysv/custom.d/50-zapret-combo."""
    return (
        _CUSTOM_TEMPLATE.replace("@MARKER@", MANAGED_MARKER)
        .replace("@SUBNETS@", " ".join(settings.direct_subnets))
        .replace("@DIRECT_MARK@", f"{DIRECT_MARK:#x}")
        .replace("@NFQWS_EXTRA_MARK@", f"{NFQWS_EXTRA_MARK:#x}")
        .replace("@BYPASS_MARK@", f"{WARP_BYPASS_MARK:#x}")
        .replace("@RULE_MASK@", f"{WARP_RULE_MASK:#x}")
        .replace("@RULE_PRIORITY@", str(WARP_RULE_PRIORITY))
        .replace("@WARP_TABLE@", WARP_TABLE)
        .replace("@WARP_COMMENT@", WARP_COMMENT)
        .replace("@WARP_INPUT_COMMENT@", WARP_INPUT_COMMENT)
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
    udp = _role_args(settings, ROLE_UDP)
    if udp:
        lines.append(udp if "--hostlist" in udp else f"{udp} <HOSTLIST_NOAUTO>")
    else:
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
