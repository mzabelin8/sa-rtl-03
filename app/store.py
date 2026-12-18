"""Учебные данные стенда. Базы данных нет: всё загружается из data/seed.json
в память и сбрасывается при перезапуске."""
import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import RLock

_SEED = json.loads((Path(__file__).parent / "data" / "seed.json").read_text(encoding="utf-8"))
DOMAIN: dict = _SEED["domain"]
USERS: dict = {}
ITEMS: dict = {}
_shift = timedelta(0)
# В рамках одного процесса проверка остатка и установка резерва неделимы.
family_lock = RLock()
# Один фиксированный чек на карточку, как в примере из ОМ2.
BONUS_AMOUNT = 80


def family_available(family: str) -> int:
    with family_lock:
        used = sum(i["spent"] + (BONUS_AMOUNT if i["state"] == "RESERVED" else 0)
                   for i in ITEMS.values() if i.get("family") == family)
        return _SEED["family_balances"][family] - used


def now() -> datetime:
    """Серверное время стенда. Его можно «перемотать» вперёд — на экране и в тестах."""
    return datetime.now(timezone.utc) + _shift


def shift_clock(minutes: int) -> None:
    global _shift
    _shift += timedelta(minutes=minutes)


def reset() -> None:
    """Вернуть данные и часы в исходное состояние."""
    global _shift
    _shift = timedelta(0)
    USERS.clear()
    USERS.update({user["login"]: user for user in copy.deepcopy(_SEED["users"])})
    ITEMS.clear()
    for item in copy.deepcopy(_SEED["items"]):
        item["created_at"] = now()
        ITEMS[item["id"]] = item


def view(item: dict) -> dict:
    """Объект в том виде, в котором его отдаёт API."""
    with family_lock:
        data = {**item, "created_at": item["created_at"].isoformat(timespec="seconds")}
        if "family" in item and item["state"] != "INVITED":
            data["balance"] = family_available(item["family"])
            data["amount"] = BONUS_AMOUNT
        return data


reset()
