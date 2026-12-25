from types import SimpleNamespace
import pytest
from sqlalchemy.orm import Session
from qdrant_client import QdrantClient, models
from .test_api import client, signup, b, creds, a
from backend.app import worker, vectors
from backend.app.knowledge_models import Source
from backend.app.config import settings


def test_vector_lifecycle(client, monkeypatch):
    # Real in-process Qdrant storage with deterministic test vectors, no external Gemini.
    store = QdrantClient(":memory:")
    monkeypatch.setattr(settings, "qdrant_url", "memory-test")
    monkeypatch.setattr(vectors, "qdrant", lambda: store)
    monkeypatch.setattr(vectors, "embed", lambda texts: [[0.1, 0.9] for _ in texts])
    signup(client)
    bid = client.post(b, json={"name": "Knowledge"}).json()["id"]
    params = {"business_id": bid}
    root = "/api/v1/knowledge/"
    sid = client.post(
        root + "manual", params=params, json={"title": "Text", "content": "a" * 3000}
    ).json()["id"]
    path = root + "sources/" + sid
    with Session(client.db) as db:
        s = db.get(Source, sid)
        worker.process(db, s)
        assert s.status == "Extracted"
        s.status = worker.PENDING
        s.vector_store = vectors.store_key()
        db.commit()
        with monkeypatch.context() as patch:
            patch.setattr(
                store,
                "upsert",
                lambda *args, **kwargs: SimpleNamespace(
                    status=models.UpdateStatus.ACKNOWLEDGED
                ),
            )
            with pytest.raises(RuntimeError):
                worker.process(db, s)
            assert s.status == worker.PENDING
        worker.process(db, s)
        assert s.status == "Indexed"
        db.commit()
        assert store.count(vectors.collection).count == 3
        store.upsert(
            vectors.collection,
            [
                models.PointStruct(
                    id=1,
                    vector=[0.1, 0.9],
                    payload={"business": "other", "source": sid},
                )
            ],
        )
    assert client.post(path + "/reprocess", params=params).status_code == 200
    with monkeypatch.context() as patch:
        patch.setattr(settings, "qdrant_url", "")
        assert client.delete(path, params=params).status_code == 503
        assert client.get(path, params=params).status_code == 200
    assert client.delete(path, params=params).status_code == 200
    assert store.count(vectors.collection).count == 1
    assert store.retrieve(vectors.collection, [1])[0].payload["business"] == "other"
    store.close()


def test_all_knowledge_permissions(client):
    signup(client)
    first = client.post(b, json={"name": "First"}).json()["id"]
    root = "/api/v1/knowledge/"
    manual = {"title": "First", "content": "Private"}
    sid = client.post(
        root + "manual", params={"business_id": first}, json=manual
    ).json()["id"]
    client.post(a + "register", json={**creds, "email": "person2@example.org"})
    second = client.post(b, json={"name": "Second"}).json()["id"]
    for bid in [first, second]:
        params = {"business_id": bid}
        path = root + "sources/" + sid
        assert client.get(path, params=params).status_code == 404
        for act in ["retry", "reprocess"]:
            assert client.post(path + "/" + act, params=params).status_code == 404
        assert client.delete(path, params=params).status_code == 404
    params = {"business_id": first}
    assert client.get(root + "sources", params=params).status_code == 404
    assert client.post(root + "manual", params=params, json=manual).status_code == 404
    assert (
        client.post(
            root + "website", params=params, json={"url": "https://example.com/"}
        ).status_code
        == 404
    )
    assert (
        client.post(
            root + "upload", params=params, files={"file": ("x.txt", b"private")}
        ).status_code
        == 404
    )
    params = {"business_id": second}
    assert (
        client.post(
            root + "upload",
            params=params,
            files={"file": ("invalid.txt", bytes(5242881))},
        ).status_code
        == 413
    )
    assert client.post(root + "manual", params=params, json=manual).status_code == 201


def test_cleanup_after_interrupted_embedding_batch(client, monkeypatch):
    from sqlalchemy.orm import sessionmaker

    store = QdrantClient(":memory:")
    monkeypatch.setattr(worker, "Session", sessionmaker(client.db))
    monkeypatch.setattr(worker, "configured", lambda: True)
    monkeypatch.setattr(settings, "qdrant_url", "memory-test")
    monkeypatch.setattr(vectors, "qdrant", lambda: store)
    calls = []

    def embed(texts):
        calls.append(len(texts))
        if len(calls) > 1:
            raise TimeoutError()
        return [[0.1, 0.9] for _ in texts]

    monkeypatch.setattr(vectors, "embed", embed)
    signup(client)
    bid = client.post(b, json={"name": "Batch test"}).json()["id"]
    params = {"business_id": bid}
    root = "/api/v1/knowledge/"
    sid = client.post(
        root + "manual",
        params=params,
        json={"title": "Document", "content": "a" * 25000},
    ).json()["id"]
    path = root + "sources/" + sid
    for _ in range(4):
        assert worker.run_once(bid)
    state = client.get(path, params=params).json()
    assert state["status"] == "Embedding pending" and state["attempts"] == 1
    assert store.count(vectors.collection).count == 16
    assert client.delete(path, params=params).status_code == 200
    assert store.count(vectors.collection).count == 0
    store.close()
