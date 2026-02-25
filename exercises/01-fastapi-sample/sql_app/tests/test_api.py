from datetime import datetime
from typing import Tuple

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from .. import models


def create_user(client: TestClient, email: str) -> Tuple[int, str]:
    response = client.post(
        "/users",
        json={"email": email, "password": "chimichangas4life"},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert "id" in data
    assert "token" in data
    return data["id"], data["token"]


@pytest.mark.usefixtures("test_db")
def test_create_user_returns_token_and_auth_required(client: TestClient) -> None:
    user_id, token = create_user(client, "deadpool@example.com")

    response = client.get("/users")
    assert response.status_code == 401, response.text

    response = client.get(f"/users/{user_id}", headers={"X-API-TOKEN": token})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["email"] == "deadpool@example.com"
    assert data["id"] == user_id


@pytest.mark.usefixtures("test_db")
def test_protected_endpoints_require_auth(client: TestClient) -> None:
    user_id, _ = create_user(client, "wade-winston-wilson@example.com")

    response = client.get("/users")
    assert response.status_code == 401, response.text

    response = client.get(f"/users/{user_id}")
    assert response.status_code == 401, response.text

    response = client.post(
        f"/users/{user_id}/items",
        json={"title": "Test Item", "description": "This is test item"},
    )
    assert response.status_code == 401, response.text

    response = client.get("/users/9999/items")
    assert response.status_code == 401, response.text

    response = client.get("/items")
    assert response.status_code == 401, response.text

    response = client.patch(
        f"/users/{user_id}/items/1",
        json={"title": "x", "description": "y", "done": True},
    )
    assert response.status_code == 401, response.text

    response = client.delete(f"/users/{user_id}")
    assert response.status_code == 401, response.text


@pytest.mark.usefixtures("test_db")
def test_inactive_user_token_rejected(client: TestClient) -> None:
    operator_id, operator_token = create_user(client, "operator@example.com")
    target_id, target_token = create_user(client, "inactive-me@example.com")
    assert operator_id != target_id

    response = client.delete(
        f"/users/{target_id}", headers={"X-API-TOKEN": operator_token}
    )
    assert response.status_code == 200, response.text

    response = client.get("/users", headers={"X-API-TOKEN": target_token})
    assert response.status_code == 401, response.text


@pytest.mark.usefixtures("test_db")
def test_user_items_filters_and_ordering(
    client: TestClient, db_session: Session
) -> None:
    operator_id, operator_token = create_user(client, "operator2@example.com")
    owner_id, _ = create_user(client, "owner@example.com")
    assert operator_id != owner_id

    item_ids = []
    for title in ("Item A", "Item B", "Item C"):
        response = client.post(
            f"/users/{owner_id}/items",
            headers={"X-API-TOKEN": operator_token},
            json={"title": title, "description": f"{title} desc"},
        )
        assert response.status_code == 200, response.text
        item_ids.append(response.json()["id"])

    created_ats = [
        datetime.strptime("2023-01-01T00:00:00", "%Y-%m-%dT%H:%M:%S"),
        datetime.strptime("2023-01-03T12:00:00", "%Y-%m-%dT%H:%M:%S"),
        datetime.strptime("2023-01-03T00:00:00", "%Y-%m-%dT%H:%M:%S"),
    ]
    for item_id, created_at in zip(item_ids, created_ats, strict=True):
        db_item = (
            db_session.query(models.Item).filter(models.Item.id == item_id).first()
        )
        assert db_item is not None
        db_item.created_at = created_at
    db_session.commit()

    response = client.patch(
        f"/users/{owner_id}/items/{item_ids[2]}",
        headers={"X-API-TOKEN": operator_token},
        json={"done": True},
    )
    assert response.status_code == 200, response.text

    response = client.get(
        f"/users/{owner_id}/items",
        headers={"X-API-TOKEN": operator_token},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert [item["id"] for item in data] == [item_ids[1], item_ids[2], item_ids[0]]

    response = client.get(
        f"/users/{owner_id}/items",
        headers={"X-API-TOKEN": operator_token},
        params={"date": "20230103"},
    )
    assert response.status_code == 200, response.text
    assert [item["id"] for item in response.json()] == [item_ids[1], item_ids[2]]

    response = client.get(
        f"/users/{owner_id}/items",
        headers={"X-API-TOKEN": operator_token},
        params={"done": "true"},
    )
    assert response.status_code == 200, response.text
    assert [item["id"] for item in response.json()] == [item_ids[2]]

    response = client.get(
        "/items",
        headers={"X-API-TOKEN": operator_token},
        params={"date": "20230103", "done": "false"},
    )
    assert response.status_code == 200, response.text
    assert [item["id"] for item in response.json()] == [item_ids[1]]


@pytest.mark.usefixtures("test_db")
def test_delete_user_success_and_reassign_items(client: TestClient) -> None:
    first_user_id, first_user_token = create_user(client, "first@example.com")
    second_user_id, _ = create_user(client, "second@example.com")

    response = client.post(
        f"/users/{second_user_id}/items",
        headers={"X-API-TOKEN": first_user_token},
        json={"title": "Delegated", "description": "handover"},
    )
    assert response.status_code == 200, response.text
    item_id = response.json()["id"]

    response = client.delete(
        f"/users/{second_user_id}",
        headers={"X-API-TOKEN": first_user_token},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["id"] == second_user_id
    assert data["reassigned_to"] == first_user_id
    assert data["reassigned_items"] == 1

    response = client.get(
        f"/users/{second_user_id}",
        headers={"X-API-TOKEN": first_user_token},
    )
    assert response.status_code == 404, response.text

    response = client.get("/items", headers={"X-API-TOKEN": first_user_token})
    assert response.status_code == 200, response.text
    assert response.json()[0]["id"] == item_id
    assert response.json()[0]["owner_id"] == first_user_id


@pytest.mark.usefixtures("test_db")
def test_delete_user_not_found(client: TestClient) -> None:
    _, token = create_user(client, "admin@example.com")
    response = client.delete("/users/9999", headers={"X-API-TOKEN": token})
    assert response.status_code == 404, response.text


@pytest.mark.usefixtures("test_db")
def test_delete_last_active_user_with_items_returns_409(client: TestClient) -> None:
    only_user_id, token = create_user(client, "only-user@example.com")

    response = client.post(
        f"/users/{only_user_id}/items",
        headers={"X-API-TOKEN": token},
        json={"title": "Lonely Item", "description": "cannot reassign"},
    )
    assert response.status_code == 200, response.text

    response = client.delete(f"/users/{only_user_id}", headers={"X-API-TOKEN": token})
    assert response.status_code == 409, response.text

    response = client.get(f"/users/{only_user_id}", headers={"X-API-TOKEN": token})
    assert response.status_code == 200, response.text
