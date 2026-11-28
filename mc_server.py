# -*- coding: utf-8 -*-
"""Управление Minecraft-сервером: screen-сессия, старт/стоп/рестарт, логи, RCON-команды."""
import os
import re
import shutil
import subprocess
import time

import config
import rcon

# Ники Minecraft: 3-16 символов, латиница, цифры, подчёркивание
NICK_RE = re.compile(r"^[A-Za-z0-9_]{3,16}$")


# ==================== screen ====================

def _screen_output():
    try:
        p = subprocess.run(["screen", "-ls"], capture_output=True, text=True, timeout=10)
        return (p.stdout or "") + (p.stderr or "")
    except FileNotFoundError:
        return ""
    except subprocess.TimeoutExpired:
        return ""


def is_running():
    """True, если screen-сессия сервера существует."""
    pattern = r"\d+\." + re.escape(config.SCREEN_SESSION) + r"(?=\s|$)"
    return re.search(pattern, _screen_output()) is not None


# ==================== старт / стоп / рестарт ====================

def start():
    if is_running():
        return "ℹ️ Сервер уже запущен."
    if shutil.which("screen") is None:
        return "❌ Утилита screen не установлена (apt install screen)."
    if shutil.which("java") is None:
        return "❌ Java не найдена в PATH (установите JDK/JRE)."
    if not os.path.isdir(config.SERVER_DIR):
        return "❌ Папка сервера не найдена: %s\nПроверьте SERVER_DIR в config.py" % config.SERVER_DIR
    jar = os.path.join(config.SERVER_DIR, config.JAR_FILE)
    if not os.path.isfile(jar):
        return "❌ Не найден файл сервера: %s\nПроверьте JAR_FILE в config.py" % jar

    cmd = 'cd "%s" && java %s -jar "%s" nogui' % (config.SERVER_DIR, config.JAVA_ARGS, config.JAR_FILE)
    subprocess.run(
        ["screen", "-dmS", config.SCREEN_SESSION, "bash", "-c", cmd],
        check=True, timeout=15,
    )
    time.sleep(3)
    if not is_running():
        return "❌ Не удалось запустить: screen-сессия сразу завершилась.\nПроверьте JAVA_ARGS/JAR_FILE и логи сервера."
    return "🟢 Запускаю сервер (полная загрузка обычно занимает 1-2 минуты).\nЧерез минуту нажмите «Статус» или «Игроки»."


def stop():
    if not is_running():
        return "ℹ️ Сервер не запущен."
    sent = False
    try:
        # корректная остановка через RCON (сервер сам сохранит мир)
        rcon.rcon_command("stop")
        sent = True
    except Exception:
        pass
    if not sent:
        # резервный путь — команда прямо в консоль screen
        try:
            subprocess.run(
                ["screen", "-S", config.SCREEN_SESSION, "-X", "stuff", "stop\n"],
                check=True, timeout=10,
            )
        except Exception as e:
            return "❌ Не удалось отправить команду остановки: %s" % e
    for _ in range(120):
        if not is_running():
            return "🔴 Сервер остановлен (мир сохранён)."
        time.sleep(1)
    return "⚠️ Сервер не завершился за 2 минуты. Проверьте вручную: screen -ls"


def restart():
    parts = []
    if is_running():
        parts.append(stop())
        for _ in range(90):
            if not is_running():
                break
            time.sleep(1)
    parts.append(start())
    return "\n".join(parts)


# ==================== статус / игроки ====================

def status():
    if not is_running():
        return "🔴 Сервер выключен (screen-сессии нет)."
    out = ["🟢 Сервер запущен (screen-сессия: %s)." % config.SCREEN_SESSION]
    try:
        out.append("👥 " + rcon.rcon_command("list").strip())
    except Exception:
        out.append("⚠️ RCON пока не отвечает — вероятно, сервер ещё загружается.")
    return "\n".join(out)


def players_text():
    if not is_running():
        return "🔴 Сервер выключен — игроков нет."
    try:
        return "👥 " + rcon.rcon_command("list").strip()
    except Exception as e:
        return "⚠️ RCON не отвечает: %s\nВозможно, сервер ещё грузится." % e


# ==================== OP и консоль ====================

def op(nick):
    nick = (nick or "").strip()
    if not NICK_RE.match(nick):
        return "❌ Ник должен быть 3-16 символов: латинские буквы, цифры, подчёркивание."
    if not is_running():
        return "🔴 Сервер выключен — выдать OP можно только на запущенном сервере."
    try:
        answer = rcon.rcon_command("op " + nick).strip()
    except Exception as e:
        return "❌ Ошибка RCON: %s" % e
    return "✅ " + (answer or "Команда отправлена: op %s" % nick)


def run_command(cmd):
    if not is_running():
        return "🔴 Сервер выключен — команду отправить некуда."
    try:
        answer = rcon.rcon_command(cmd).strip()
    except Exception as e:
        return "❌ Ошибка RCON: %s" % e
    return answer or "✅ Команда выполнена (пустой ответ)."


# ==================== логи ====================

def tail_logs(n=None):
    """Последние n строк logs/latest.log (читает файл с конца)."""
    n = n or config.LOG_TAIL_LINES
    path = os.path.join(config.SERVER_DIR, "logs", "latest.log")
    if not os.path.isfile(path):
        return "Файл логов не найден: %s" % path
    with open(path, "rb") as f:
        f.seek(0, 2)
        size = f.tell()
        block = 8192
        data = b""
        while size > 0 and data.count(b"\n") <= n:
            step = min(block, size)
            size -= step
            f.seek(size)
            data = f.read(step) + data
    lines = data.decode("utf-8", errors="replace").splitlines()[-n:]
    return "\n".join(lines) or "Лог пуст."


# ==================== выключение машины ====================

def shutdown_machine():
    """
    Выключить саму машину, где крутятся Minecraft и бот.
    Выполняет команду из config.SHUTDOWN_CMD (по умолчанию sudo -n shutdown -h now).
    Для работы нужен sudo без пароля — строка sudoers описана в README.
    """
    import shlex
    cmd = (getattr(config, "SHUTDOWN_CMD", "") or "").strip()
    if not cmd:
        return "⚠️ SHUTDOWN_CMD не задан в config.py — команда выключения не выполнена."
    try:
        p = subprocess.run(shlex.split(cmd), capture_output=True, text=True, timeout=10)
        if p.returncode != 0:
            return (
                "❌ Команда выключения завершилась с ошибкой (код %d):\n%s\n\n"
                "Настройте sudo без пароля по README (строка sudoers) и повторите."
                % (p.returncode, ((p.stderr or "") + (p.stdout or "")).strip()[:300])
            )
    except subprocess.TimeoutExpired:
        # если shutdown уже сработал, команда может не вернуть управление — считаем успехом
        pass
    except FileNotFoundError as e:
        return "❌ Команда не найдена: %s" % e
    return (
        "💥 Команда выключения машины выполнена: %s\n"
        "Мир сохранён, сервер и бот сейчас отключатся." % cmd
    )
