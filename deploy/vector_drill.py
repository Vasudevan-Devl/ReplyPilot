"""Test local staging snapshot recovery using two disposable collections."""

from uuid import uuid4
import json
import httpx
from stage import CONFIG, QDRANT


def run():
    cfg = json.loads(CONFIG.read_text())
    assert cfg["QDRANT_URL"] == QDRANT
    source = "/collections/drill_" + uuid4().hex
    restored = "/collections/restore_" + uuid4().hex
    with httpx.Client(
        base_url=QDRANT,
        headers={"api-key": cfg["QDRANT_API_KEY"]},
        trust_env=False,
        timeout=60,
    ) as c:
        assert httpx.get(QDRANT + "/collections", trust_env=False).status_code in (
            401,
            403,
        )
        c.put(
            source, json={"vectors": {"size": 2, "distance": "Cosine"}}
        ).raise_for_status()
        try:
            point = dict(id=1, vector=[1.0, 0.0], payload={"check": "staging restore"})
            c.put(
                source + "/points?wait=true", json={"points": [point]}
            ).raise_for_status()
            snap = (
                c.post(source + "/snapshots?wait=true")
                .raise_for_status()
                .json()["result"]["name"]
            )
            data = c.get(source + "/snapshots/" + snap).raise_for_status().content
            c.post(
                restored + "/snapshots/upload?priority=snapshot&wait=true",
                files={"snapshot": (snap, data)},
            ).raise_for_status()
            row = c.get(restored + "/points/1").raise_for_status().json()["result"]
            assert (
                row["payload"] == point["payload"] and row["vector"] == point["vector"]
            )
            print("Snapshot download, upload and restored vector and metadata verified")
        finally:
            for name in [restored, source]:
                if c.get(name).is_success:
                    c.delete(name).raise_for_status()
            print("Temporary collections removed")


if __name__ == "__main__":
    run()
