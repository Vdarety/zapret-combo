"""Проверка стратегий nfqws в изолированной таблице nftables (нужен root).

Каждая стратегия проверяется так:
  1) во временной таблице inet zapret_test пакеты с меткой 0x010100cf
     (бит 0x01000000 + обход WARP) на 80/443 ставятся в очередь 65410;
  2) добавляется своё ip rule (fwmark 0x100cf/0x100cf -> main) и accept
     в цепочке WARP, чтобы тестовые пакеты не уходили в туннель;
  3) запускается nfqws с проверяемой стратегией на очередь 65410;
  4) тестовые сокеты ставят SO_MARK=0x010100cf и пытаются установить TLS.
В конце таблица, ip rule и nfqws удаляются, боевая конфигурация не затрагивается.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import ssl
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .constants import (
    DEFAULT_TEST_HOSTS,
    DESYNC_MARK,
    NFQWS_EXTRA_MARK,
    TEST_FILTER_BIT,
    TEST_QNUM,
    TEST_RULE_PRIORITY,
    TEST_SOCKET_MARK,
    TEST_TABLE,
    WARP_BYPASS_MARK,
    WARP_IFACE,
    WARP_RULE_MASK,
    WARP_TABLE,
    ZAPRET_NFQWS,
)

SO_MARK = 36
WARP_COMMENT = "zapret-combo-test-bypass"
TEST_INPUT_COMMENT = "zapret-combo-test-established"

NFT_SETUP = f"""
add table inet {TEST_TABLE}
add chain inet {TEST_TABLE} predefrag {{ type filter hook output priority -401; policy accept; }}
add rule inet {TEST_TABLE} predefrag meta mark and {DESYNC_MARK:#x} != 0 notrack
add chain inet {TEST_TABLE} markgen {{ type filter hook output priority -160; policy accept; }}
add rule inet {TEST_TABLE} markgen meta mark and {DESYNC_MARK:#x} != 0 meta mark set meta mark | {NFQWS_EXTRA_MARK:#x}
add chain inet {TEST_TABLE} posttest {{ type filter hook postrouting priority 102; policy accept; }}
add rule inet {TEST_TABLE} posttest meta mark & {TEST_FILTER_BIT:#x} == {TEST_FILTER_BIT:#x} tcp dport {{ 80, 443 }} queue num {TEST_QNUM} bypass
add rule inet {TEST_TABLE} posttest meta mark & {TEST_FILTER_BIT:#x} == {TEST_FILTER_BIT:#x} udp dport 443 queue num {TEST_QNUM} bypass
"""


def _nft(script: str) -> tuple[int, str]:
    p = subprocess.run(["nft", "-f", "-"], input=script, capture_output=True, text=True)
    return p.returncode, ((p.stdout or "") + (p.stderr or "")).strip()


def _warp_rule_add() -> None:
    subprocess.run(
        ["ip", "rule", "del", "fwmark", f"{WARP_BYPASS_MARK:#x}/{WARP_RULE_MASK:#x}",
         "lookup", "main", "priority", str(TEST_RULE_PRIORITY)],
        capture_output=True,
    )
    subprocess.run(
        ["ip", "rule", "add", "fwmark", f"{WARP_BYPASS_MARK:#x}/{WARP_RULE_MASK:#x}",
         "lookup", "main", "priority", str(TEST_RULE_PRIORITY)],
        capture_output=True,
    )


def _warp_rule_del() -> None:
    subprocess.run(
        ["ip", "rule", "del", "fwmark", f"{WARP_BYPASS_MARK:#x}/{WARP_RULE_MASK:#x}",
         "lookup", "main", "priority", str(TEST_RULE_PRIORITY)],
        capture_output=True,
    )


def _warp_accept_del() -> None:
    for chain, comment in (("output", WARP_COMMENT), ("input", TEST_INPUT_COMMENT)):
        p = subprocess.run(
            ["nft", "-a", "list", "chain", "inet", WARP_TABLE, chain],
            capture_output=True, text=True,
        )
        for line in (p.stdout or "").splitlines():
            if comment in line and "handle" in line:
                handle = line.rsplit("handle", 1)[-1].strip()
                if handle.isdigit():
                    subprocess.run(
                        ["nft", "delete", "rule", "inet", WARP_TABLE, chain, "handle", handle],
                        capture_output=True,
                    )


def _warp_accept_add() -> None:
    if not Path(f"/sys/class/net/{WARP_IFACE}").exists():
        return
    _warp_accept_del()
    # ответы на прямые пакеты приходят мимо WARP, а в input у WARP policy drop
    subprocess.run(
        ["nft", "insert", "rule", "inet", WARP_TABLE, "input",
         "ct", "state", "established,related", "accept", "comment", TEST_INPUT_COMMENT],
        capture_output=True,
    )
    subprocess.run(
        ["nft", "insert", "rule", "inet", WARP_TABLE, "output",
         f"meta mark & {WARP_RULE_MASK:#x} == {WARP_BYPASS_MARK:#x}",
         "accept", "comment", f'"{WARP_COMMENT}"'],
        capture_output=True,
    )


def cleanup() -> None:
    """Убрать временную таблицу, ip rule, accept в WARP и оставшийся nfqws теста."""
    subprocess.run(["nft", "delete", "table", "inet", TEST_TABLE], capture_output=True)
    _warp_accept_del()
    _warp_rule_del()
    subprocess.run(["pkill", "-f", f"nfqws.*--qnum={TEST_QNUM}"], capture_output=True)


def _write_progress(path: Path | None, data: dict) -> None:
    if path is None:
        return
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.chmod(tmp, 0o644)
        tmp.replace(path)
    except OSError:
        pass


def _probe_tls(host: str, timeout: float) -> dict:
    res: dict = {"host": host, "ok": False}
    try:
        infos = socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)
        ips = sorted({ai[4][0] for ai in infos})
    except Exception as exc:  # noqa: BLE001
        res["err"] = f"DNS: {type(exc).__name__}"
        return res
    if not ips:
        res["err"] = "DNS: нет IPv4-адреса"
        return res
    ip = ips[0]
    res["ip"] = ip
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, SO_MARK, TEST_SOCKET_MARK)
    except OSError as exc:
        res["err"] = f"SO_MARK: {exc}"
        s.close()
        return res
    s.settimeout(timeout)
    t0 = time.monotonic()
    try:
        s.connect((ip, 443))
        res["tcp_ms"] = int((time.monotonic() - t0) * 1000)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        ss = ctx.wrap_socket(s, server_hostname=host)
        res["tls_ms"] = int((time.monotonic() - t0) * 1000)
        res["ok"] = True
        try:
            ss.close()
        except OSError:
            pass
    except Exception as exc:  # noqa: BLE001
        stage = "tls" if "tcp_ms" in res else "tcp"
        res["err"] = f"{stage}: {type(exc).__name__}"
    finally:
        try:
            s.close()
        except OSError:
            pass
    return res


def _probe_http(host: str, timeout: float) -> dict:
    res: dict = {"host": host, "ok": False}
    try:
        infos = socket.getaddrinfo(host, 80, socket.AF_INET, socket.SOCK_STREAM)
        ips = sorted({ai[4][0] for ai in infos})
    except Exception as exc:  # noqa: BLE001
        res["err"] = f"DNS: {type(exc).__name__}"
        return res
    if not ips:
        res["err"] = "DNS: нет IPv4-адреса"
        return res
    ip = ips[0]
    res["ip"] = ip
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, SO_MARK, TEST_SOCKET_MARK)
    except OSError as exc:
        res["err"] = f"SO_MARK: {exc}"
        s.close()
        return res
    s.settimeout(timeout)
    t0 = time.monotonic()
    try:
        s.connect((ip, 80))
        req = f"GET / HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n"
        s.sendall(req.encode())
        data = s.recv(64)
        res["http_ms"] = int((time.monotonic() - t0) * 1000)
        res["ok"] = data.startswith(b"HTTP/")
        if not res["ok"]:
            res["err"] = "http: пустой ответ"
    except Exception as exc:  # noqa: BLE001
        res["err"] = f"http: {type(exc).__name__}"
    finally:
        try:
            s.close()
        except OSError:
            pass
    return res


QUIC_FAKE = "/opt/zapret/files/fake/quic_initial_www_google_com.bin"


def _probe_quic(host: str, timeout: float) -> dict:
    res: dict = {"host": host, "ok": False}
    try:
        infos = socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_DGRAM)
        ips = sorted({ai[4][0] for ai in infos})
    except Exception as exc:  # noqa: BLE001
        res["err"] = f"DNS: {type(exc).__name__}"
        return res
    if not ips:
        res["err"] = "DNS: нет IPv4-адреса"
        return res
    ip = ips[0]
    res["ip"] = ip
    try:
        payload = Path(QUIC_FAKE).read_bytes()
    except OSError:
        payload = bytes([0xC0, 0x00, 0x00, 0x00, 0x01]) + bytes(1100)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, SO_MARK, TEST_SOCKET_MARK)
    except OSError as exc:
        res["err"] = f"SO_MARK: {exc}"
        s.close()
        return res
    s.settimeout(timeout)
    t0 = time.monotonic()
    try:
        s.sendto(payload, (ip, 443))
        data, _ = s.recvfrom(4096)
        res["udp_ms"] = int((time.monotonic() - t0) * 1000)
        res["ok"] = len(data) > 0
    except Exception as exc:  # noqa: BLE001
        res["err"] = f"udp: {type(exc).__name__}"
    finally:
        s.close()
    return res


def run(
    strategies: list[dict],
    hosts: list[str] | None = None,
    timeout: float = 3.0,
    progress_path: Path | None = None,
) -> list[dict]:
    """Проверить список стратегий. Возвращает список результатов (по одному на стратегию)."""
    if os.geteuid() != 0:
        raise PermissionError("проверка стратегий требует root")
    host_list = [str(h) for h in (hosts or DEFAULT_TEST_HOSTS) if str(h).strip()]
    if not host_list:
        host_list = list(DEFAULT_TEST_HOSTS)

    cleanup()
    rc, out = _nft(NFT_SETUP)
    if rc != 0:
        cleanup()
        raise RuntimeError(f"nft не настроен: {out[:300]}")
    _warp_rule_add()
    _warp_accept_add()

    nfqws = str(ZAPRET_NFQWS)
    if not os.path.isfile(nfqws):
        nfqws = shutil.which("nfqws") or nfqws

    results: list[dict] = []
    try:
        for idx, st in enumerate(strategies):
            sid = str(st.get("id") or f"s{idx}")
            name = str(st.get("name") or sid)
            args = str(st.get("args") or "").strip()
            _write_progress(
                progress_path,
                {"total": len(strategies), "done": idx, "current": name, "results": results},
            )
            proc: subprocess.Popen | None = None
            try:
                cmd = [nfqws, f"--qnum={TEST_QNUM}", f"--dpi-desync-fwmark={DESYNC_MARK:#x}", *args.split()]
                proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                time.sleep(0.6)
                if "--filter-udp=" in args:
                    probe_fn = _probe_quic
                elif "--filter-tcp=80" in args:
                    probe_fn = _probe_http
                else:
                    probe_fn = _probe_tls
                with ThreadPoolExecutor(max_workers=len(host_list)) as ex:
                    probes = list(ex.map(lambda h: probe_fn(h, timeout), host_list))
                ok_count = sum(1 for p in probes if p.get("ok"))
                entry = {
                    "id": sid,
                    "name": name,
                    "args": args,
                    "ok": ok_count == len(host_list),
                    "ok_count": ok_count,
                    "total": len(host_list),
                    "probes": probes,
                }
            except Exception as exc:  # noqa: BLE001
                entry = {
                    "id": sid,
                    "name": name,
                    "args": args,
                    "ok": False,
                    "ok_count": 0,
                    "total": len(host_list),
                    "probes": [],
                    "error": f"{type(exc).__name__}: {exc}",
                }
            finally:
                if proc is not None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                time.sleep(0.2)
            results.append(entry)
    finally:
        cleanup()
        _write_progress(
            progress_path,
            {
                "total": len(strategies),
                "done": len(results),
                "current": "",
                "results": results,
                "finished": True,
            },
        )
    return results
