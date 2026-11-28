# -*- coding: utf-8 -*-
"""Управление модами: список, добавление .jar (из Telegram), удаление."""
import os
import re

import config


class ModsError(Exception):
    pass


def mods_dir():
    """Папка модов: config.MODS_DIR или SERVER_DIR/mods."""
    d = (getattr(config, "MODS_DIR", "") or "").strip()
    if not d:
        d = os.path.join(config.SERVER_DIR, "mods")
    return d


# имя файла мода: начинается с буквы/цифры, только безопасные символы, на конце .jar
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._\-()+\[\]]*\.jar$", re.IGNORECASE)


def _safe_name(filename):
    """Разрешить только чистое имя файла: без путей/разделителей, безопасные символы, .jar."""
    name = (filename or "").strip()
    if not name or name != os.path.basename(name.replace("\\", "/")):
        return None  # пути и разделители запрещены
    if not NAME_RE.match(name) or name.startswith("."):
        return None
    return name


def list_mods():
    d = mods_dir()
    if not os.path.isdir(d):
        return []
    return sorted(f for f in os.listdir(d) if os.path.isfile(os.path.join(d, f)))


def add_mod(data, filename):
    """Сохранить файл мода в папку mods. Возвращает (путь, был_ли_файл_уже_там)."""
    name = _safe_name(filename)
    if not name:
        raise ModsError(
            "Принимаю только .jar с обычным именем (латиница/цифры/._-()+[]) — «%s» не подходит"
            % (filename or "")
        )
    max_bytes = int(getattr(config, "MAX_MOD_MB", 20)) * 1024 * 1024
    if len(data) > max_bytes:
        raise ModsError(
            "Файл %s весит %.1f МБ — больше лимита %d МБ (ограничение Bot API на скачивание)"
            % (name, len(data) / (1024 * 1024), max_bytes // (1024 * 1024))
        )
    d = mods_dir()
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, name)
    existed = os.path.isfile(path)
    with open(path, "wb") as f:
        f.write(data)
    return path, existed


def delete_mod(filename):
    """Удалить мод из папки. Возвращает путь к удалённому файлу."""
    name = _safe_name(filename)
    if not name:
        raise ModsError("Некорректное имя файла: %r" % filename)
    path = os.path.join(mods_dir(), name)
    if not os.path.isfile(path):
        raise ModsError("Файл не найден: %s" % name)
    os.remove(path)
    return path


def mods_text():
    files = list_mods()
    d = mods_dir()
    if not files:
        return (
            "🧩 Папка модов пуста: %s\n\n"
            "📥 Чтобы добавить мод — просто пришлите файл .jar прямо в этот чат."
            % d
        )
    lines = ["🧩 Моды (%d шт.), папка %s:" % (len(files), d)]
    total = 0
    for f in files:
        size = os.path.getsize(os.path.join(d, f))
        total += size
        lines.append("• %s (%.1f КБ)" % (f, size / 1024))
    lines.append("Всего: %.1f МБ" % (total / (1024 * 1024)))
    lines.append("\n📥 Добавить мод: пришлите файл .jar в чат.\n🔄 После изменения модов нужен рестарт сервера.")
    return "\n".join(lines)
