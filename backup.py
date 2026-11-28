# -*- coding: utf-8 -*-
"""Бэкапы миров: создание tar.gz, ротация, отправка в Telegram-группу."""
import glob
import os
import tarfile
from datetime import datetime

import config
import mc_server
import rcon


def _flush_world():
    """Если сервер работает — отключить автосохранение и сбросить мир на диск."""
    if not mc_server.is_running():
        return
    try:
        rcon.rcon_command("save-off")
        # flush = дождаться полной записи чанков на диск; на больших мирах это долго
        rcon.rcon_command("save-all flush", timeout=max(60, config.RCON_TIMEOUT))
    except Exception as e:
        print("[backup] не удалось выполнить save-all (сервер без RCON?): %s" % e)


def _resume_world():
    """Включить автосохранение обратно."""
    if not mc_server.is_running():
        return
    try:
        rcon.rcon_command("save-on")
    except Exception:
        pass


def create_backup():
    """Создать tar.gz миров, вернуть путь к архиву."""
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    os.makedirs(config.BACKUP_DIR, exist_ok=True)
    path = os.path.join(config.BACKUP_DIR, "backup_%s.tar.gz" % timestamp)

    worlds = [w for w in config.WORLD_DIRS if os.path.isdir(os.path.join(config.SERVER_DIR, w))]
    if not worlds:
        raise FileNotFoundError(
            "В %s не найдено ни одной папки мира из: %s (проверьте SERVER_DIR и WORLD_DIRS в config.py)"
            % (config.SERVER_DIR, ", ".join(config.WORLD_DIRS))
        )

    _flush_world()
    try:
        with tarfile.open(path, "w:gz") as tar:
            for w in worlds:
                tar.add(os.path.join(config.SERVER_DIR, w), arcname=w)
    finally:
        _resume_world()

    rotate_old_backups()
    return path


def rotate_old_backups(keep=None):
    """Оставить только последние keep архивов."""
    keep = config.BACKUP_KEEP if keep is None else keep
    if keep <= 0:
        return
    files = sorted(glob.glob(os.path.join(config.BACKUP_DIR, "backup_*.tar.gz")))
    for old in files[:-keep]:
        try:
            os.remove(old)
        except OSError:
            pass


def send_backup_to_telegram(path):
    """Отправить архив в группу бэкапов через Bot API (multipart upload)."""
    import requests  # нужен только для отправки, локальные бэкапы работают и без него

    size_mb = os.path.getsize(path) / (1024 * 1024)
    if size_mb > config.MAX_TG_UPLOAD_MB:
        raise ValueError(
            "Размер бэкапа %.1f МБ превышает лимит Telegram (%d МБ).\n"
            "Файл сохранён локально: %s" % (size_mb, config.MAX_TG_UPLOAD_MB, path)
        )

    url = "https://api.telegram.org/bot%s/sendDocument" % config.BOT_TOKEN
    caption = (
        "💾 Бэкап мира\n"
        "🗓 %s\n"
        "📦 Размер: %.1f МБ"
        % (datetime.now().strftime("%d.%m.%Y %H:%M:%S"), size_mb)
    )
    with open(path, "rb") as f:
        resp = requests.post(
            url,
            data={"chat_id": config.BACKUP_CHAT_ID, "caption": caption},
            files={"document": f},
            timeout=600,
        )
    result = resp.json()
    if not result.get("ok"):
        raise RuntimeError("Telegram отклонил загрузку бэкапа: %s" % result)
    return result


def backup_now(send=True):
    """Создать бэкап и (опционально) отправить его в группу. Возвращает словарь с результатом."""
    path = create_backup()
    info = {"path": path, "sent": False, "error": None}
    if send:
        try:
            send_backup_to_telegram(path)
            info["sent"] = True
        except Exception as e:
            info["error"] = str(e)
    return info
