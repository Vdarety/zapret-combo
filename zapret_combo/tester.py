"""Проверка стратегий nfqws в изолированной таблице nftables (нужен root).

Каждая стратегия проверяется так:
  1) во временной таблице inet zapret_test пакеты с меткой 0x01002024
     (бит 0x01000000 + обход Throne 0x2024) на 80/443 ставятся в очередь 65410;
  2) запускается nfqws с проверяемой стратегией на очередь 65410;
  3) тестовые сокеты ставят SO_MARK=0x01002024 и пытаются установить TLS.
В конце таблица и nfqws удаляются, боевая конфигурация не затрагивается.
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
    TEST_FILTER_BIT,
    TEST_QNUM,
    TEST_SOCKET_MARK,
    TEST_TABLE,
    THRONE_BYPASS_MARK,
    ZAPRET_NFQWS,
)

SO_MARK = 36

NFT_SETUP = f"""
add table inet {TEST_TABLE}
add chain inet {TEST_TABLE} predefrag {{ type filter hook output priority -401; policy accept; }}
add rule inet {TEST_TABLE} predefrag meta mark and {DESYNC_MARK:#x} != 0 notrack
add chain inet {TEST_TABLE} markgen {{ type filter hook output priority -160; policy accept; }}
add rule inet {TEST_TABLE} markgen meta mark and {DESYNC_MARK:#x} != 0 meta mark set meta mark | {THRONE_BYPASS_MARK:#x}
add chain inet {TEST_TABLE} posttest {{ type filter hook postrouting priority 102; policy accept; }}
add rule inet {TEST_TABLE} posttest meta mark & {TEST_FILTER_BIT:#x} == {TEST_FILTER_BIT:#x} tcp dport {{ 80, 443 }} queue num {TEST_QNUM} bypass
"""


def _nft(script: str) -> tuple[int, str]:
    p = subprocess.run(["nft", "-f", "-"], input=script, capture_output=True, text=True)
    return p.returncode, ((p.stdout or "") + (p.stderr or "")).strip()


def cleanup() -> None:
    """Убрать временную таблицу и оставшийся nfqws теста."""
    subprocess.run(["nft", "delete", "table", "inet", TEST_TABLE], capture_output=True)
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
                with ThreadPoolExecutor(max_workers=len(host_list)) as ex:
                    probes = list(ex.map(lambda h: _probe_tls(h, timeout), host_list))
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
