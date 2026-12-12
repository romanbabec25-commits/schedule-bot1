"""Бот: берёт расписание ЭКЗ-262 на завтра с 26sst.ru и шлёт его в Telegram."""
import os
import re
import sys
import time
import datetime as dt
from zoneinfo import ZoneInfo

import requests
from playwright.sync_api import sync_playwright

URL = "http://26sst.ru/ras/"
GROUP = os.getenv("GROUP", "ЭКЗ-262")
TOKEN = os.environ["TG_TOKEN"]
CHAT_ID = os.environ["TG_CHAT_ID"]
RETRY_MINUTES = int(os.getenv("RETRY_MINUTES", "10"))
MAX_HOURS = float(os.getenv("MAX_HOURS", "3"))
sys.stdout.reconfigure(line_buffering=True)
TEST_DATE = os.getenv("TEST_DATE", "").strip()
MSK = ZoneInfo("Europe/Moscow")
DAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().upper()


def pick(select, wanted: str) -> bool:
    opts = select.locator("option").all_inner_texts()
    for opt in opts:
        if norm(opt) == norm(wanted):
            select.select_option(label=opt)
            return True
    for opt in opts:
        if norm(wanted) in norm(opt):
            select.select_option(label=opt)
            return True
    return False


LABELS = ["ГРУППА", "ВИД НАГРУЗКИ", "ДИСЦИПЛИНА", "ПРЕПОДАВАТЕЛЬ", "АУДИТОРИЯ"]
STOP = "(?=\\s*(?:" + "|".join(LABELS) + ")|\\s*$)"


def parse(text: str):
    pairs = []
    chunks = re.split(r"ПАРА\s*(\d+)", text, flags=re.IGNORECASE)
    for i in range(1, len(chunks) - 1, 2):
        body = chunks[i + 1]
        item = {"n": chunks[i]}
        for key, label in [("kind", "ВИД НАГРУЗКИ"), ("subject", "ДИСЦИПЛИНА"),
                           ("teacher", "ПРЕПОДАВАТЕЛЬ"), ("room", "АУДИТОРИЯ")]:
            m = re.search(label + r"\s*(.+?)" + STOP, body, re.IGNORECASE | re.DOTALL)
            item[key] = re.sub(r"\s+", " ", m.group(1)).strip() if m else "?"
        if item["subject"] != "?":
            pairs.append(item)
    return pairs


def tg(text: str):
    r = requests.post(
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        data={"chat_id": CHAT_ID, "text": text},
        timeout=30,
    )
    r.raise_for_status()


def tg_file(method: str, field: str, filename: str, data: bytes, caption: str = ""):
    requests.post(
        f"https://api.telegram.org/bot{TOKEN}/{method}",
        data={"chat_id": CHAT_ID, "caption": caption},
        files={field: (filename, data)},
        timeout=60,
    )


def debug_dump(page):
    """Шлёт в Telegram скриншот и HTML страницы (только в тестовом режиме)."""
    try:
        tg_file("sendPhoto", "photo", "page.png", page.screenshot(full_page=True),
                "Так страницу видит скрипт")
        tg_file("sendDocument", "document", "page.html", page.content().encode("utf-8"),
                "HTML страницы")
        selects = page.locator("select").evaluate_all(
            "els => els.map(e => e.outerHTML.slice(0, 400))")
        tg("Все select на странице (" + str(len(selects)) + "):\n\n" + "\n\n".join(selects)[:3500])
    except Exception as e:
        print("debug_dump не удался:", e, file=sys.stderr)


def fetch(date_str: str):
    """None — даты нет в списке; [] — пар не нашли; иначе список пар."""
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(20000)
        try:
            print("Открываю сайт...")
            page.goto(URL, wait_until="load", timeout=60000)
            page.wait_for_timeout(2000)
            page.get_by_text("По группе").first.click()
            selects = page.locator("select:visible")
            selects.first.wait_for(timeout=15000)
            if not pick(selects.nth(0), GROUP):
                raise RuntimeError(f"Группа {GROUP} не найдена в списке")
            found = False
            opts = []
            for _ in range(10):
                page.wait_for_timeout(1000)
                opts = page.locator("select:visible").nth(1).locator("option").all_inner_texts()
                if any(date_str in o for o in opts):
                    found = True
                    break
            print("Селектов на странице:", page.locator("select:visible").count())
            print("Даты в списке:", [o.strip() for o in opts][:15])
            if not found or not pick(page.locator("select:visible").nth(1), date_str):
                print("Даты нет в списке")
                if TEST_DATE:
                    debug_dump(page)
                return None
            btn = page.get_by_role("button", name="Выбрать")
            if btn.count() == 0:
                btn = page.get_by_text("Выбрать", exact=True)
            btn.first.click()
            try:
                page.wait_for_function(
                    "document.body.innerText.toUpperCase().includes('ПАРА')",
                    timeout=15000,
                )
            except Exception:
                print("Карточки пар не появились за 15 секунд")
            page.wait_for_timeout(1500)
            text = page.inner_text("body")
            print("Текст страницы:", text[:1500].replace("\n", " | "))
        finally:
            browser.close()
    return parse(text)


def format_msg(date: dt.date, pairs) -> str:
    head = f"📅 Расписание на {date:%d.%m.%Y} ({DAYS[date.weekday()]}), {GROUP}\n"
    lines = []
    for x in pairs:
        lines.append(
            f"\n{x['n']} пара — {x['subject']} ({x['kind']})\n"
            f"👤 {x['teacher']}\n🚪 {x['room']}"
        )
    return head + "".join(lines)


def main():
    if TEST_DATE:
        tomorrow = dt.datetime.strptime(TEST_DATE, "%d.%m.%Y").date()
        deadline = time.time()
    else:
        tomorrow = dt.datetime.now(MSK).date() + dt.timedelta(days=1)
        deadline = time.time() + MAX_HOURS * 3600
    date_str = f"{tomorrow:%d.%m.%Y}"
    print("Ищу расписание на", date_str)

    while True:
        try:
            pairs = fetch(date_str)
            if pairs:
                tg(format_msg(tomorrow, pairs))
                print("Отправлено")
                return
            print(f"{date_str}: расписания пока нет")
        except Exception as e:
            print("Ошибка:", e, file=sys.stderr)
        if time.time() + RETRY_MINUTES * 60 > deadline:
            tg(f"На {date_str} расписание {GROUP} так и не появилось (или пар нет).")
            return
        time.sleep(RETRY_MINUTES * 60)


if __name__ == "__main__":
    main()
