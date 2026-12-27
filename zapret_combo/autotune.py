"""Автоподбор стратегий: тестирует каталог по ролям и выбирает лучшие."""
from __future__ import annotations

from typing import Any

from . import tester
from .constants import DEFAULT_ALT_TEST_HOSTS
from .settings import Settings
from .strategies import ROLE_HTTP, ROLE_TLS, ROLE_TLS_ALT, ROLE_UDP


def _group(strategies: list[dict[str, str]]) -> dict[str, list[dict[str, str]]]:
    groups: dict[str, list[dict[str, str]]] = {ROLE_HTTP: [], ROLE_TLS: [], ROLE_UDP: []}
    for s in strategies:
        a = str(s.get("args") or "")
        if "--filter-udp=" in a:
            groups[ROLE_UDP].append(s)
        elif "--filter-tcp=80" in a:
            groups[ROLE_HTTP].append(s)
        elif "--filter-tcp=443" in a:
            groups[ROLE_TLS].append(s)
    return groups


def _latency(res: dict[str, Any]) -> int:
    total = 0
    for p in res.get("probes") or []:
        if p.get("ok"):
            total += int(p.get("tls_ms") or p.get("http_ms") or p.get("udp_ms") or 999)
    return total


def _pick(results: list[dict[str, Any]], prefer: str = "") -> dict[str, Any] | None:
    full = [
        r for r in results
        if int(r.get("total") or 0) > 0 and int(r.get("ok_count") or 0) >= int(r.get("total") or 0)
    ]
    good = full or [r for r in results if int(r.get("ok_count") or 0) > 0]
    if not good:
        return None
    if prefer:
        cur = next((r for r in good if str(r.get("id")) == prefer), None)
        if cur is not None:
            return cur
    good.sort(key=lambda r: (-int(r.get("ok_count") or 0), _latency(r)))
    return good[0]


def run(settings: Settings, progress_path=None) -> dict[str, Any]:
    """Подобрать стратегии для всех ролей. Требует root."""
    groups = _group(settings.strategies)
    hosts = list(settings.test_hosts or [])
    alt_hosts = list(DEFAULT_ALT_TEST_HOSTS)
    timeout = 2.5

    tests: list[tuple[str, list[dict[str, str]], list[str]]] = []
    if groups[ROLE_HTTP]:
        tests.append((ROLE_HTTP, groups[ROLE_HTTP], hosts))
    if groups[ROLE_TLS]:
        tests.append((ROLE_TLS_ALT, groups[ROLE_TLS], alt_hosts))
        tests.append((ROLE_TLS, groups[ROLE_TLS], hosts))
    if groups[ROLE_UDP]:
        tests.append((ROLE_UDP, groups[ROLE_UDP], hosts))

    roles: dict[str, str] = {}
    results: dict[str, list[dict[str, Any]]] = {}
    total = sum(len(t[1]) * len(t[2]) for t in tests)
    done = 0
    for role, strategies, test_hosts in tests:
        res = tester.run(strategies, test_hosts, timeout)
        results[role] = res
        done += len(strategies)
        best = _pick(res, settings.roles.get(role, ""))
        if best is not None:
            roles[role] = str(best["id"])
        if progress_path is not None:
            tester._write_progress(
                progress_path,
                {
                    "total": total,
                    "done": done,
                    "current": "",
                    "results": [r for rs in results.values() for r in rs],
                },
            )
    return {"roles": roles, "results": results, "ok": bool(roles)}
