"""Бизнес-правила сценариев (guard-функции).

Правило получает объект и пользователя и возвращает пару: (разрешено ли действие, причина отказа).
Правило подключается к действию в файле сценария строкой  guard: имя_функции."""
from datetime import timedelta

from app import store


def within_limit(item: dict, user: dict):
    """Образец 1. Числовое ограничение: действие разрешено, пока не исчерпан лимит."""
    if item.get("used", 0) >= item.get("limit", 1):
        return False, "лимит исчерпан"
    return True, ""


def fresh_enough(item: dict, user: dict):
    """Образец 2. Ограничение по времени: не позже fresh_min минут после создания объекта.
    Время берётся с сервера (store.now), а не с устройства пользователя."""
    deadline = item["created_at"] + timedelta(minutes=item.get("fresh_min", 60))
    if store.now() > deadline:
        return False, "прошло слишком много времени"
    return True, ""


def can_reserve_family_bonus(item: dict, user: dict):
    if item["spent"] or item["cancelled"]:
        return False, "Покупка уже закрыта"
    if store.BONUS_AMOUNT > item["limit"]:
        return False, "Сумма превышает лимит участника"
    if store.BONUS_AMOUNT > store.family_available(item["family"]):
        return False, "Недостаточно бонусов. Предложите оплату деньгами"
    return True, ""
