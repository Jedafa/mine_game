# -*- coding: utf-8 -*-
"""
Telegram-бот управления Minecraft-сервером.

Возможности (доступны ТОЛЬКО администратору из config.ADMIN_ID, все действия — инлайн-кнопки):
  • статус сервера, старт / стоп / рестарт (через screen)
  • список игроков (через RCON)
  • последние строки логов
  • выдача OP
  • ручной бэкап миров и папки config
  • произвольная консольная команда
  • управление модами: загрузка .jar в папку mods, список, удаление
  • остановка агента Buildkite и выключение самой машины
Автобэкап миров и папки config каждые BACKUP_INTERVAL_MIN минут с отправкой в группу BACKUP_CHAT_ID.

Запуск: python3 bot.py
"""
import html
import logging
import os
import re
import threading
import time
import traceback

try:
    import telebot
    from telebot import types
except ImportError:
    raise SystemExit(
        "Не установлена библиотека pyTelegramBotAPI.\nВыполните: pip install -r requirements.txt"
    )

try:
    import config
except ImportError:
    raise SystemExit(
        "Нет файла config.py — скопируйте config.example.py в config.py и заполните своими данными."
    )

import backup
import buildkite
import mc_server
import mods_manager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(), logging.FileHandler("bot.log", encoding="utf-8")],
)
log = logging.getLogger("mcbot")

bot = telebot.TeleBot(config.BOT_TOKEN, parse_mode="HTML")

MENU_TEXT = "🛠 <b>Панель управления Minecraft-сервером</b>\nВыберите действие:"
NICK_RE = re.compile(r"^[A-Za-z0-9_]{3,16}$")


# ==================== клавиатура и утилиты ====================

def main_kb():
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("📊 Статус", callback_data="srv:status"),
        types.InlineKeyboardButton("👥 Игроки", callback_data="srv:players"),
    )
    kb.add(
        types.InlineKeyboardButton("🟢 Старт", callback_data="srv:start"),
        types.InlineKeyboardButton("🔴 Стоп", callback_data="srv:stop"),
    )
    kb.add(
        types.InlineKeyboardButton("🔄 Рестарт", callback_data="srv:restart"),
        types.InlineKeyboardButton("📜 Логи", callback_data="srv:logs"),
    )
    kb.add(
        types.InlineKeyboardButton("⚙️ Выдать OP", callback_data="srv:op"),
        types.InlineKeyboardButton("💾 Бэкап сейчас", callback_data="srv:backup"),
    )
    kb.add(
        types.InlineKeyboardButton("🧩 Моды", callback_data="srv:mods"),
        types.InlineKeyboardButton("🖥 Машина", callback_data="srv:power"),
    )
    kb.add(types.InlineKeyboardButton("⌨️ Консольная команда", callback_data="srv:cmd"))
    return kb


MODS_CACHE = {}  # chat_id -> список имён файлов модов (для кнопок удаления)


def mods_kb():
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton("📋 Список", callback_data="mods:list"),
        types.InlineKeyboardButton("🗑 Удалить", callback_data="mods:del"),
    )
    kb.add(types.InlineKeyboardButton("⬅️ Назад", callback_data="mods:back"))
    return kb


def power_kb():
    kb = types.InlineKeyboardMarkup(row_width=1)
    kb.add(
        types.InlineKeyboardButton("📋 Агенты Buildkite", callback_data="bk:list"),
        types.InlineKeyboardButton("⏹ Стоп агент", callback_data="bk:stop"),
    )
    kb.add(types.InlineKeyboardButton("⏹⏹ Стоп агент принудительно", callback_data="bk:stopf"))
    kb.add(types.InlineKeyboardButton("💥 Выключить машину", callback_data="power:ask"))
    kb.add(types.InlineKeyboardButton("⬅️ Назад", callback_data="power:back"))
    return kb


def confirm_kb(cb_yes, label, cancel_cb="power:back"):
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(
        types.InlineKeyboardButton(label, callback_data=cb_yes),
        types.InlineKeyboardButton("❌ Отмена", callback_data=cancel_cb),
    )
    return kb


def mods_del_kb(chat_id):
    files = mods_manager.list_mods()
    MODS_CACHE[chat_id] = files
    kb = types.InlineKeyboardMarkup(row_width=1)
    for i, f in enumerate(files):
        label = f if len(f) <= 40 else f[:37] + "…"
        kb.add(types.InlineKeyboardButton("🗑 " + label, callback_data="moddel:%d" % i))
    kb.add(types.InlineKeyboardButton("⬅️ Назад", callback_data="mods:back"))
    return kb


def power_text():
    return (
        "🖥 <b>Машина и агент Buildkite</b>\n\n"
        "⏹ Стоп агент — мягкая остановка агента Buildkite "
        "(останавливается только процесс агента, машина продолжает работать).\n"
        "⏹⏹ принудительно — то же, но с прерыванием текущей задачи агента.\n\n"
        "💥 Выключить машину — сохранит мир Minecraft и выключит сам компьютер "
        "(команда SHUTDOWN_CMD; для работы нужен sudo без пароля — см. README).\n\n"
        "Для кнопок агента нужен пользовательский API access token Buildkite в config.py "
        "(bkct_… — агентный токен кластера, для API он не подходит)."
    )


def set_panel(chat_id, message_id, text, kb=None):
    """Обновить текст панели. Если текст не изменился или стал слишком длинным — не падать."""
    kb = kb or main_kb()
    try:
        bot.edit_message_text(text, chat_id, message_id, reply_markup=kb)
    except Exception as e:
        if "message is not modified" in str(e):
            return
        try:
            bot.send_message(chat_id, text, reply_markup=kb)
        except Exception:
            log.error("Не удалось обновить панель: %s", e)


def is_admin(user):
    return bool(user) and user.id == config.ADMIN_ID


def code_block(text, limit=3500):
    """Экранированный текст для <pre>, обрезанный по длине."""
    text = html.escape(text)
    if len(text) > limit:
        text = "…\n" + text[-limit:]
    return text


# ==================== команды ====================

@bot.message_handler(commands=["start", "menu", "panel"])
def cmd_menu(m):
    if not is_admin(m.from_user):
        bot.reply_to(m, "⛔ Панель доступна только администратору бота.")
        return
    bot.send_message(m.chat.id, MENU_TEXT, reply_markup=main_kb())


@bot.message_handler(commands=["help"])
def cmd_help(m):
    if not is_admin(m.from_user):
        return
    bot.send_message(
        m.chat.id,
        "Команды: /menu — открыть панель управления.\n\n"
        "• Автобэкап миров и папки config каждые %d минут уходит в группу бэкапов, локально хранятся последние %d (%s).\n"
        "• Моды: пришлите файл .jar прямо в чат — я положу его в папку mods; список и удаление — через панель.\n"
        "• Машина: остановка агента Buildkite и полное выключение сервера (с сохранением мира)."
        % (config.BACKUP_INTERVAL_MIN, config.BACKUP_KEEP, config.BACKUP_DIR),
    )


# ==================== инлайн-кнопки ====================

@bot.callback_query_handler(func=lambda cb: True)
def on_callback(cb):
    if not is_admin(cb.from_user):
        bot.answer_callback_query(cb.id, "⛔ Только для администратора", show_alert=True)
        return

    chat_id = cb.message.chat.id
    msg_id = cb.message.message_id
    data = cb.data
    bot.clear_step_handler_by_chat_id(chat_id)  # сброс незавершённых «введите ник…»

    if data == "srv:status":
        bot.answer_callback_query(cb.id, "Проверяю статус...")
        set_panel(chat_id, msg_id, mc_server.status())

    elif data == "srv:players":
        bot.answer_callback_query(cb.id, "Запрашиваю список игроков...")
        set_panel(chat_id, msg_id, mc_server.players_text())

    elif data == "srv:start":
        bot.answer_callback_query(cb.id, "Запускаю сервер...")
        set_panel(chat_id, msg_id, "⏳ Запускаю сервер...")
        set_panel(chat_id, msg_id, mc_server.start())

    elif data == "srv:stop":
        bot.answer_callback_query(cb.id, "Останавливаю сервер...")
        set_panel(chat_id, msg_id, "⏳ Останавливаю сервер (сохраняю мир)...")
        set_panel(chat_id, msg_id, mc_server.stop())

    elif data == "srv:restart":
        bot.answer_callback_query(cb.id, "Перезапускаю сервер...")
        set_panel(chat_id, msg_id, "⏳ Перезапускаю сервер...")
        set_panel(chat_id, msg_id, mc_server.restart())

    elif data == "srv:logs":
        bot.answer_callback_query(cb.id, "Читаю логи...")
        bot.send_message(
            chat_id,
            "📜 <b>Последние %d строк логов:</b>\n<pre>%s</pre>"
            % (config.LOG_TAIL_LINES, code_block(mc_server.tail_logs())),
        )

    elif data == "srv:op":
        bot.answer_callback_query(cb.id)
        prompt = bot.send_message(chat_id, "⚙️ Пришлите ник игрока, которому выдать OP:")
        bot.register_next_step_handler(prompt, process_op_nick)

    elif data == "srv:cmd":
        bot.answer_callback_query(cb.id)
        prompt = bot.send_message(
            chat_id, "⌨️ Пришлите консольную команду (без слэша), например: say Привет"
        )
        bot.register_next_step_handler(prompt, process_console_cmd)

    elif data == "srv:backup":
        bot.answer_callback_query(cb.id, "Создаю бэкап...")
        set_panel(chat_id, msg_id, "⏳ Создаю бэкап миров и конфигов, отправляю в группу...")
        try:
            info = backup.backup_now(send=True)
            if info["sent"]:
                text = "💾 Бэкап готов и отправлен в группу ✅\nЛокально: <code>%s</code>" % info["path"]
            else:
                text = "💾 Бэкап создан: <code>%s</code>\n⚠️ В Telegram не отправлен: %s" % (
                    info["path"], info["error"])
        except Exception as e:
            text = "❌ Ошибка бэкапа: %s" % e
        set_panel(chat_id, msg_id, text)

    elif data == "srv:mods":
        bot.answer_callback_query(cb.id, "Моды...")
        set_panel(chat_id, msg_id, mods_manager.mods_text(), kb=mods_kb())

    elif data == "mods:list":
        bot.answer_callback_query(cb.id, "Обновляю список...")
        set_panel(chat_id, msg_id, mods_manager.mods_text(), kb=mods_kb())

    elif data == "mods:del":
        bot.answer_callback_query(cb.id)
        kb = mods_del_kb(chat_id)
        if not MODS_CACHE.get(chat_id):
            set_panel(
                chat_id, msg_id,
                "🧩 Папка модов пуста — удалять нечего.\n\n" + mods_manager.mods_text(),
                kb=mods_kb(),
            )
        else:
            set_panel(chat_id, msg_id, "🗑 Выберите мод для удаления:", kb=kb)

    elif data.startswith("moddel:"):
        bot.answer_callback_query(cb.id)
        idx = int(data.split(":", 1)[1])
        files = MODS_CACHE.get(chat_id) or mods_manager.list_mods()
        if 0 <= idx < len(files):
            set_panel(
                chat_id, msg_id,
                "❓ Удалить мод <b>%s</b>?" % html.escape(files[idx]),
                kb=confirm_kb("moddelyes:%d" % idx, "✅ Да, удалить", cancel_cb="mods:del"),
            )
        else:
            set_panel(chat_id, msg_id, "Список устарел — нажмите «🗑 Удалить» заново.", kb=mods_kb())

    elif data.startswith("moddelyes:"):
        bot.answer_callback_query(cb.id, "Удаляю...")
        idx = int(data.split(":", 1)[1])
        files = MODS_CACHE.get(chat_id) or mods_manager.list_mods()
        if 0 <= idx < len(files):
            try:
                mods_manager.delete_mod(files[idx])
                text = (
                    "✅ Мод удалён: <b>%s</b>\n🔄 Чтобы он исчез из игры, сделайте 🔄 Рестарт сервера."
                    % html.escape(files[idx])
                )
            except mods_manager.ModsError as e:
                text = "❌ %s" % e
        else:
            text = "Список устарел — нажмите «🗑 Удалить» заново."
        set_panel(chat_id, msg_id, text, kb=mods_kb())

    elif data == "srv:power":
        bot.answer_callback_query(cb.id, "Машина...")
        set_panel(chat_id, msg_id, power_text(), kb=power_kb())

    elif data == "bk:list":
        bot.answer_callback_query(cb.id, "Запрашиваю агентов Buildkite...")
        set_panel(chat_id, msg_id, buildkite.agents_text(), kb=power_kb())

    elif data == "bk:stop":
        bot.answer_callback_query(cb.id)
        set_panel(
            chat_id, msg_id,
            "⏹ Мягко остановить агент Buildkite?\nМашина при этом НЕ выключается.",
            kb=confirm_kb("bk:stopok", "⏹ Да, остановить агента"),
        )

    elif data == "bk:stopf":
        bot.answer_callback_query(cb.id)
        set_panel(
            chat_id, msg_id,
            "⏹⏹ Принудительно остановить агент Buildkite?\nТекущая задача агента будет прервана.",
            kb=confirm_kb("bk:stopfok", "⏹⏹ Да, принудительно"),
        )

    elif data in ("bk:stopok", "bk:stopfok"):
        bot.answer_callback_query(cb.id, "Отправляю команду...")
        set_panel(chat_id, msg_id, "⏳ Отправляю команду агенту Buildkite...", kb=power_kb())
        try:
            result = buildkite.stop_agent(force=(data == "bk:stopfok"))
        except buildkite.BuildkiteError as e:
            result = "❌ " + str(e)
        set_panel(chat_id, msg_id, result + "\n\nСтатус: кнопка «📋 Агенты Buildkite».", kb=power_kb())

    elif data == "power:ask":
        bot.answer_callback_query(cb.id)
        set_panel(
            chat_id, msg_id,
            "💥⚠️ <b>Выключить машину целиком?</b>\n\n"
            "Minecraft-сервер будет остановлен с сохранением мира,\n"
            "бот и сама машина выключатся.\n"
            "Включить обратно можно только через панель хостинга / кнопку питания.",
            kb=confirm_kb("power:yes", "💥 Да, выключить машину"),
        )

    elif data == "power:yes":
        bot.answer_callback_query(cb.id, "Выключаю...")
        set_panel(chat_id, msg_id, "⏳ Останавливаю Minecraft-сервер (сохранение мира)...", kb=main_kb())
        try:
            mc_result = mc_server.stop()
        except Exception as e:
            mc_result = "❌ %s" % e
        set_panel(chat_id, msg_id, mc_result + "\n\n⏳ Выполняю выключение машины...", kb=main_kb())
        result = mc_server.shutdown_machine()
        try:
            bot.send_message(config.BACKUP_CHAT_ID, "💥 Машина выключается через бота.\n%s" % mc_result)
        except Exception:
            log.warning("Не удалось уведомить группу бэкапов о выключении")
        set_panel(chat_id, msg_id, result, kb=main_kb())

    elif data in ("mods:back", "power:back"):
        bot.answer_callback_query(cb.id)
        set_panel(chat_id, msg_id, MENU_TEXT)

    else:
        bot.answer_callback_query(cb.id, "Неизвестное действие")


# ==================== ввод ника и команды (следующее сообщение) ====================

def process_op_nick(m):
    if not is_admin(m.from_user):
        return
    nick = (m.text or "").strip()
    if nick.startswith("/"):
        bot.send_message(m.chat.id, MENU_TEXT, reply_markup=main_kb())
        return
    if not NICK_RE.match(nick):
        bot.send_message(
            m.chat.id,
            "❌ Это не похоже на ник Minecraft (3-16 символов: латиница, цифры, _).\n"
            "Нажмите «Выдать OP» и попробуйте снова.",
            reply_markup=main_kb(),
        )
        return
    result = mc_server.op(nick)
    bot.send_message(m.chat.id, "⚙️ Результат:\n<pre>%s</pre>" % code_block(result), reply_markup=main_kb())


def process_console_cmd(m):
    if not is_admin(m.from_user):
        return
    cmd = (m.text or "").strip()
    if cmd.startswith("/"):
        bot.send_message(m.chat.id, MENU_TEXT, reply_markup=main_kb())
        return
    if not cmd:
        return
    bot.send_message(m.chat.id, "⌨️ Выполняю: <code>%s</code>" % html.escape(cmd))
    result = mc_server.run_command(cmd)
    bot.send_message(m.chat.id, "⌨️ Ответ сервера:\n<pre>%s</pre>" % code_block(result), reply_markup=main_kb())


# ==================== моды: приём .jar файлов ====================

@bot.message_handler(content_types=["document"])
def on_document(m):
    """Файл .jar от админа → сохранить в папку mods."""
    if not is_admin(m.from_user):
        bot.reply_to(m, "⛔ Файлы принимает только администратор бота.")
        return
    doc = m.document
    name = doc.file_name or ""
    max_mb = int(getattr(config, "MAX_MOD_MB", 20))
    if not name.lower().endswith(".jar"):
        bot.reply_to(m, "ℹ️ Файлы я принимаю только для папки mods — пришлите .jar.")
        return
    if (doc.file_size or 0) > max_mb * 1024 * 1024:
        bot.reply_to(m, "❌ Файл больше %d МБ — Telegram не даст мне его скачать (лимит Bot API)." % max_mb)
        return
    bot.send_message(
        m.chat.id,
        "⏳ Скачиваю <code>%s</code> (%.1f КБ)..." % (html.escape(name), (doc.file_size or 0) / 1024),
    )
    try:
        f = bot.get_file(doc.file_id)
        data = bot.download_file(f.file_path)
        path, existed = mods_manager.add_mod(data, name)
        bot.send_message(
            m.chat.id,
            "%s мод <b>%s</b> (%.1f КБ) в папку mods.\n"
            "🔄 Чтобы мод заработал, сделайте 🔄 Рестарт сервера."
            % ("♻️ Обновлён" if existed else "✅ Добавлен", html.escape(os.path.basename(path)), len(data) / 1024),
            reply_markup=main_kb(),
        )
        log.info("Мод %s (%s)", os.path.basename(path), "обновлён" if existed else "добавлен")
    except mods_manager.ModsError as e:
        bot.send_message(m.chat.id, "❌ %s" % e, reply_markup=main_kb())
    except Exception as e:
        log.error("Ошибка добавления мода: %s", e)
        bot.send_message(m.chat.id, "❌ Не удалось сохранить мод: %s" % e, reply_markup=main_kb())


# ==================== автобэкап ====================

def backup_loop():
    interval = max(1, int(config.BACKUP_INTERVAL_MIN)) * 60
    log.info(
        "Автобэкап включён: каждые %d мин, миры: %s, доп. папки: %s, папка бэкапов: %s, чат: %s",
        config.BACKUP_INTERVAL_MIN, ", ".join(config.WORLD_DIRS),
        ", ".join(getattr(config, "BACKUP_EXTRA_DIRS", []) or []) or "нет",
        config.BACKUP_DIR, config.BACKUP_CHAT_ID,
    )
    time.sleep(10)  # небольшой отступ после старта бота
    while True:
        time.sleep(interval)
        try:
            info = backup.backup_now(send=True)
            log.info("Бэкап: %s (отправлен: %s, ошибка: %s)", info["path"], info["sent"], info["error"])
        except Exception as e:
            log.error("Ошибка автобэкапа: %s\n%s", e, traceback.format_exc())
            try:
                bot.send_message(config.BACKUP_CHAT_ID, "⚠️ Ошибка автобэкапа: %s" % e)
            except Exception:
                log.error("Не удалось отправить уведомление об ошибке в группу бэкапов")


# ==================== запуск ====================

def main():
    log.info(
        "Старт бота. Админ: %s | Группа бэкапов: %s | Папка сервера: %s | Сессия screen: %s",
        config.ADMIN_ID, config.BACKUP_CHAT_ID, config.SERVER_DIR, config.SCREEN_SESSION,
    )
    threading.Thread(target=backup_loop, daemon=True).start()
    bot.infinity_polling(skip_pending=True, timeout=25, long_polling_timeout=25)


if __name__ == "__main__":
    main()
