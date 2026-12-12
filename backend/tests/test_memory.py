"""Tests run against a temporary database, never the user's real conversations."""
import uuid

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.memory import database
from app.memory.context import preference_messages


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "test_memory.db")
    # context.py imported DB_PATH by value; update it for this isolated test too.
    from app.memory import context
    monkeypatch.setattr(context, "DB_PATH", database.DB_PATH)
    with TestClient(app) as test_client:
        yield test_client


def sample_conversation():
    conversation_id = str(uuid.uuid4())
    return conversation_id, {
        "id": conversation_id,
        "title": "Python project",
        "updatedAt": 1733000000000,
        "messages": [
            {"id": str(uuid.uuid4()), "role": "user",
             "content": "Build an API", "createdAt": 1733000000000},
            {"id": str(uuid.uuid4()), "role": "assistant",
             "content": "Use FastAPI", "createdAt": 1733000001000},
        ],
    }


def test_conversation_round_trip(client):
    conversation_id, data = sample_conversation()
    saved = client.put(f"/memory/conversations/{conversation_id}", json=data)
    assert saved.status_code == 200

    result = client.get(f"/memory/conversations/{conversation_id}")
    assert result.status_code == 200
    assert result.json() == data

    listing = client.get("/memory/conversations")
    assert listing.status_code == 200
    assert listing.json()["conversations"][0]["id"] == conversation_id


def test_conversation_update_is_atomic_snapshot(client):
    conversation_id, data = sample_conversation()
    client.put(f"/memory/conversations/{conversation_id}", json=data)
    data["messages"] = data["messages"][:1]
    data["title"] = "Updated"
    assert client.put(f"/memory/conversations/{conversation_id}", json=data).status_code == 200
    result = client.get(f"/memory/conversations/{conversation_id}").json()
    assert len(result["messages"]) == 1
    assert result["title"] == "Updated"


def test_delete_conversation_cascades(client):
    conversation_id, data = sample_conversation()
    client.put(f"/memory/conversations/{conversation_id}", json=data)
    assert client.delete(f"/memory/conversations/{conversation_id}").status_code == 204
    assert client.get(f"/memory/conversations/{conversation_id}").status_code == 404
    with database.connection() as db:
        count = db.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
    assert count == 0


def test_invalid_payload_and_id_mismatch(client):
    conversation_id, data = sample_conversation()
    assert client.put(f"/memory/conversations/{uuid.uuid4()}", json=data).status_code == 400
    data["messages"][0]["role"] = "system"
    assert client.put(f"/memory/conversations/{conversation_id}", json=data).status_code == 422


def test_preferences_persist_and_reach_model_context(client):
    payload = {"language": "Python", "framework": "FastAPI", "code_style": "Type hints"}
    assert client.put("/memory/preferences", json=payload).status_code == 200
    assert client.get("/memory/preferences").json() == payload
    context = preference_messages()
    assert len(context) == 1
    assert "Type hints" in context[0]["content"]


def test_project_notes(client):
    payload = {"project_key": "my_api", "title": "Decision", "content": "Use SQLite"}
    response = client.post("/memory/notes", json=payload)
    assert response.status_code == 201
    note_id = response.json()["id"]
    listing = client.get("/memory/notes", params={"project_key": "my_api"})
    assert len(listing.json()["notes"]) == 1
    assert client.delete(f"/memory/notes/{note_id}").status_code == 204
    assert client.get("/memory/notes", params={"project_key": "my_api"}).json() == {"notes": []}
