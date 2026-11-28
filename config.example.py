# -*- coding: utf-8 -*-
"""
Шаблон конфигурации.
Скопируйте: cp config.example.py config.py  — и заполните своими данными.
"""

# ==================== Telegram ====================

# Токен бота от @BotFather
BOT_TOKEN = "1234567890:AAxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"

# Telegram ID администратора — ТОЛЬКО он может управлять ботом
# (узнать свой ID можно у @userinfobot)
ADMIN_ID = 123456789

# ID чата/группы, куда отправляются бэкапы
# (добавьте бота в группу; ID можно узнать у @getidsbot)
BACKUP_CHAT_ID = -1001234567890

# ==================== Minecraft-сервер ====================

# Папка сервера (где лежит server.jar и папки миров)
SERVER_DIR = "/home/mc/server"

# Имя jar-файла сервера
JAR_FILE = "server.jar"

# Имя screen-сессии, в которой бот запускает сервер
SCREEN_SESSION = "mc"

# Аргументы запуска Java
JAVA_ARGS = "-Xms2G -Xmx4G"

# ==================== RCON ====================
# В server.properties должно быть:
#   enable-rcon=true
#   rcon.port=25575
#   rcon.password=ВАШ_ПАРОЛЬ

RCON_HOST = "127.0.0.1"
RCON_PORT = 25575
RCON_PASSWORD = "CHANGE_ME"

# Таймаут RCON-команд, секунд
RCON_TIMEOUT = 10

# ==================== Логи ====================

LOG_TAIL_LINES = 40

# ==================== Бэкапы ====================

# Интервал автобэкапа, минут
BACKUP_INTERVAL_MIN = 15

# Какие папки архивировать (миры)
WORLD_DIRS = ["world", "world_nether", "world_the_end"]

# Дополнительные папки сервера в бэкапе (например, папка config с конфигами модов).
# Отсутствующие папки пропускаются. Пустой список = бэкапить только миры.
BACKUP_EXTRA_DIRS = ["config"]

# Локальная папка хранения бэкапов
BACKUP_DIR = "/home/mc/backups"

# Сколько последних бэкапов хранить локально
BACKUP_KEEP = 5

# Максимальный размер файла для отправки в Telegram (лимит ботов — 50 МБ)
MAX_TG_UPLOAD_MB = 49

# ==================== Моды ====================

# Папка модов (пусто = SERVER_DIR/mods)
MODS_DIR = ""

# Лимит размера мода, МБ (Bot API не отдаёт боту файлы больше 20 МБ)
MAX_MOD_MB = 20

# ==================== Машина / Buildkite ====================

# Команда выключения самой машины (нужен sudo без пароля — см. README)
SHUTDOWN_CMD = "sudo -n shutdown -h now"

# Пользовательский API access token Buildkite (Personal settings → API Access Tokens,
# скоупы read_agents + write_agents). Агентный токен bkct_... для API НЕ подходит!
BUILDKITE_API_TOKEN = ""

# slug организации Buildkite (пусто = первая, доступная токену)
BUILDKITE_ORG = ""

# Имя агента для остановки (пусто = единственный / первый подключённый)
BUILDKITE_AGENT_NAME = ""
