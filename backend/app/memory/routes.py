"""Conversation, preference, and project-note endpoints."""
import time
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Query, Response

from app.memory.database import connection
from app.memory.schemas import ConversationData, ProjectNoteCreate, UserPreferences

router = APIRouter(prefix="/memory", tags=["Memory"])


def _conversation_dict(db, conversation_id: str):
    row = db.execute(
        "SELECT id, title, updated_at FROM conversations WHERE id = ?",
        (conversation_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    messages = db.execute(
        """SELECT id, role, content, created_at FROM messages
           WHERE conversation_id = ? ORDER BY created_at, id""",
        (conversation_id,),
    ).fetchall()
    return {
        "id": row["id"], "title": row["title"], "updatedAt": row["updated_at"],
        "messages": [{"id": m["id"], "role": m["role"],
                      "content": m["content"], "createdAt": m["created_at"]}
                     for m in messages],
    }


@router.get("/conversations")
def list_conversations(limit: int = Query(100, ge=1, le=500)):
    with connection() as db:
        rows = db.execute(
            "SELECT id, title, updated_at FROM conversations "
            "ORDER BY updated_at DESC LIMIT ?", (limit,),
        ).fetchall()
    return {"conversations": [
        {"id": row["id"], "title": row["title"], "updatedAt": row["updated_at"]}
        for row in rows
    ]}


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: UUID):
    with connection() as db:
        return _conversation_dict(db, str(conversation_id))


@router.put("/conversations/{conversation_id}")
def save_conversation(conversation_id: UUID, payload: ConversationData):
    if conversation_id != payload.id:
        raise HTTPException(status_code=400, detail="Conversation ID mismatch")
    with connection() as db:
        created = payload.messages[0].createdAt if payload.messages else payload.updatedAt
        db.execute(
            """INSERT INTO conversations(id, title, created_at, updated_at)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET
                   title=excluded.title, updated_at=excluded.updated_at""",
            (str(payload.id), payload.title, created, payload.updatedAt),
        )
        # Replacing the snapshot is atomic: commit happens after ALL messages are stored.
        db.execute("DELETE FROM messages WHERE conversation_id = ?", (str(payload.id),))
        db.executemany(
            """INSERT INTO messages(id, conversation_id, role, content, created_at)
               VALUES (?, ?, ?, ?, ?)""",
            [(str(m.id), str(payload.id), m.role, m.content, m.createdAt)
             for m in payload.messages],
        )
    return {"saved": True, "id": str(payload.id)}


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: UUID):
    with connection() as db:
        result = db.execute("DELETE FROM conversations WHERE id = ?", (str(conversation_id),))
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Conversation not found")
    return Response(status_code=204)


@router.get("/preferences", response_model=UserPreferences)
def get_preferences():
    with connection() as db:
        rows = db.execute("SELECT key, value FROM preferences").fetchall()
    return UserPreferences(**{r["key"]: r["value"] for r in rows})


@router.put("/preferences", response_model=UserPreferences)
def save_preferences(payload: UserPreferences):
    with connection() as db:
        for key, value in payload.model_dump().items():
            db.execute(
                """INSERT INTO preferences(key, value) VALUES (?, ?)
                   ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
                (key, value),
            )
    return payload


@router.get("/notes")
def list_notes(project_key: str = Query(pattern=r"^[a-zA-Z0-9_.-]{1,80}$")):
    with connection() as db:
        rows = db.execute(
            """SELECT id, project_key, title, content, updated_at FROM project_notes
               WHERE project_key = ? ORDER BY updated_at DESC""",
            (project_key,),
        ).fetchall()
    return {"notes": [{"id": r["id"], "project_key": r["project_key"],
                       "title": r["title"], "content": r["content"],
                       "updatedAt": r["updated_at"]} for r in rows]}


@router.post("/notes", status_code=201)
def create_note(payload: ProjectNoteCreate):
    note_id, now = str(uuid4()), int(time.time() * 1000)
    with connection() as db:
        db.execute(
            """INSERT INTO project_notes(id, project_key, title, content, updated_at)
               VALUES (?, ?, ?, ?, ?)""",
            (note_id, payload.project_key, payload.title, payload.content, now),
        )
    return {"id": note_id, **payload.model_dump(), "updatedAt": now}


@router.delete("/notes/{note_id}", status_code=204)
def delete_note(note_id: UUID):
    with connection() as db:
        result = db.execute("DELETE FROM project_notes WHERE id = ?", (str(note_id),))
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Note not found")
    return Response(status_code=204)
