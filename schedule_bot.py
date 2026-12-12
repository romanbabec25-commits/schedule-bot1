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
RETRY_MINUTES = int(os.getenv("RETRY_MINUTES", "10"))   # как часто перепроверять
MAX_HOURS = float(os.getenv("MAX_HOURS", "3"))          # сколько ждать появления расписания
sys.stdout.reconfigure(line_buffering=True)
TEST_DATE = os.getenv("TEST_DATE", "").strip()
MSK = ZoneInfo("Europe/Moscow")
DAYS = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"]

PAIR_RE = re.compile(
    r"ПАРА\s*(\d+)\s*ГРУППА\s*(.+?)\s*ВИД НАГРУЗКИ\s*(.+?)\s*ДИСЦИПЛИНА\s*(.+?)\s*"
    r"ПРЕПОДАВАТЕЛЬ\s*(.+?)\s*АУДИТОРИЯ\s*(.+?)(?=\s*ПАРА\s*\d+\s*ГРУППА|$)",
    re.IGNORECASE | re.DOTALL,
)


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().upper()


def pick(select, wanted: str) -> bool:
    """Выбирает пункт в <select> по тексту. False, если такого пункта нет."""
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

 
