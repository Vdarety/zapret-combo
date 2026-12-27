#!/bin/bash
# Установщик zapret-combo для универсального Linux (systemd).
# Запускать от root:  sudo ./install.sh [--prefix DIR]
set -euo pipefail

PREFIX="${PREFIX:-/usr}"
LIBDIR="${LIBDIR:-$PREFIX/lib/zapret-combo}"
BINDIR="$PREFIX/bin"
LIBEXECDIR="$PREFIX/libexec"
APPDIR="$PREFIX/share/applications"
ICONDIR="$PREFIX/share/icons/hicolor/scalable/apps"

SRC_DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"

if [ "$(id -u)" -ne 0 ]; then
    echo "Запустите от root: sudo $0" >&2
    exit 1
fi

echo "== zapret-combo installer =="
echo "src: $SRC_DIR"

if [ ! -d /opt/zapret ]; then
    echo "ВНИМАНИЕ: /opt/zapret не найден." >&2
    echo "Установите zapret (AUR: zapret-git или install_easy.sh) до запуска." >&2
fi

if ! command -v pkexec >/dev/null 2>&1; then
    echo "ВНИМАНИЕ: pkexec не найден (нужен пакет polkit для запроса пароля)." >&2
fi

echo "-- копирование python-пакета в $LIBDIR"
install -dm755 "$LIBDIR"
rm -rf "$LIBDIR/zapret_combo"
cp -a "$SRC_DIR/zapret_combo" "$LIBDIR/zapret_combo"
find "$LIBDIR/zapret_combo" -name '__pycache__' -type d -exec rm -rf {} + 2>/dev/null || true
chown -R root:root "$LIBDIR/zapret_combo"
chmod -R u=rwX,go=rX "$LIBDIR/zapret_combo"

echo "-- установка helper в $LIBEXECDIR/zapret-combo-helper"
install -Dm755 /dev/stdin "$LIBEXECDIR/zapret-combo-helper" << EOF
#!/bin/sh
PYTHONPATH="$LIBDIR" exec /usr/bin/python3 -m zapret_combo.helper "\$@"
EOF

echo "-- установка CLI/GUI лаунчера в $BINDIR/zapret-combo"
install -Dm755 /dev/stdin "$BINDIR/zapret-combo" << EOF
#!/bin/sh
PYTHONPATH="$LIBDIR" exec /usr/bin/python3 -m zapret_combo "\$@"
EOF

echo "-- установка .desktop и иконок"
install -Dm644 "$SRC_DIR/packaging/zapret-combo.desktop" "$APPDIR/zapret-combo.desktop"
install -Dm644 "$SRC_DIR/packaging/zapret-combo.svg" "$ICONDIR/zapret-combo.svg"
if command -v rsvg-convert >/dev/null 2>&1; then
    for sz in 48 64 128 256; do
        png="$PREFIX/share/icons/hicolor/${sz}x${sz}/apps/zapret-combo.png"
        install -dm755 "$(dirname "$png")"
        rsvg-convert -w "$sz" -h "$sz" "$SRC_DIR/packaging/zapret-combo.svg" -o "$png" || true
        chmod 644 "$png" 2>/dev/null || true
    done
fi

echo "-- обновление кэша desktop/icon (если есть инструменты)"
command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$APPDIR" || true
command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -q -t "$ICONDIR/.." 2>/dev/null || true

echo "Готово. Запуск: zapret-combo  (или из меню приложений «Zapret Combo»)."
