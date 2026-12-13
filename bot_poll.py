"""Кнопки в Telegram. Каждый пользователь выбирает свою группу при первом запуске."""
import os
import re
import sys
import time
import datetime as dt

import requests

import schedule_bot as sb
import store

API = f"https://api.telegram.org/bot{sb.TOKEN}/"
RUN_SECONDS = int(os.getenv("RUN_SECONDS", "270"))
WD = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]

MENU = {
    "keyboard": [
        [{"text": "Сегодня"}, {"text": "Завтра"}, {"text": "Послезавтра"}],
        [{"text": "📆 Другая дата"}, {"text": "⚙️ Сменить группу"}],
        [{"text": "🔔 Уведомления"}],
    ],
    "resize_keyboard": True,
}

users = store.load()      # chat_id (строкой) -> {"group": ..., "state": ...}
_cache = {}               # (группа, дата) -> (время, пары)
_groups = {"t": 0, "list": []}


def api(method: str, **params):
    r = requests.post(API + method, json=params, timeout=40)
    return r.json()


def send(chat_id, text: str, markup=None):
    params = {"chat_id": chat_id, "text": text}
    if markup:
        params["reply_markup"] = markup
    api("sendMessage", **params)


def today() -> dt.date:
    return dt.datetime.now(sb.MSK).date()


# ---------- группы и пользователи ----------

def groups():
    if not _groups["list"] or time.time() - _groups["t"] > 1800:
        try:
            _groups["list"] = sb.get_groups()
            _groups["t"] = time.time()
        except Exception as e:
            print("Не удалось получить список групп:", e, file=sys.stderr)
    return _groups["list"]


def key(s: str) -> str:
    return re.sub(r"[^0-9A-ZА-ЯЁ]", "", s.upper())


def find_groups(text: str):
    k = key(text)
    if not k:
        return []
    lst = groups()
    exact = [g for g in lst if key(g) == k]
    if exact:
        return exact[:1]
    return [g for g in lst if k in key(g)][:8]


def user(chat_id) -> dict:
    return users.setdefault(str(chat_id), {})


def set_group(chat_id, g: str):
    u = user(chat_id)
    u["group"] = g
    u.pop("state", None)
    store.save(users)
    send(chat_id, f"Готово! Твоя группа: {g}\nТеперь выбери кнопку внизу.", MENU)


def ask_group(chat_id):
    u = user(chat_id)
    u["state"] = "await_group"
    store.save(users)
    send(chat_id, "Напиши название своей группы, например ЭКЗ-262")


def group_input(chat_id, text: str):
    found = find_groups(text)
    if len(found) == 1:
        set_group(chat_id, found[0])
    elif found:
        rows = [[{"text": g, "callback_data": f"g:{g}"}] for g in found]
        send(chat_id, "Уточни группу:", {"inline_keyboard": rows})
    elif not groups():
        send(chat_id, "Не получилось загрузить список групп, попробуй чуть позже.")
    else:
        send(chat_id, "Не нашёл такую группу. Напиши как на сайте, например: "
                      + ", ".join(groups()[:5]))


# ---------- расписание ----------

def get_pairs(group: str, d: dt.date):
    k = (group, f"{d:%d.%m.%Y}")
    hit = _cache.get(k)
    if hit and time.time() - hit[0] < 120:
        return hit[1]
    pairs = sb.fetch(k[1], group)
    _cache[k] = (time.time(), pairs)
    return pairs


def answer_date(chat_id, d: dt.date):
    group = user(chat_id).get("group")
    if not group:
        ask_group(chat_id)
        return
    send(chat_id, f"⏳ Ищу расписание {group} на {d:%d.%m.%Y}...")
    try:
        pairs = get_pairs(group, d)
    except Exception as e:
        print("Ошибка fetch:", e, file=sys.stderr)
        send(chat_id, "Не получилось открыть сайт расписания, попробуй ещё раз чуть позже.", MENU)
        return
    if pairs:
        send(chat_id, sb.format_msg(d, pairs, group), MENU)
    else:
        send(chat_id, f"На {d:%d.%m.%Y} пар не найдено (или расписание ещё не выложено).", MENU)


def date_picker(chat_id):
    t = today()
    days = [t + dt.timedelta(days=i) for i in range(14)]
    rows, row = [], []
    for d in days:
        row.append({"text": f"{WD[d.weekday()]} {d:%d.%m}", "callback_data": f"d:{d:%d.%m.%Y}"})
        if len(row) == 3:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    send(chat_id, "Выбери дату (или напиши её, например 15.12):", {"inline_keyboard": rows})


def parse_date(text: str):
    m = re.fullmatch(r"(\d{1,2})[.\-/](\d{1,2})(?:[.\-/](\d{2,4}))?", text)
    if not m:
        return None
    day, month = int(m.group(1)), int(m.group(2))
    year = int(m.group(3)) if m.group(3) else today().year
    if year < 100:
        year += 2000
    try:
        return dt.date(year, month, day)
    except ValueError:
        return None


# ---------- обработка сообщений ----------

def handle(u: dict):
    cq = u.get("callback_query")
    if cq:
        chat_id = cq["message"]["chat"]["id"]
        api("answerCallbackQuery", callback_query_id=cq["id"])
        data = cq.get("data", "")
        if data.startswith("d:"):
            answer_date(chat_id, dt.datetime.strptime(data[2:], "%d.%m.%Y").date())
        elif data.startswith("g:"):
            found = find_groups(data[2:])
            if found:
                set_group(chat_id, found[0])
        return

    msg = u.get("message")
    if not msg:
        return
    chat_id = msg["chat"]["id"]
    text = (msg.get("text") or "").strip()
    low = text.lower().split("@")[0]  # "/id@имя_бота" -> "/id"
    usr = user(chat_id)
    has_group = bool(usr.get("group"))
    awaiting = usr.get("state") == "await_group"

    if low in ("/start", "/menu"):
        if has_group:
            send(chat_id, f"Твоя группа: {usr['group']}\nВыбери кнопку внизу или напиши дату, "
                          "например 15.12", MENU)
        else:
            ask_group(chat_id)
    elif low == "/id":
        send(chat_id, f"ID этого чата: {chat_id}")
    elif "сменить группу" in low or low == "/group":
        ask_group(chat_id)
    elif awaiting:
        group_input(chat_id, text)
    elif not has_group:
        ask_group(chat_id)
    elif "уведомления" in low or low == "/notify":
        usr["notify"] = not usr.get("notify", True)
        store.save(users)
        state = "включены" if usr["notify"] else "выключены"
        send(chat_id, f"Уведомления о новом и изменённом расписании {state}.", MENU)
    elif low == "сегодня":
        answer_date(chat_id, today())
    elif low == "завтра":
        answer_date(chat_id, today() + dt.timedelta(days=1))
    elif low == "послезавтра":
        answer_date(chat_id, today() + dt.timedelta(days=2))
    elif "другая дата" in low:
        date_picker(chat_id)
    elif parse_date(text):
        answer_date(chat_id, parse_date(text))
    else:
        send(chat_id, "Выбери кнопку внизу или напиши дату, например 15.12", MENU)


def main():
    end = time.time() + RUN_SECONDS
    offset = None
    while time.time() < end:
        params = {"timeout": 25, "allowed_updates": ["message", "callback_query"]}
        if offset:
            params["offset"] = offset
        try:
            res = api("getUpdates", **params)
        except Exception as e:
            print("getUpdates:", e, file=sys.stderr)
            time.sleep(3)
            continue
        for u in res.get("result", []):
            offset = u["update_id"] + 1
            try:
                handle(u)
            except Exception as e:
                print("Ошибка обработки:", e, file=sys.stderr)
    if offset:  # подтверждаем обработанные, чтобы следующий запуск их не повторил
        api("getUpdates", offset=offset, timeout=0)


if __name__ == "__main__":
    main() 
