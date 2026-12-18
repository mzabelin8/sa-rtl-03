"""Точки API стенда «Программа лояльности». Запуск: python -m app.main"""
import os
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

from app import access, audit, config, partner, scenario_engine as engine, store

app = Flask(__name__)
app.json.ensure_ascii = False
STATIC = Path(__file__).parent / "static"


def _user() -> dict:
    return access.current_user(request.headers.get("X-Demo-User"))


def _item(item_id: str) -> dict:
    if item_id not in store.ITEMS:
        raise engine.ActionRejected("unknown", f"нет объекта {item_id}")
    return store.ITEMS[item_id]


@app.errorhandler(access.AccessDenied)
def _denied(err):
    return jsonify(error=str(err)), 403


@app.errorhandler(engine.FeatureDisabled)
def _disabled(err):
    return jsonify(error=str(err)), 404


@app.errorhandler(engine.ActionRejected)
def _rejected(err):
    status = {"forbidden": 403, "conflict": 409, "rule": 422, "unknown": 404, "config": 500}[err.code]
    return jsonify(error=str(err)), status


@app.get("/")
def index():
    return send_from_directory(STATIC, "index.html")


@app.get("/health")
def health():
    return jsonify(status="ok")


@app.get("/api/me")
def me():
    return jsonify(_user())


def _can_read(user, item):
    if user["login"] == item["owner"] or set(user["roles"]) & access.SERVICE_ROLES:
        return True
    # Исполнитель, назначенный сценарием, видит карточки только своей инициативы.
    actions = engine.SCENARIOS[item["scenario"]].get("actions", {})
    return any(set(user["roles"]).intersection(action.get("roles", ())) for action in actions.values())


def _readable_item(user, item_id):
    item = _item(item_id)
    if not _can_read(user, item):
        audit.log("access_denied", user["login"], item_id, "denied", "чтение объекта")
        raise access.AccessDenied("недостаточно прав")
    return item


@app.get("/api/items")
def list_items():
    user = _user()
    return jsonify([store.view(item) for item in store.ITEMS.values() if _can_read(user, item)])


@app.get("/api/items/<item_id>")
def read_item(item_id):
    return jsonify(store.view(_readable_item(_user(), item_id)))


@app.get("/api/items/<item_id>/history")
def read_history(item_id):
    item = _item(item_id)
    user = _user()
    try:
        access.require_owner(user, item)
    except access.AccessDenied:
        audit.log("access_denied", user["login"], item_id, "denied", "чтение истории")
        raise
    return jsonify(audit.entries(item_id))


@app.get("/api/scenario/<item_id>")
def scenario_state(item_id):
    user = _user()
    item = _readable_item(user, item_id)
    sc = engine.SCENARIOS[item["scenario"]]
    return jsonify(scenario=sc["scenario"], title=sc.get("title", ""), state=item["state"],
                   flag=config.flag(sc["feature_flag"]), available=engine.available(item, user),
                   actions=engine.allowed_actions(item, user))


@app.post("/api/scenario/<item_id>/<action>")
def scenario_action(item_id, action):
    user = _user()
    item = _readable_item(user, item_id)
    if item["scenario"] == "family-bonus":
        # Партнёр на стенде только моделирует задержку, сетевого вызова нет.
        with store.family_lock:
            return jsonify(engine.perform(item, action, user))
    return jsonify(engine.perform(item, action, user))


@app.get("/api/audit")
def read_audit():
    access.require_role(_user(), access.SERVICE_ROLES)
    return jsonify(audit.entries())


# ---- только для стенда: в настоящей системе таких точек не бывает ----

@app.get("/api/stand")
def stand_state():
    flags = {sc["feature_flag"]: config.flag(sc["feature_flag"]) for sc in engine.SCENARIOS.values()}
    return jsonify(domain=store.DOMAIN, users=list(store.USERS.values()), flags=flags,
                   partner_mode=config.partner_mode(), partner_timeout_ms=partner.timeout_ms(),
                   now=store.now().isoformat(timespec="seconds"))


@app.post("/api/stand")
def stand_control():
    """Переключить флаг или режим внешней системы, перемотать время, сбросить данные."""
    body = request.get_json(force=True)
    for name, value in (body.get("env") or {}).items():
        if name.startswith("FEATURE_") or name.startswith("PARTNER_"):
            os.environ[name] = str(value)
    if body.get("shift_minutes"):
        store.shift_clock(int(body["shift_minutes"]))
    if body.get("reset"):
        store.reset()
        audit.clear()
    return stand_state()


if __name__ == "__main__":
    app.run(host=os.getenv("STAND_HOST", "127.0.0.1"), port=config.port())
