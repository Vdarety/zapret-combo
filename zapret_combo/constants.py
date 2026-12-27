"""Общие константы zapret-combo."""
from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "zapret-combo"
APP_TITLE = "Zapret Combo"
APP_VERSION = "0.6.0"
ORG_NAME = "zapret-combo"

# --- Пути zapret ---------------------------------------------------------
# По умолчанию /opt/zapret (как в zapret-git и install_easy.sh).
ZAPRET_HOME = Path(os.environ.get("ZAPRET_COMBO_ZAPRET_HOME", "/opt/zapret"))
ZAPRET_CONFIG = ZAPRET_HOME / "config"
ZAPRET_CONFIG_BACKUP = ZAPRET_HOME / "config.zapret-combo.bak"
ZAPRET_INIT = ZAPRET_HOME / "init.d" / "sysv" / "zapret"
ZAPRET_NFQWS = ZAPRET_HOME / "nfq" / "nfqws"
ZAPRET_CUSTOM_DIR = ZAPRET_HOME / "init.d" / "sysv" / "custom.d"

SERVICE_NAME = "zapret"

CUSTOM_SCRIPT_NAME = "50-zapret-combo"
CUSTOM_SCRIPT_PATH = ZAPRET_CUSTOM_DIR / CUSTOM_SCRIPT_NAME
# Файлы, которые могли остаться от ручной настройки/старых версий.
# Их нельзя оставлять в custom.d: zapret выполняет ВСЕ файлы из каталога.
LEGACY_SCRIPT_NAMES = (
    "50-throne-direct",
    "50-throne-direct.bak",
    "50-throne-direct.pre-zapret-combo",
)

# --- Служебные каталоги ------------------------------------------------
STATE_DIR = Path(os.environ.get("ZAPRET_COMBO_STATE_DIR", "/etc/zapret-combo"))
BACKUP_DIR = STATE_DIR / "backup"
RUN_DIR = Path(os.environ.get("ZAPRET_COMBO_RUN_DIR", "/run/zapret-combo"))
HELPER_INSTALL_PATH = Path("/usr/libexec/zapret-combo-helper")

def _detect_user_config_dir() -> Path:
    env = os.environ.get("XDG_CONFIG_HOME")
    if env:
        return Path(env) / APP_NAME
    if os.geteuid() == 0:
        candidates: list[Path] = []
        sudo_user = os.environ.get("SUDO_USER")
        if sudo_user:
            try:
                import pwd

                candidates.append(Path(pwd.getpwnam(sudo_user).pw_dir))
            except (KeyError, ImportError):
                pass
        if not Path.home().joinpath(".config", APP_NAME, "settings.json").is_file():
            try:
                import pwd

                candidates.append(Path(pwd.getpwuid(1000).pw_dir))
            except (KeyError, ImportError):
                pass
            candidates += sorted(Path("/home").glob("*"))
        for h in candidates:
            if h.joinpath(".config", APP_NAME, "settings.json").is_file():
                return h / ".config" / APP_NAME
    return Path.home() / ".config" / APP_NAME


USER_CONFIG_DIR = _detect_user_config_dir()
USER_SETTINGS_FILE = USER_CONFIG_DIR / "settings.json"

# --- Метки пакетов (nf_tables) -----------------------------------------
DESYNC_MARK = 0x40000000
DESYNC_MARK_POSTNAT = 0x20000000
FILTER_MARK = 0x10000000
THRONE_BYPASS_MARK = 0x00002024
# Cloudflare WARP обходится своей меткой: ip rule "not from all fwmark 0x100cf
# lookup 65743" (точное совпадение) + firewall inet cloudflare-warp с policy drop.
WARP_BYPASS_MARK = 0x000100cf
WARP_RULE_MASK = 0x000100cf
WARP_TABLE = "cloudflare-warp"
WARP_IFACE = "CloudflareWARP"
WARP_RULE_PRIORITY = 32750
TEST_RULE_PRIORITY = 32761
TEST_WARP_CHAIN = "zapret_combo_test"
PROD_WARP_CHAIN = "zapret_combo_out"
# Прямой путь: FILTER_MARK (для nfqws) + обход WARP + обход Throne.
DIRECT_MARK = FILTER_MARK | WARP_BYPASS_MARK | THRONE_BYPASS_MARK  # 0x100120ef
# Метка, добавляемая пакетам, которые генерирует сам nfqws.
NFQWS_EXTRA_MARK = WARP_BYPASS_MARK | THRONE_BYPASS_MARK  # 0x000120ef
FRESH_MARK_MASK = 0x00002027

# --- Проверка стратегий (изолированный тест) ------------------------------
TEST_TABLE = "zapret_test"
TEST_QNUM = 65410
TEST_FILTER_BIT = 0x01000000
TEST_SOCKET_MARK = TEST_FILTER_BIT | WARP_BYPASS_MARK  # 0x010100cf
TEST_PROGRESS_FILE = RUN_DIR / "test-progress.json"
DEFAULT_TEST_HOSTS: tuple[str, ...] = (
    "www.youtube.com",
    "discord.com",
    "youtubei.googleapis.com",
)
DEFAULT_ALT_TEST_HOSTS: tuple[str, ...] = (
    "redirector.googlevideo.com",
    "rr11---sn-gvnuxaxjvh-bvwz.googlevideo.com",
)
TEST_TIMEOUT_DEFAULT = 3.0

# Метка, по которой узнаём сгенерированные нами файлы.
MANAGED_MARKER = "zapret-combo managed file"

# --- Проверенные настройки по умолчанию --------------------------------
# Диапазоны, которые идут напрямую через zapret (в обход туннеля, если он есть).
# Это адреса Google/YouTube, CDN googlevideo и Discord (Cloudflare).
# Без туннеля правила маршрутизации не нужны — zapret обрабатывает весь трафик.
DEFAULT_DIRECT_SUBNETS: tuple[str, ...] = (
    "213.59.0.0/16",
    "74.125.0.0/16",
    "142.250.0.0/15",
    "172.217.0.0/16",
    "192.178.0.0/15",
    "216.58.192.0/19",
    "173.194.0.0/16",
    "108.177.0.0/17",
    "209.85.128.0/17",
    "172.253.0.0/16",
    "64.233.160.0/19",
    "72.14.192.0/18",
    "66.249.64.0/19",
    "162.159.128.0/24",
    "162.159.129.0/24",
    "162.159.130.0/24",
    "162.159.133.0/24",
    "162.159.134.0/24",
    "162.159.135.0/24",
    "162.159.136.0/24",
    "162.159.137.0/24",
    "162.159.138.0/24",
)

# Хосты, для которых используется альтернативная стратегия (hostfakesplit).
DEFAULT_HOSTFAKESPLIT_DOMAINS: tuple[str, ...] = (
    "googlevideo.com",
    "youtubei.googleapis.com",
    "youtube.googleapis.com",
)

SETTINGS_HINT = (
    "Прямые диапазоны идут в обход Throne через zapret (nfqws). "
    "Остальной трафик продолжает идти через Throne. "
    "Домены из второго списка обрабатываются альтернативной стратегией "
    "(hostfakesplit — нужна для API YouTube). После изменения нажмите «Применить настройки»."
)
