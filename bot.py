# -*- coding: utf-8 -*-
"""
Telegram-бот управления Minecraft-сервером.

Возможности (доступны ТОЛЬКО администратору из config.ADMIN_ID, все действия — инлайн-кнопки):
  • статус сервера, старт / стоп / рестарт (через screen)
  • список игроков (через RCON)
  • последние строки логов
  • выдача OP
  • ручной бэкап миров
  • произвольная консольная команда
Автобэкап миров каждые BACKUP_INTERVAL_MIN минут с отправкой в группу BACKUP_CHAT_ID.

Запуск: python3 bot.py
"""
import html
import logging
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
import mc_server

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
    kb.add(types.InlineKeyboardButton("⌨️ Консольная команда", callback_data="srv:cmd"))
    return kb


def set_panel(chat_id, message_id, text):
    """Обновить текст панели. Если текст не изменился или стал слишком длинным — не падать."""
    try:
        bot.edit_message_text(text, chat_id, message_id, reply_markup=main_kb())
    except Exception as e:
        if "message is not modified" in str(e):
            return
        try:
            bot.send_message(chat_id, text, reply_markup=main_kb())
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
        "Автобэкап миров выполняется каждые %d минут и отправляется в группу бэкапов.\n"
        "Локально хранятся последние %d бэкапа (%s)."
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
        set_panel(chat_id, msg_id, "⏳ Создаю бэкап миров и отправляю в группу...")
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


# ==================== автобэкап ====================

def backup_loop():
    interval = max(1, int(config.BACKUP_INTERVAL_MIN)) * 60
    log.info(
        "Автобэкап включён: каждые %d мин, миры: %s, папка: %s, чат: %s",
        config.BACKUP_INTERVAL_MIN, ", ".join(config.WORLD_DIRS), config.BACKUP_DIR, config.BACKUP_CHAT_ID,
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
