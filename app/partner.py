"""Заглушка внешней системы: внешние сервисы (касса и бэкенд лояльности, кампании, платёжная система).
Режим задаётся настройкой PARTNER_MODE: ok, slow, down, duplicate, bad_data.
Заглушка не ждёт по-настоящему: время ответа только считается, чтобы тесты были быстрыми."""
from app import config


class PartnerError(Exception):
    pass


def timeout_ms() -> int:
    """Сколько мы готовы ждать ответа внешней системы."""
    return config.partner_timeout_ms()



def call(operation: str, item: dict) -> dict:
    mode = config.partner_mode()
    if mode == "down":
        raise PartnerError("внешняя система недоступна")
    waited = 50
    if mode == "slow":
        waited = config.partner_latency_ms()
        if waited > timeout_ms():
            raise PartnerError(f"внешняя система не ответила за {timeout_ms()} мс")
    return {
        "operation": operation,
        "waited_ms": waited,
        "deliveries": 2 if mode == "duplicate" else 1,   # duplicate: событие пришло дважды
        "suspicious": mode == "bad_data",                # bad_data: данные устарели или некорректны
    }
