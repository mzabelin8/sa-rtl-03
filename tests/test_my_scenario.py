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
