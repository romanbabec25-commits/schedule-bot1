"""Хранилище: пользователи и «уже виденное» расписание."""
import json
import os

BASE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(BASE, "data", "users.json")
FLAG = os.path.join(BASE, "changed.flag")          # пользователи изменились -> сохранить кэш
SEEN_PATH = os.path.join(BASE, "seen", "seen.json")
SEEN_FLAG = os.path.join(BASE, "seen.flag")        # отпечатки изменились -> сохранить кэш


def _load(path) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save(path, flag, data: dict):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    open(flag, "w").close()


def load() -> dict:
    return _load(PATH)


def save(users: dict):
    _save(PATH, FLAG, users)


def load_seen() -> dict:
    return _load(SEEN_PATH)


def save_seen(seen: dict):
    _save(SEEN_PATH, SEEN_FLAG, seen) 
