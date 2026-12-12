"""Кнопки в Telegram: Сегодня / Завтра / Послезавтра / любая дата.
Запускается из GitHub Actions каждые 5 минут и ~4.5 минуты слушает Telegram."""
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


def api(method: str, **params):
    r = requests.post(API + method, json=params, timeout=40)
    return r.json()


def send(text: str, markup=None):
    params = {"chat_id": sb.CHAT_ID, "text": text}
    if markup:
        params["reply_markup"] = markup
    api("sendMessage", **params)


def today() -> dt.date:
    return dt.datetime.now(sb.MSK).date()


def answer_date(d: dt.date):
    send(f"⏳ Ищу расписание на {d:%d.%m.%Y}...")
    try:
        pairs = sb.fetch(f"{d:%d.%m.%Y}")
    except Exception as e:
        print("Ошибка fetch:", e, file=sys.stderr)
        send("Не получилось открыть сайт расписания, попробуй ещё раз чуть позже.", MENU)
        return
    if pairs:
        send(sb.format_msg(d, pairs), MENU)
    else:
        send(f"На {d:%d.%m.%Y} пар не найдено (или расписание ещё не выложено).", MENU)


def date_picker():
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
    send("Выбери дату (или напиши её, например 15.12):", {"inline_keyboard": rows})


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
        if str(cq["message"]["chat"]["id"]) != str(sb.CHAT_ID):
            return
        api("answerCallbackQuery", callback_query_id=cq["id"])
        data = cq.get("data", "")
        if data.startswith("d:"):
            answer_date(dt.datetime.strptime(data[2:], "%d.%m.%Y").date())
        return

    msg = u.get("message")
    if not msg or str(msg["chat"]["id"]) != str(sb.CHAT_ID):
        return  # отвечаем только владельцу
    text = (msg.get("text") or "").strip()
    low = text.lower()
    if low == "сегодня":
        answer_date(today())
    elif low == "завтра":
        answer_date(today() + dt.timedelta(days=1))
    elif low == "послезавтра":
        answer_date(today() + dt.timedelta(days=2))
    elif "другая дата" in low:
        date_picker()
    elif parse_date(text):
        answer_date(parse_date(text))
    else:
        send("Выбери кнопку внизу или напиши дату, например 15.12", MENU)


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
