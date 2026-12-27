# zapret-combo

GUI-менеджер (PySide6) для связки **VPN/прокси-туннель + zapret** на Linux:
трафик к Google/YouTube и Discord идёт **напрямую** через `zapret` (`nfqws`),
весь остальной трафик — через туннель (Cloudflare WARP или Throne/sing-box).

## Как это работает

- Туннель (WARP или Throne) заворачивает весь исходящий IPv4-трафик в свой
  интерфейс (`CloudflareWARP` / `throne-tun`) и проксирует.
- Приложение генерирует скрипт `custom.d` для zapret, который:
  - помечает трафик к диапазонам Google/YouTube и Discord меткой
    `0x10000000` — такие пакеты `nfqws` обрабатывает (обход DPI);
  - выводит эти адреса **мимо туннеля**: правилами `ip rule to <cidr> lookup main`
    (маршрут выбирается до nft-hook, поэтому одной метки недостаточно);
  - разрешает ответные пакеты в `inet cloudflare-warp input`
    (`ct state established,related accept`), т.к. у WARP политика `drop`;
  - пропускает пакеты самого `nfqws` (`0x40000000`) мимо туннеля.
- В `/opt/zapret/config` прописываются стратегии `nfqws`. По умолчанию
  (проверено на одном из провайдеров):
  - TCP 80: `fake,multisplit` + `split-pos=method+2` + `md5sig`;
  - TCP 443: `fake,multidisorder` + `split-pos=1,midsld` + `badseq,md5sig`;
  - отдельный профиль для `youtubei.googleapis.com`,`youtube.googleapis.com`:
    `hostfakesplit` + `split-pos=1` + `md5sig`;
  - UDP 443 (QUIC): `fake` + `repeats=6`.

> Стратегии зависят от провайдера: то, что работает у одного, может не работать
> у другого. Поэтому в приложении есть раздел «Стратегии» с проверкой —
> прогоните её и назначьте роли рабочим стратегиям.

## Требования

- Linux с `systemd` и `iproute2`/`nftables`;
- установленный `zapret` в `/opt/zapret` (AUR `zapret-git` или
  `install_easy.sh`), сервис `zapret.service`;
- один из туннелей:
  - **Cloudflare WARP** (`warp-svc.service`, интерфейс `CloudflareWARP`) —
    основной вариант;
  - **Throne** (sing-box) с меткой `0x2024` — поддерживается и без WARP
    (правила добавляются только если их таблицы/интерфейсы существуют);
- `python3` + `PySide6` (пакет `pyside6` / `python3-pyside6`);
- `polkit`/`pkexec` для запроса пароля при применении настроек.

## Установка

```bash
# зависимости (Arch/CachyOS)
sudo pacman -S --needed python pyside6 polkit iproute2 nftables

# из исходников
sudo ./install.sh
zapret-combo
```

Альтернативно через `pip` (только GUI/CLI, без helper-установки):

```bash
pip install --user .
zapret-combo
```

## Использование

- Запуск: `zapret-combo` (или из меню приложений «Zapret Combo»).
- Кнопка «Включить/Выключить zapret» — `systemctl start/stop zapret`.
- Вкладка «Стратегии» — список стратегий `nfqws` и их проверка:
  - «Проверить все стратегии» запускает каждую в изолированной таблице
    `inet zapret_test` (боевой конфиг не меняется) и пытается открыть TLS
    к тестовым хостам; результат — по каждому хосту;
  - можно добавить/удалить/сбросить стратегии;
  - ниже — назначение ролей: HTTP (80), основная TLS (443), TLS для списка
    доменов. Именно выбранные стратегии попадают в конфиг zapret.
- Вкладка «Маршрутизация»:
  - тестовые хосты для проверки;
  - список IPv4-диапазонов, которые идут напрямую (в обход туннеля);
  - список доменов для альтернативной стратегии.
  - «Применить настройки» — сохраняет настройки и вызывает root-helper:
    бэкап конфига → запись `/opt/zapret/config` → запись
    `/opt/zapret/init.d/sysv/custom.d/50-zapret-combo` → `systemctl restart zapret`.
- «Откатить» — вернуть исходный `/opt/zapret/config`, убрать наш скрипт и
  правила маршрутизации.

CLI:

```bash
zapret-combo status            # состояние (JSON)
zapret-combo apply             # применить сохранённые настройки (через pkexec)
zapret-combo restore           # откат
zapret-combo test-strategies   # проверить стратегии (через pkexec)
zapret-combo start|stop|restart|enable|disable
```

## Безопасность и откат

- Перед изменением создаётся резервная копия:
  `/opt/zapret/config.zapret-combo.bak` и `/etc/zapret-combo/backup/`.
- При первом применении старые скрипты `custom.d/50-throne-direct*` переносятся
  в `/etc/zapret-combo/backup/custom.d-legacy/` (zapret выполняет все файлы
  из каталога, дубли мешают).
- Правила маршрутизации и `nft`-правила в чужих таблицах помечаются
  комментариями `zapret-combo-*` и удаляются при откате/повторном применении.
- Любое изменение можно откатить кнопкой «Откатить» или `zapret-combo restore`.

## Лицензия

MIT
