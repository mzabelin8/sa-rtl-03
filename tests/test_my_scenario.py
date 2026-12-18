"""RTL-03. В семье 100 бонусов, два разных чека по 80."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from app import audit, store
from tests.helpers import as_user


def post(client, action, item="FB-102", user="owner_a"):
    return client.post(f"/api/scenario/{item}/{action}", headers=as_user(user))


def test_negative(client):
    item = store.ITEMS["FB-102"]
    item["limit"] = 79
    response = post(client, "reserve")
    assert response.status_code == 422
    assert "лимит" in response.json["error"]
    assert item["state"] == "ACTIVE" and item["spent"] == 0
    assert audit.entries(item["id"])[-1]["result"] == "rejected"


def test_corner_case(client):
    item = store.ITEMS["FB-102"]
    assert item["limit"] == 80
    assert post(client, "reserve").json["state"] == "RESERVED"
    assert item["spent"] == 0
    assert post(client, "confirm").json["state"] == "ACTIVE"
    assert item["spent"] == 80
    assert post(client, "confirm").status_code == 409
    assert item["spent"] == 80


def balance(client):
    return client.get("/api/items/FB-102", headers=as_user("owner_a")).json["balance"]


def test_rule_exact_balance_and_one_short(client):
    from app.rules import can_reserve_family_bonus
    other = store.ITEMS["FB-101"]
    other.update(state="ACTIVE", spent=20)
    item = store.ITEMS["FB-102"]
    assert store.family_available("F1") == 80
    assert can_reserve_family_bonus(item, store.USERS["owner_a"])[0]
    other["spent"] += 1
    assert not can_reserve_family_bonus(item, store.USERS["owner_a"])[0]


def test_two_channels_one_reserve(client):
    assert "balance" not in client.get("/api/items/FB-101", headers=as_user("member_b")).json
    assert post(client, "accept_invite", "FB-101", "member_b").status_code == 200
    barrier = Barrier(2)

    def pay(pair):
        with client.application.test_client() as channel:
            barrier.wait(timeout=5)
            return post(channel, "reserve", *pair).status_code

    pairs = [("FB-101", "member_b"), ("FB-102", "owner_a")]
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(pay, pairs)) == [200, 422]
    assert balance(client) == 20
    winner = next(pair for pair in pairs if store.ITEMS[pair[0]]["state"] == "RESERVED")
    assert post(client, "confirm", *winner).json["applied"] == 1
    assert balance(client) == 20


def test_cancel_releases_once(client):
    assert post(client, "reserve").json["state"] == "RESERVED"
    assert balance(client) == 20
    assert post(client, "cancel").json["state"] == "ACTIVE"
    assert post(client, "cancel").status_code == 409
    assert post(client, "reserve").status_code == 422
    assert balance(client) == 100


@pytest.mark.parametrize("mode,expected", [("down", "fallback"), ("slow", "fallback"), ("bad_data", "review")])
def test_failure_never_loses_reserve(client, monkeypatch, mode, expected):
    monkeypatch.setenv("PARTNER_MODE", mode)
    assert post(client, "reserve").json["result"] == expected
    assert balance(client) == 100
    monkeypatch.setenv("PARTNER_MODE", "ok")
    post(client, "reserve")
    monkeypatch.setenv("PARTNER_MODE", mode)
    response = post(client, "confirm").json
    assert (response["result"], response["state"]) == (expected, "RESERVED")
    assert balance(client) == 20
    assert store.ITEMS["FB-102"]["spent"] == 0
    monkeypatch.setenv("PARTNER_MODE", "duplicate")
    assert post(client, "confirm").json["applied"] == 1
    assert post(client, "reserve").status_code == 422
    assert balance(client) == 20


def test_pilot_and_off(client, monkeypatch):
    monkeypatch.setenv("FEATURE_FAMILY_BONUS", "off")
    assert post(client, "reserve").status_code == 404
    monkeypatch.setenv("FEATURE_FAMILY_BONUS", "pilot")
    assert post(client, "accept_invite", "FB-101", "member_b").status_code == 404
    assert post(client, "reserve").status_code == 200


def test_support_read_only(client):
    assert post(client, "reserve", user="support").status_code == 403
    assert client.get("/api/audit", headers=as_user("owner_a")).status_code == 403
    log = client.get("/api/audit", headers=as_user("support")).json
    assert (log[-1]["event"], log[-1]["user"], log[-1]["result"]) == ("access_denied", "support", "denied")
    assert balance(client) == 100


@pytest.mark.parametrize("delay,result,left", [(1500, "done", 20), (1501, "fallback", 100)])
def test_partner_deadline(client, monkeypatch, delay, result, left):
    monkeypatch.setenv("PARTNER_MODE", "slow")
    monkeypatch.setenv("PARTNER_SLOW_LATENCY_MS", str(delay))
    assert post(client, "reserve").json["result"] == result
    assert balance(client) == left


@pytest.mark.parametrize("login", ["member_b", "cashier", "marketer", "system"])
def test_other_users_cannot_see_purchase(client, login):
    headers = as_user(login)
    assert all(row["id"] != "FB-102" for row in client.get("/api/items", headers=headers).json)
    for endpoint in ("items/FB-102", "items/FB-102/history", "scenario/FB-102", "audit"):
        assert client.get("/api/" + endpoint, headers=headers).status_code == 403
    assert post(client, "reserve", user=login).status_code == 403
    assert balance(client) == 100
