# -*- coding: utf-8 -*-
"""
Минимальный RCON-клиент для Minecraft-сервера (протокол Source RCON).
Без внешних зависимостей — только стандартная библиотека.
"""
import socket
import struct

# Типы пакетов протокола Source RCON
SERVERDATA_AUTH = 3
SERVERDATA_AUTH_RESPONSE = 2
SERVERDATA_EXECCOMMAND = 2
SERVERDATA_RESPONSE_VALUE = 0


class RconError(Exception):
    """Общая ошибка RCON: нет соединения, обрыв, некорректный пакет."""


class RconAuthError(RconError):
    """Ошибка авторизации (неверный rcon.password или RCON отключён)."""


class RconClient:
    def __init__(self, host, port, password, timeout=10):
        self.host = host
        self.port = port
        self.password = password
        self.timeout = timeout
        self.sock = None
        self.req_id = 0

    # ---------- низкий уровень ----------

    def _send_packet(self, ptype, payload):
        self.req_id += 1
        data = struct.pack("<ii", self.req_id, ptype) + payload.encode("utf-8") + b"\x00\x00"
        self.sock.sendall(struct.pack("<i", len(data)) + data)
        return self.req_id

    def _recv_exact(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise RconError("Соединение с RCON закрыто сервером")
            buf += chunk
        return buf

    def _recv_packet(self):
        (length,) = struct.unpack("<i", self._recv_exact(4))
        if length < 10 or length > 4096 * 1024:
            raise RconError("Некорректная длина RCON-пакета: %d" % length)
        data = self._recv_exact(length)
        rid, ptype = struct.unpack("<ii", data[:8])
        payload = data[8:-2].decode("utf-8", errors="replace")
        return rid, ptype, payload

    # ---------- высокий уровень ----------

    def connect(self):
        if self.sock is not None:
            return
        try:
            self.sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        except OSError as e:
            raise RconError("Не удалось подключиться к RCON %s:%d (%s)" % (self.host, self.port, e))
        self._send_packet(SERVERDATA_AUTH, self.password)
        _rid, ptype, _body = self._recv_packet()
        # некоторые серверы сначала присылают пустой RESPONSE_VALUE
        if ptype == SERVERDATA_RESPONSE_VALUE:
            _rid, ptype, _body = self._recv_packet()
        rid = _rid
        if rid == -1 or ptype != SERVERDATA_AUTH_RESPONSE:
            self.close()
            raise RconAuthError("RCON: доступ запрещён (проверьте rcon.password и enable-rcon=true)")

    def command(self, cmd):
        if self.sock is None:
            self.connect()
        self._send_packet(SERVERDATA_EXECCOMMAND, cmd)
        _rid, ptype, payload = self._recv_packet()
        # часть сборок отвечает двумя пакетами: пустой + с данными
        if ptype == SERVERDATA_RESPONSE_VALUE and payload == "":
            try:
                self.sock.settimeout(2)
                _rid, ptype, payload = self._recv_packet()
            except (RconError, socket.timeout, OSError):
                pass
            finally:
                self.sock.settimeout(self.timeout)
        return payload

    def close(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None

    def __enter__(self):
        self.connect()
        return self

    def __exit__(self, *exc):
        self.close()


def rcon_command(cmd, host=None, port=None, password=None, timeout=None):
    """Выполнить одну команду через RCON и вернуть ответ сервера."""
    import config
    with RconClient(
        host or config.RCON_HOST,
        port or config.RCON_PORT,
        password or config.RCON_PASSWORD,
        timeout=timeout or getattr(config, "RCON_TIMEOUT", 10),
    ) as client:
        return client.command(cmd)
