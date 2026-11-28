# -*- coding: utf-8 -*-
"""
Управление агентом Buildkite через REST API (список агентов, остановка).

ВАЖНО:
1) Токен должен быть Пользовательский API access token:
   buildkite.com → Personal settings → API Access Tokens → New token,
   скоупы: read_agents, write_agents.
   Агентный токен кластера (префикс bkct_) для этого API НЕ подходит —
   бот подскажет об этом сам.
2) Остановка агента останавливает ТОЛЬКО процесс агента Buildkite.
   Саму машину это не выключает — для этого есть mc_server.shutdown_machine()
   (кнопка «Выключить машину», команда из config.SHUTDOWN_CMD).
"""
import requests

BASE = "https://api.buildkite.com/v2"


class BuildkiteError(Exception):
    pass


def _headers():
    import config
    return {"Authorization": "Bearer %s" % config.BUILDKITE_API_TOKEN}


def enabled():
    import config
    return bool((getattr(config, "BUILDKITE_API_TOKEN", "") or "").strip())


def _check_token_prefix():
    import config
    token = (getattr(config, "BUILDKITE_API_TOKEN", "") or "").strip()
    if token.startswith("bkct_"):
        raise BuildkiteError(_hint_text())


def _hint_text():
    return (
        "⚠️ Токен Buildkite не подходит.\n"
        "bkct_… — это агентный токен кластера (для подключения агентов),\n"
        "API остановки агентов принимает только Пользовательский API access token.\n\n"
        "Как получить правильный:\n"
        "1) buildkite.com → Personal settings → API Access Tokens → Create new token\n"
        "2) скоупы: read_agents, write_agents\n"
        "3) скопируйте токен в config.py → BUILDKITE_API_TOKEN и перезапустите бота"
    )


def _request(method, path, ok_codes=(200,), json_body=None, timeout=20):
    url = BASE + path
    try:
        r = requests.request(method, url, headers=_headers(), json=json_body, timeout=timeout)
    except requests.RequestException as e:
        raise BuildkiteError("Buildkite недоступен: %s" % e)
    if r.status_code not in ok_codes:
        try:
            msg = r.json().get("message", "")
        except Exception:
            msg = r.text[:200]
        raise BuildkiteError("Buildkite %s %s → HTTP %d: %s" % (method, path, r.status_code, msg))
    if r.status_code == 204 or not r.content:
        return {}
    return r.json()


def resolve_org():
    """slug организации: из конфига или первая, доступная токену."""
    import config
    org = (getattr(config, "BUILDKITE_ORG", "") or "").strip()
    if org:
        return org
    orgs = _request("GET", "/organizations")
    if not orgs:
        raise BuildkiteError("Токену Buildkite недоступна ни одна организация")
    return orgs[0]["slug"]


def list_agents(org=None):
    """Список подключённых/останавливающихся агентов организации."""
    org = org or resolve_org()
    agents = _request("GET", "/organizations/%s/agents?per_page=100" % org)
    return [
        {
            "id": a.get("id"),
            "name": a.get("name"),
            "hostname": a.get("hostname"),
            "state": a.get("connection_state"),
            "version": a.get("version"),
        }
        for a in agents
    ]


def find_agent():
    """Найти агента: по BUILDKITE_AGENT_NAME, иначе единственный, иначе первый."""
    import config
    org = resolve_org()
    agents = list_agents(org)
    name = (getattr(config, "BUILDKITE_AGENT_NAME", "") or "").strip()
    if name:
        for a in agents:
            if a["name"] == name or a["hostname"] == name:
                return org, a
        raise BuildkiteError(
            "Агент «%s» не найден среди подключённых. Доступны: %s"
            % (name, ", ".join(a["name"] for a in agents) or "нет")
        )
    if not agents:
        raise BuildkiteError("Нет подключённых агентов Buildkite")
    return org, (agents[0] if len(agents) == 1 else agents[0])


def agents_text():
    """Текст состояния агентов для кнопки."""
    if not enabled():
        return "⚠️ BUILDKITE_API_TOKEN не задан в config.py\n\n" + _hint_text()
    try:
        _check_token_prefix()
        agents = list_agents()
    except BuildkiteError as e:
        return "❌ %s" % e
    if not agents:
        return "🟡 Подключённых агентов Buildkite сейчас нет."
    emoji = {"connected": "🟢", "stopping": "🟡", "lost": "🟠", "disconnected": "🔴"}
    lines = ["🖥 Агенты Buildkite:"]
    for a in agents:
        lines.append(
            "%s %s (host: %s) — %s" % (emoji.get(a["state"], "⚪"), a["name"], a["hostname"], a["state"])
        )
    lines.append("\nОстановка агента выключает только агент, не машину.")
    return "\n".join(lines)


def stop_agent(force=False):
    """PUT .../agents/{id}/stop (204). Останавливает процесс агента."""
    if not enabled():
        raise BuildkiteError(_hint_text())
    _check_token_prefix()
    org, agent = find_agent()
    if agent is None:
        raise BuildkiteError("Нет подключённых агентов для остановки")
    _request(
        "PUT",
        "/organizations/%s/agents/%s/stop" % (org, agent["id"]),
        ok_codes=(200, 202, 204),
        json_body={"force": bool(force)},
    )
    return "⏹ Команда остановки отправлена агенту «%s» (force=%s)." % (agent["name"], force)
