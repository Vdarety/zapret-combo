# zapret-combo

GUI-менеджер (PySide6) для связки **Throne + zapret** на Linux: трафик
Google/YouTube и Discord идёт напрямую через `zapret` (`nfqws`), весь остальной
трафик — через `Throne` (sing-box) как обычно.

## Как это работает

- `Throne` заворачивает исходящий IPv4 TCP/UDP в свой TUN и проксирует.
- Его правила nftables пропускают дальше пакеты с меткой `0x2024`
  (`meta mark & 0x00002025 == 0x00002024`), а `ip rule` для таких меток не
  использует таблицу маршрутов `2022` (throne-tun).
- Приложение генерирует скрипт `custom.d` для zapret, который помечает нужные
  назначения (диапазоны Google/YouTube и Discord) меткой
  `0x10000000 | 0x2024 = 0x10002024` — они уходят напрямую через `nfqws`.
  Пакеты, сгенерированные самим `nfqws` (`0x40000000`), тоже получают `0x2024`,
  чтобы Throne их не перехватывал.
- В `/opt/zapret/config` прописываются проверенные стратегии:
  - TCP 80: `fake,multisplit` + `split-pos=method+2` + `md5sig`;
  - TCP 443: `fake,multidisorder` + `split-pos=1,midsld` + `badseq,md5sig`;
  - отдельный профиль для `youtubei.googleapis.com`,`youtube.googleapis.com`:
    `hostfakesplit` + `split-pos=1` + `md5sig`;
  - UDP 443 (QUIC): `fake` + `repeats=6`.

## Требования

- Linux с `systemd`;
- установленный `zapret` в `/opt/zapret` (AUR `zapret-git` или
  `install_easy.sh`); сервис `zapret.service`;
- `Throne` (sing-box) настроенный с меткой `0x2024` (схема «комбо»);
- `python3` + `PySide6` (пакет `pyside6` / `python3-pyside6`);
- `polkit`/`pkexec` для запроса пароля при применении настроек.

## Установка

```bash
# зависимости (Arch/CachyOS)
sudo pacman -S --needed python pyside6 polkit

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
  - список IPv4-диапазонов, которые идут напрямую (в обход Throne);
  - список доменов для альтернативной стратегии.
  - «Применить настройки» — сохраняет настройки и вызывает root-helper:
    бэкап конфига → запись `/opt/zapret/config` → запись
    `/opt/zapret/init.d/sysv/custom.d/50-zapret-combo` → `systemctl restart zapret`.
- «Откатить» — вернуть исходный `/opt/zapret/config` и убрать наш скрипт.

> Стратегии зависят от провайдера: то, что работает у одного, может не работать
> у другого. Поэтому сначала прогоните проверку и назначьте роли рабочим
> стратегиям, и только потом применяйте.

CLI:

```bash
zapret-combo status     # состояние (JSON)
zapret-combo apply      # применить сохранённые настройки (через pkexec)
zapret-combo restore    # откат
zapret-combo start|stop|restart|enable|disable
```

## Безопасность и откат

- Перед изменением создаётся резервная копия:
  `/opt/zapret/config.zapret-combo.bak` и `/etc/zapret-combo/backup/`.
- При первом применении старые скрипты `custom.d/50-throne-direct*` переносятся
  в `/etc/zapret-combo/backup/custom.d-legacy/` (zapret выполняет все файлы
  из каталога, дубли мешают).
- Любое изменение можно откатить кнопкой «Откатить» или `zapret-combo restore`.

## Лицензия

MIT
