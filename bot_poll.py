"""Кнопки в Telegram: Сегодня / Завтра / Послезавтра / любая дата.
Отвечает всем, кто написал боту. Запускается из GitHub Actions каждые 5 минут."""
import os
import re
import sys
import time
import datetime as dt

import requests

import schedule_bot as sb  # берём fetch / format_msg / токен оттуда

API = f"https://api.telegram.org/bot{sb.TOKEN}/"
RUN_SECONDS = int(os.getenv("RUN_SECONDS", "270"))
WD = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]

MENU = {
    "keyboard": [
        [{"text": "Сегодня"}, {"text": "Завтра"}, {"text": "Послезавтра"}],
        [{"text": "📆 Другая дата"}],
    ],
    "resize_keyboard": True,
}

_cache = {}  # дата -> (время, пары): чтобы не гонять браузер для одной и той же даты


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


def get_pairs(d: dt.date):
    key = f"{d:%d.%m.%Y}"
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < 120:
        return hit[1]
    pairs = sb.fetch(key)
    _cache[key] = (time.time(), pairs)
    return pairs


def answer_date(chat_id, d: dt.date):
    send(chat_id, f"⏳ Ищу расписание на {d:%d.%m.%Y}...")
    try:
        pairs = get_pairs(d)
    except Exception as e:
        print("Ошибка fetch:", e, file=sys.stderr)
        send(chat_id, "Не получилось открыть сайт расписания, попробуй ещё раз чуть позже.", MENU)
        return
    if pairs:
        send(chat_id, sb.format_msg(d, pairs), MENU)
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


def handle(u: dict):
    cq = u.get("callback_query")
    if cq:
        chat_id = cq["message"]["chat"]["id"]
        api("answerCallbackQuery", callback_query_id=cq["id"])
        data = cq.get("data", "")
        if data.startswith("d:"):
            answer_date(chat_id, dt.datetime.strptime(data[2:], "%d.%m.%Y").date())
        return

    msg = u.get("message")
    if not msg:
        return
    chat_id = msg["chat"]["id"]
    text = (msg.get("text") or "").strip()
    low = text.lower().split("@")[0]  # "/id@имя_бота" -> "/id"
    if low in ("/start", "/menu"):
        send(chat_id, f"Привет! Я показываю расписание группы {sb.GROUP}.\nВыбери кнопку внизу "
                      "или напиши дату, например 15.12", MENU)
    elif low == "/id":
        send(chat_id, f"ID этого чата: {chat_id}")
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
