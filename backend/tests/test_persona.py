import json
from types import SimpleNamespace
from sqlalchemy.orm import Session

from .test_api import a, b, client, creds, signup
from backend.app import gemini, rag, vectors
from backend.app.config import settings
from backend.app.knowledge_models import Chunk, Source


def _seed_indexed_doc(db, bid: str, title: str, content: str):
    s = Source(
        business_id=bid,
        content=content,
        kind="text",
        title=title,
        fingerprint=f"fp-{title}-{len(content)}",
        status="Indexed",
        indexed_model=settings.embedding_model,
        vector_store=vectors.store_key(),
    )
    db.add(s)
    db.flush()
    c = Chunk(business_id=bid, source_id=s.id, content=content, position=0)
    db.add(c)
    db.commit()
    return s, c


def _mock_retrieval(monkeypatch, c: Chunk, score: float = 0.92):
    point = SimpleNamespace(id=c.id, payload=vectors.metadata(c), score=score)
    monkeypatch.setattr(gemini, "embed", lambda texts: [[1.0]])
    monkeypatch.setattr(vectors, "search", lambda *args: [point])


def test_persona_detection_first_person_and_tenant_isolation(client, monkeypatch):
    # Ensure non-empty settings so rag.answer proceeds to retrieval/generation
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")
    monkeypatch.setattr(settings, "generation_model", "gemini-2.5-flash")
    monkeypatch.setattr(settings, "embedding_model", "text-embedding-004")
    monkeypatch.setattr(settings, "qdrant_url", "http://localhost:6333")

    # Tenant A: Personal portfolio (third-person resume text, auto mode -> first_person_singular)
    signup(client)
    portfolio_id = client.post(
        b,
        json={
            "name": "Arjun Portfolio",
            "industry": "Personal Portfolio",
            "description": "Computer Science graduate portfolio and resume",
        },
    ).json()["id"]
    doc_a = "Arjun completed his UG degree in Computer Science in 2024. His technical skills include Python, FastAPI, and MySQL."
    with Session(client.db, expire_on_commit=False) as db:
        _, chunk_a = _seed_indexed_doc(db, portfolio_id, "Resume", doc_a)

    # Status endpoint shows inferred personal portfolio persona without touching owner config
    st_a = client.get("/api/v1/ai/status", params={"business_id": portfolio_id}).json()
    assert st_a["resolved_persona"]["identity_type"] == "personal_portfolio"
    assert st_a["resolved_persona"]["speaking_voice"] == "first_person_singular"

    captured_payloads = []

    def fake_generate(system, body, schema, kind="generation"):
        data = json.loads(body)
        captured_payloads.append((kind, system, data))
        if kind == "verification":
            return rag.Verdict(supported=True, relevant=True, safe=True)
        voice = data["persona"]["speaking_voice"]
        if voice == "first_person_singular":
            if data["language"] == "Tamil":
                ans = "நான் 2024 இல் Computer Science பிரிவில் UG degree முடித்தேன். எனது திறன்கள் Python, FastAPI மற்றும் MySQL ஆகும்."
            else:
                ans = "I completed my UG degree in Computer Science in 2024. My technical skills include Python, FastAPI, and MySQL."
            return rag.Draft(answer=ans, evidence=[rag.Evidence(number=1, quote=doc_a)])
        elif voice == "third_person":
            return rag.Draft(
                answer="Arjun completed his UG degree in Computer Science in 2024.",
                evidence=[rag.Evidence(number=1, quote=doc_a)],
            )
        return rag.Draft(
            answer="We offer electronics and accessories with a 7-day return policy.",
            evidence=[rag.Evidence(number=1, quote=data["documents"][0]["text"])],
        )

    monkeypatch.setattr(gemini, "generate", fake_generate)
    _mock_retrieval(monkeypatch, chunk_a)

    res_a = client.post(
        "/api/v1/ai/test",
        params={"business_id": portfolio_id},
        json={"question": "Tell me about your education."},
    )
    assert res_a.status_code == 200
    body_a = res_a.json()
    assert body_a["outcome"] == "answered"
    assert body_a["answer"].startswith("I completed my UG degree")
    assert body_a["persona"]["identity_type"] == "personal_portfolio"
    assert "Arjun has" not in body_a["answer"]

    # Prompt verification: checks that system instructions forbid third person and enforce AI transparency
    gen_sys, gen_data = captured_payloads[0][1], captured_payloads[0][2]
    assert "I, me, my" in gen_data["persona"]["pronouns"]
    assert "Never claim to be a human" in gen_sys

    # Tamil follow-up preserves personal portfolio first-person voice
    res_ta = client.post(
        "/api/v1/ai/test",
        params={"business_id": portfolio_id},
        json={"question": "உங்கள் கல்வி பற்றி கூறுங்கள்.", "session_id": body_a["session_id"]},
    ).json()
    assert res_ta["outcome"] == "answered" and res_ta["language"] == "Tamil"
    assert "நான்" in res_ta["answer"]

    # Third-person override works when owner explicitly requests third_person
    assert (
        client.put(
            "/api/v1/ai/assistant",
            params={"business_id": portfolio_id},
            json={"speaking_perspective": "third_person", "instructions": "Keep replies direct."},
        ).status_code
        == 200
    )
    res_tp = client.post(
        "/api/v1/ai/test",
        params={"business_id": portfolio_id},
        json={"question": "Tell me about your education."},
    ).json()
    assert res_tp["persona"]["speaking_voice"] == "third_person"
    assert captured_payloads[-2][2]["style"]["instructions"] == "Keep replies direct."

    # Tenant B: E-commerce store in same DB stays completely isolated from Tenant A
    other_creds = {**creds, "email": "store-owner@example.org"}
    client.post(a + "register", json=other_creds)
    store_id = client.post(
        b,
        json={
            "name": "Nova Wear",
            "industry": "E-commerce Retail",
            "description": "Online store for clothing, accessories, shipping and return policy.",
        },
    ).json()["id"]
    doc_b = "Nova Wear online store sells clothing and accessories with a 7-day return policy."
    with Session(client.db, expire_on_commit=False) as db:
        _, chunk_b = _seed_indexed_doc(db, store_id, "Store Catalog", doc_b)

    # Tenant B cannot read Tenant A's assistant persona settings
    assert client.get("/api/v1/ai/assistant", params={"business_id": portfolio_id}).status_code == 404

    _mock_retrieval(monkeypatch, chunk_b)
    res_b = client.post(
        "/api/v1/ai/test",
        params={"business_id": store_id},
        json={"question": "What products do you sell?"},
    ).json()
    assert res_b["outcome"] == "answered"
    assert res_b["persona"]["identity_type"] == "ecommerce_store"
    assert res_b["persona"]["speaking_voice"] == "first_person_plural"
    assert res_b["answer"].startswith("We offer")


def test_restaurant_inference_unknown_fallback_and_ai_transparency(client, monkeypatch):
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")
    monkeypatch.setattr(settings, "generation_model", "gemini-2.5-flash")
    monkeypatch.setattr(settings, "embedding_model", "text-embedding-004")
    monkeypatch.setattr(settings, "qdrant_url", "http://localhost:6333")

    signup(client)
    rest_id = client.post(
        b,
        json={
            "name": "Spice Garden",
            "industry": "Hospitality",
            "description": "South Indian restaurant serving vegetarian and non-vegetarian dishes for dine-in and takeaway.",
        },
    ).json()["id"]
    menu_doc = "Our menu includes vegetarian meals, biryani, and South Indian dine-in dishes."
    with Session(client.db, expire_on_commit=False) as db:
        _, chunk = _seed_indexed_doc(db, rest_id, "Menu", menu_doc)

    st = client.get("/api/v1/ai/status", params={"business_id": rest_id}).json()
    assert st["resolved_persona"]["identity_type"] == "restaurant"
    assert st["resolved_persona"]["speaking_voice"] == "first_person_plural"

    # Low-score search + identity question ("Who are you?") returns transparent AI intro (never claims human)
    monkeypatch.setattr(gemini, "embed", lambda texts: [[1.0]])
    monkeypatch.setattr(vectors, "search", lambda *args: [])
    who = client.post(
        "/api/v1/ai/test",
        params={"business_id": rest_id},
        json={"question": "Who are you?"},
    ).json()
    assert who["outcome"] == "answered"
    assert "AI assistant" in who["answer"] and "Spice Garden" in who["answer"]

    # Low-score search + unknown factual question returns fallback without hallucinating
    unk = client.post(
        "/api/v1/ai/test",
        params={"business_id": rest_id},
        json={"question": "Do you offer free gold coins with dinner?"},
    ).json()
    assert unk["outcome"] == "unanswered"

    # Verification rejection prevents ungrounded first-person fabrication
    _mock_retrieval(monkeypatch, chunk)
    monkeypatch.setattr(
        gemini,
        "generate",
        lambda system, body, schema, kind="generation": (
            rag.Verdict(supported=False, relevant=True, safe=True)
            if kind == "verification"
            else rag.Draft(
                answer="We offer free delivery in 5 minutes everywhere.",
                evidence=[rag.Evidence(number=1, quote=menu_doc)],
            )
        ),
    )
    rej = client.post(
        "/api/v1/ai/test",
        params={"business_id": rest_id},
        json={"question": "How fast do you deliver?"},
    ).json()
    assert rej["outcome"] == "unanswered"


def test_default_language_preference(client):
    signup(client)
    bid = client.post(b, json={"name": "Chennai Crafts"}).json()["id"]
    client.put(
        "/api/v1/ai/assistant",
        params={"business_id": bid},
        json={"default_language": "Tamil"},
    )
    prefs = rag.Preferences(default_language="Tamil")
    assert rag.language("What do you sell?", prefs) == "Tamil"
    assert rag.language("What do you sell?", rag.Preferences(default_language="auto")) == "English"
    assert rag.language("விலை என்ன?", rag.Preferences(default_language="English")) == "Tamil"
