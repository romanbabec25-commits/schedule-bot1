"""Хранилище пользователей: chat_id -> {"group": ..., "state": ...}."""
import json
import os

BASE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(BASE, "data", "users.json")
FLAG = os.path.join(BASE, "changed.flag")  # если есть — workflow сохранит данные в кэш


def load() -> dict:
    try:
        with open(PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save(users: dict):
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump(users, f, ensure_ascii=False, indent=1)
    open(FLAG, "w").close()
