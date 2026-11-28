# MINECONTROL — Telegram-бот управления Minecraft-сервером

Телеграм-бот для управления Minecraft-сервером прямо из Telegram. Все действия — через
инлайн-кнопки, доступ есть **только у администратора** (по `ADMIN_ID` из конфига).
Каждые 15 минут бот сам делает бэкап миров и папки конфигов и отправляет архив в Telegram-группу.

## Возможности (инлайн-кнопки)

| Кнопка | Что делает |
| --- | --- |
| 📊 Статус | Запущен ли сервер, RCON отвечает, кто онлайн |
| 👥 Игроки | Список игроков (`list` через RCON) |
| 🟢 Старт | Запускает сервер в screen-сессии |
| 🔴 Стоп | Корректная остановка через RCON `stop` (мир сохраняется) |
| 🔄 Рестарт | Стоп + Старт |
| 📜 Логи | Последние 40 строк `logs/latest.log` |
| ⚙️ Выдать OP | Вводите ник — бот выполняет `op <ник>` |
| 💾 Бэкап сейчас | Немедленный бэкап миров и папки config + отправка в группу |
| 🧩 Моды | Папка `mods`: список, удаление; добавить мод — пришлите `.jar` файлом в чат |
| 🖥 Машина | Агенты Buildkite (список, мягкая/принудительная остановка) и полное выключение машины |
| ⌨️ Консольная команда | Любая команда сервера (например `say Привет`, `time set day`) |

Автоматика: **автобэкап миров и папки config каждые 15 минут** → архив `.tar.gz` отправляется в Telegram-группу,
локально хранятся последние 5 бэкапов.

## Как это работает

- **Старт/стоп** — бот управляет screen-сессией: `screen -dmS mc java -Xms2G -Xmx4G -jar server.jar nogui`.
  Не запускайте сервер в своей screen-сессии с другим именем — пусть сервер стартует самим ботом (или назовите свою сессию так же, как `SCREEN_SESSION`).
- **Команды** (`list`, `op`, `say`, `stop`, `save-all` и т.д.) — через **RCON**.
- **Бэкап** — если сервер работает: `save-off` → `save-all flush` → архивация миров и папок
  из `BACKUP_EXTRA_DIRS` (по умолчанию `config` — конфиги модов) → `save-on`;
  если выключен — просто архивация. Затем архив уходит в Telegram-группу.

## Требования

- Linux с `screen`, Java (та же машина, где работает Minecraft-сервер)
- Python 3.8+
- pip-пакеты из `requirements.txt`

## Настройка server.properties

Добавьте/измените в `server.properties` (затем перезапустите сервер):

```properties
enable-rcon=true
rcon.port=25575
rcon.password=ВАШ_СЕКРЕТНЫЙ_ПАРОЛЬ
```

Пароль из `rcon.password` впишите в `config.py` → `RCON_PASSWORD`.

## Установка

```bash
git clone https://github.com/Jedafa/mine_game.git
cd mine_game
pip3 install -r requirements.txt
cp config.example.py config.py
nano config.py   # заполните: BOT_TOKEN, ADMIN_ID, BACKUP_CHAT_ID, SERVER_DIR, JAR_FILE, RCON_PASSWORD, BACKUP_DIR
python3 bot.py
```

Что заполнить в `config.py`:

| Поле | Описание |
| --- | --- |
| `BOT_TOKEN` | Токен бота от @BotFather |
| `ADMIN_ID` | Ваш Telegram ID (узнать: @userinfobot) — только вы сможете управлять |
| `BACKUP_CHAT_ID` | ID группы для бэкапов (бот должен быть добавлен в группу) |
| `SERVER_DIR` | Папка сервера (где `server.jar`, папки `world`, `logs`) |
| `JAR_FILE` | Имя jar-файла (`server.jar`, `paper-1.20.4.jar`, ...) |
| `SCREEN_SESSION` | Имя screen-сессии (по умолчанию `mc`) |
| `JAVA_ARGS` | Например `-Xms2G -Xmx4G` под вашу память |
| `RCON_PASSWORD` | Тот же, что `rcon.password` в server.properties |
| `BACKUP_DIR` | Куда складывать локальные бэкапы |
| `WORLD_DIRS` | Какие папки архивировать (по умолчанию `world`, `world_nether`, `world_the_end`) |
| `BACKUP_EXTRA_DIRS` | Дополнительные папки в бэкапе (по умолчанию `config` — конфиги модов) |
| `BACKUP_INTERVAL_MIN` | Интервал автобэкапа (по умолчанию 15 минут) |
| `BACKUP_KEEP` | Сколько последних бэкапов хранить локально (по умолчанию 5) |
| `MODS_DIR` | Папка модов (пусто = `SERVER_DIR/mods`) |
| `SHUTDOWN_CMD` | Команда выключения машины (по умолчанию `sudo -n shutdown -h now`) |
| `BUILDKITE_API_TOKEN` | Пользовательский API access token Buildkite (`read_agents` + `write_agents`) |
| `BUILDKITE_ORG` | slug организации (пусто = первая доступная токену) |
| `BUILDKITE_AGENT_NAME` | Имя агента (пусто = единственный/первый подключённый) |

Важно: добавьте бота в группу бэкапов, иначе отправка архива не сработает.

## Запуск как службы (systemd, необязательно)

```ini
# /etc/systemd/system/mcbot.service
[Unit]
Description=Minecraft Telegram Bot
After=network.target

[Service]
WorkingDirectory=/opt/mine_game
ExecStart=/usr/bin/python3 bot.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now mcbot
journalctl -u mcbot -f   # смотреть логи бота
```

## Про бэкапы и лимиты Telegram

- В архив попадают миры (`WORLD_DIRS`) и папки конфигов (`BACKUP_EXTRA_DIRS`, по умолчанию `config`).
  Можно дописать туда что угодно относительно `SERVER_DIR`, например `["config", "kubejs"]`.

- Telegram ограничивает загрузку файлов для ботов **50 МБ**. Если мир больше, архив не отправится:
  бот сообщит об этом в группу, а файл останется локально в `BACKUP_DIR`.
- Локально хранятся последние `BACKUP_KEEP` архивов, старые удаляются.
- Регион-файлы Minecraft уже сжаты, так что `.tar.gz` почти не уменьшает их размер —
  это нормально.
- Если мир большой и не влезает в Telegram, рассмотрите выгрузку на облако — могу переделать под rsync/rclone/S3.

## Моды

- **Добавить**: пришлите файл `.jar` прямо в чат бота (до 20 МБ — ограничение Telegram Bot API).
  Бот скачает файл и положит в папку модов (`SERVER_DIR/mods` или `MODS_DIR`).
  Если мод с таким именем уже есть — он будет заменён (обновление).
- **Список/удаление**: панель «🧩 Моды» → «📋 Список» / «🗑 Удалить» (удаление — с подтверждением).
- После изменения модов сделайте 🔄 Рестарт сервера.

## Выключение машины и агент Buildkite

Панель «🖥 Машина»:

- **📋 Агенты Buildkite** — список подключённых агентов (имя, hostname, состояние).
- **⏹ Стоп агент / ⏹⏹ принудительно** — `PUT /organizations/{org}/agents/{id}/stop`
  (Buildkite Agents REST API, параметр `force`). Важно: останавливается **только процесс
  агента Buildkite, а не машина**.
- **💥 Выключить машину** — двойное подтверждение; бот останавливает Minecraft-сервер
  (мир сохраняется), затем выполняет `SHUTDOWN_CMD`. Бот и машина выключаются.
  Включить обратно — через панель хостинга / кнопку питания.

### Токен Buildkite

Для кнопок агента нужен **пользовательский API access token**:
buildkite.com → Personal settings → API Access Tokens → Create new token,
скоупы `read_agents` + `write_agents` → вставить в `config.py` → `BUILDKITE_API_TOKEN`.

⚠️ Токен с префиксом `bkct_` — это **агентный токен кластера** (им агент подключается к
Buildkite). REST API остановки агентов его не принимает: при нажатии кнопок бот сам
подскажет, что нужен пользовательский токен.

### sudo без пароля (для выключения машины)

Бот не должен запускаться от root. Разрешите ему выключение через sudoers —
создайте `/etc/sudoers.d/mcbot` (замените `mc` на пользователя, от которого работает бот):

```
mc ALL=(root) NOPASSWD: /usr/sbin/shutdown, /usr/sbin/reboot, /sbin/shutdown, /sbin/reboot
```

```bash
sudo chmod 440 /etc/sudoers.d/mcbot
sudo -n shutdown -h +0.01   # проверка: должно сработать без запроса пароля
```

## Безопасность

- Команды бота работают только для `ADMIN_ID`; всем остальным — отказ.
- `config.py` добавлен в `.gitignore` и **не публикуется** в репозитории (в репозитории лежит шаблон `config.example.py`).
- Если токен бота «утёк» — сбросьте его у @BotFather (/revoke) и обновите `config.py`.
- Кнопка «Консольная команда» позволяет выполнить любую команду сервера — это по дизайну (только для вас).

## Структура проекта

```
mine_game/
├── bot.py            # главный файл: панель с инлайн-кнопками, автобэкап, моды, машина
├── mc_server.py      # старт/стоп (screen), статус, игроки, OP, логи, выключение машины
├── rcon.py           # минимальный RCON-клиент без зависимостей
├── backup.py         # создание tar.gz, ротация, отправка в Telegram
├── mods_manager.py   # папка mods: список, добавление .jar, удаление
├── buildkite.py      # Agents REST API: список агентов, остановка
├── config.py         # ваш конфиг (в git не попадает)
├── config.example.py # шаблон конфига
├── requirements.txt
└── README.md
```
