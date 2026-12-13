"""Утренняя рассылка: расписание на завтра для каждого зарегистрированного пользователя."""
import os
import re
import sys
import time
import datetime as dt
from zoneinfo import ZoneInfo

import requests
from playwright.sync_api import sync_playwright

import store

URL = "http://26sst.ru/ras/"
GROUP = os.getenv("GROUP", "ЭКЗ-262")  # группа по умолчанию (для владельца без регистрации)
TOKEN = os.environ["TG_TOKEN"]
CHAT_IDS = [c.strip() for c in os.environ["TG_CHAT_ID"].split(",") if c.strip()]
CHAT_ID = CHAT_IDS[0]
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
    """Разбор карточек (мобильная версия сайта)."""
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


def parse_rows(rows):
    """Разбор таблицы (десктопная версия): rows — список строк из текстов ячеек."""
    pairs = []
    idx = {}
    for r in rows:
        low = [c.strip().lower() for c in r]
        if any(c.startswith("дисциплина") for c in low):  # строка-заголовок
            idx = {}
            for i, c in enumerate(low):
                for key, name in [("n", "пара"), ("kind", "вид"), ("subject", "дисциплина"),
                                  ("teacher", "преподаватель"), ("terr", "территория"),
                                  ("aud", "аудитория")]:
                    if c.startswith(name):
                        idx[key] = i
            continue
        if not idx:
            idx = {"n": 0, "kind": 2, "subject": 3, "teacher": 4, "terr": 5, "aud": 6}
        if len(r) <= max(idx.values()) or not r[idx["subject"]].strip():
            continue
        room = " / ".join(x for x in [r[idx["terr"]].strip(), r[idx["aud"]].strip()] if x)
        pairs.append({
            "n": r[idx["n"]].strip(),
            "kind": r[idx["kind"]].strip(),
            "subject": r[idx["subject"]].strip(),
            "teacher": r[idx["teacher"]].strip(),
            "room": room,
        })
    return pairs


def tg(text: str, chat_id=None):
    targets = [chat_id] if chat_id else CHAT_IDS
    for cid in targets:
        try:
            r = requests.post(
                f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                data={"chat_id": cid, "text": text},
                timeout=30,
            )
            r.raise_for_status()
        except Exception as e:
            print("Не отправилось в", cid, e, file=sys.stderr)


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
    except Exception as e:
        print("debug_dump не удался:", e, file=sys.stderr)


def get_groups():
    """Список всех групп с сайта."""
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(20000)
        try:
            page.goto(URL, wait_until="load", timeout=60000)
            page.wait_for_selector("#gruppa", state="attached", timeout=20000)
            names = page.locator("#gruppa option").all_inner_texts()
        finally:
            browser.close()
    return [n.strip() for n in names if n.strip()]


def fetch(date_str: str, group: str = None):
    """Возвращает список пар (может быть пустым, если расписания нет)."""
    group = group or GROUP
    d = dt.datetime.strptime(date_str, "%d.%m.%Y")
    iso = d.strftime("%Y-%m-%d")  # формат для <input type="date">
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_default_timeout(20000)
        try:
            print("Открываю сайт...")
            page.goto(URL, wait_until="load", timeout=60000)
            page.wait_for_selector("#gruppa", state="attached", timeout=20000)
            if not pick(page.locator("#gruppa"), group):
                raise RuntimeError(f"Группа {group} не найдена в списке")
            page.fill("#calendar", iso)
            print("Выбрал группу и дату:", group, iso)
            page.locator("#myForm input[type=submit]").click()
            try:
                page.wait_for_function(
                    "document.querySelector('#content') && "
                    "document.querySelector('#content').innerText.trim().length > 0",
                    timeout=15000,
                )
            except Exception:
                print("Ответ сайта не появился за 15 секунд")
            page.wait_for_timeout(1000)
            text = page.locator("#content").first.inner_text()
            print("Ответ сайта:", text[:1500].replace("\n", " | "))
            rows = page.locator("#content tr").evaluate_all(
                "trs => trs.map(tr => Array.from(tr.children).map(c => c.innerText))")
            pairs = parse_rows(rows) or parse(text)
            print("Найдено пар:", len(pairs))
            if not pairs and TEST_DATE:
                debug_dump(page)
        finally:
            browser.close()
    return pairs


def format_msg(date: dt.date, pairs, group: str = None) -> str:
    head = f"📅 Расписание на {date:%d.%m.%Y} ({DAYS[date.weekday()]}), {group or GROUP}\n"
    lines = []
    for x in pairs:
        lines.append(
            f"\n{x['n']} пара — {x['subject']} ({x['kind']})\n"
            f"👤 {x['teacher']}\n🚪 {x['room']}"
        )
    return head + "\n".join(lines)


def recipients():
    """chat_id -> группа. Владелец (TG_CHAT_ID) получает рассылку всегда."""
    users = store.load()
    res = {cid: GROUP for cid in CHAT_IDS}
    for cid, u in users.items():
        if u.get("group") and (cid in res or not TEST_DATE):
            res[cid] = u["group"]
    return res


def main():
    if TEST_DATE:
        tomorrow = dt.datetime.strptime(TEST_DATE, "%d.%m.%Y").date()
        deadline = time.time()
    else:
        tomorrow = dt.datetime.now(MSK).date() + dt.timedelta(days=1)
        if tomorrow.weekday() == 6:
            print("Завтра воскресенье, рассылку пропускаю")
            return
        deadline = time.time() + MAX_HOURS * 3600
    date_str = f"{tomorrow:%d.%m.%Y}"
    print("Ищу расписание на", date_str)

    by_group = {}
    for cid, g in recipients().items():
        by_group.setdefault(g, []).append(cid)
    pending = set(by_group)
    print("Группы:", sorted(pending))

    while True:
        for g in sorted(pending):
            try:
                pairs = fetch(date_str, g)
            except Exception as e:
                print("Ошибка", g, e, file=sys.stderr)
                continue
            if pairs:
                msg = format_msg(tomorrow, pairs, g)
                for cid in by_group[g]:
                    tg(msg, cid)
                pending.discard(g)
                print("Отправлено:", g)
            else:
                print(f"{g}: расписания пока нет")
        if not pending:
            return
        if time.time() + RETRY_MINUTES * 60 > deadline:
            for g in pending:
                for cid in by_group[g]:
                    tg(f"На {date_str} расписание {g} так и не появилось (или пар нет).", cid)
            return
        time.sleep(RETRY_MINUTES * 60)


if __name__ == "__main__":
    main() 
