"""Проверяет расписание на ближайшие дни и сообщает, если оно появилось или изменилось."""
import datetime as dt
import hashlib
import json
import os
import sys

import schedule_bot as sb
import store

LOOKAHEAD = int(os.getenv("LOOKAHEAD", "7"))  # сколько дней вперёд смотреть


def digest(pairs) -> str:
    if not pairs:
        return ""
    return hashlib.md5(json.dumps(pairs, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def recipients():
    """chat_id -> группа (только те, у кого уведомления не выключены)."""
    users = store.load()
    res = {cid: sb.GROUP for cid in sb.CHAT_IDS}
    for cid, u in users.items():
        if u.get("notify") is False:
            res.pop(cid, None)
        elif u.get("group"):
            res[cid] = u["group"]
    return res


def main():
    by_group = {}
    for cid, g in recipients().items():
        by_group.setdefault(g, []).append(cid)
    seen = store.load_seen()
    today = dt.datetime.now(sb.MSK).date()
    hour = dt.datetime.now(sb.MSK).hour
    look = min(LOOKAHEAD, 3) if 8 <= hour < 12 else LOOKAHEAD  # в «горячие» часы смотрим ближние дни
    days = [today + dt.timedelta(days=i) for i in range(look + 1)]
    days = [d for d in days if d.weekday() != 6]  # воскресенье пропускаем
    print("Группы:", sorted(by_group), "Даты:", [f"{d:%d.%m}" for d in days])

    for g, chats in by_group.items():
        baseline = g not in seen  # первый раз видим группу: запоминаем без уведомлений
        gseen = seen.setdefault(g, {})
        for old_date in [k for k in gseen if dt.datetime.strptime(k, "%d.%m.%Y").date() < today]:
            del gseen[old_date]  # чистим прошедшие даты
        for d in days:
            ds = f"{d:%d.%m.%Y}"
            try:
                pairs = sb.fetch(ds, g)
            except Exception as e:
                print("Ошибка", g, ds, e, file=sys.stderr)
                continue
            new = digest(pairs)
            old = gseen.get(ds)
            if old is None:
                gseen[ds] = new
                label = "🆕 Появилось расписание"
            elif new and new != old:
                gseen[ds] = new
                label = "🆕 Появилось расписание" if old == "" else "✏️ Расписание изменилось"
            else:
                continue
            if new and not baseline:
                msg = label + "\n\n" + sb.format_msg(d, pairs, g)
                for cid in chats:
                    sb.tg(msg, cid)
                print("Уведомил:", g, ds, label)
    store.save_seen(seen)


if __name__ == "__main__":
    main() 
