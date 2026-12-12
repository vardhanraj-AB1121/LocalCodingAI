"""Local ChromaDB with explicit Ollama embeddings, avoiding cloud inference."""
from hashlib import sha256
import httpx
from .config import CHROMA_ROOT

EMBED_MODEL = "all-minilm"
OLLAMA_URL = "http://127.0.0.1:11434"


def collection_for(project: str):
    try:
        import chromadb
        from chromadb.config import Settings
    except ImportError as exc:
        raise ValueError("ChromaDB missing. Install Stage 4 requirements.") from exc
    CHROMA_ROOT.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(
        path=str(CHROMA_ROOT), settings=Settings(anonymized_telemetry=False)
    )
    name = "repo_" + sha256(project.encode()).hexdigest()[:24]
    return client.get_or_create_collection(name=name, embedding_function=None)


def embeddings(texts: list[str]) -> list[list[float]]:
    try:
        with httpx.Client(timeout=180.0) as client:
            response = client.post(f"{OLLAMA_URL}/api/embed", json={
                "model": EMBED_MODEL, "input": texts, "keep_alive": "5m",
                "truncate": True,
            })
            response.raise_for_status()
            items = response.json()["embeddings"]
        if len(items) != len(texts):
            raise ValueError("Ollama returned an unexpected number of embedding vectors.")
        return items
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            raise ValueError("Embedding model not installed: run ollama pull all-minilm") from exc
        raise ValueError(f"Ollama embedding error: HTTP {exc.response.status_code}") from exc
    except httpx.HTTPError as exc:
        raise ValueError("Ollama embedding service unavailable.") from exc


def sync_vectors(project: str, chunks: list[dict]) -> None:
    collection = collection_for(project)
    current = set(collection.get(include=[])["ids"])
    wanted = {chunk["id"] for chunk in chunks}
    updates = [chunk for chunk in chunks if chunk["id"] not in current]
    for offset in range(0, len(updates), 12):
        batch = updates[offset:offset + 12]
        vectors = embeddings([x["content"] for x in batch])
        collection.upsert(ids=[x["id"] for x in batch],
                          documents=[x["content"] for x in batch],
                          embeddings=vectors,
                          metadatas=[{"path": x["path"], "line": x["start_line"]} for x in batch])
    old = list(current - wanted)
    for offset in range(0, len(old), 100):
        collection.delete(ids=old[offset:offset + 100])


def semantic_search(project: str, query: str, limit: int = 6) -> list[dict]:
    collection = collection_for(project)
    if collection.count() == 0:
        return []
    result = collection.query(query_embeddings=embeddings([query]),
                              n_results=min(limit, collection.count()),
                              include=["documents", "metadatas", "distances"])
    output = []
    for text, meta, distance in zip(result["documents"][0], result["metadatas"][0], result["distances"][0]):
        output.append({"path": meta["path"], "line": meta["line"],
                       "snippet": text, "score": round(1.0 / (1.0 + max(0, distance)), 4),
                       "kind": "semantic"})
    return output
