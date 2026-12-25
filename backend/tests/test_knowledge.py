import io, pytest, pymupdf
from docx import Document
from .test_api import client, signup, a, b, creds
from backend.app.extraction import extract, validate, crawl
from backend.app.worker import process
from backend.app.knowledge_models import Source
from backend.app.config import settings
from sqlalchemy.orm import Session


def test_files():
    doc = Document()
    doc.add_paragraph("Business knowledge")
    buf = io.BytesIO()
    doc.save(buf)
    assert extract("manual.docx", buf.getvalue()) == "Business knowledge"
    assert extract("products.csv", b"apple,12") == "apple | 12"
    with pytest.raises(ValueError):
        extract("x.pdf", b"Not a PDF")


def test_sources(client, monkeypatch):
    monkeypatch.setattr(settings, "qdrant_url", "")
    c = client
    signup(c)
    bid = c.post(b, json={"name": "Test"}).json()["id"]
    root = "/api/v1/knowledge/"
    params = {"business_id": bid}
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((30, 50), "Delivery takes two days")
        files = {"file": ("a.pdf", pdf.tobytes())}
    assert (
        c.post(
            root + "website", params=params, json={"url": "https://127.0.0.1"}
        ).status_code
        == 422
    )
    r = c.post(root + "upload", params=params, files=files)
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    assert c.post(root + "upload", params=params, files=files).status_code == 409
    path = root + "sources/" + sid
    with Session(c.db) as db:
        process(db, db.get(Source, sid))
        db.commit()
    assert c.get(path, params=params).json()["chunks"] == 1
    assert c.get(path, params=params).json()["preview"] == "Delivery takes two days"
    assert c.post(path + "/reprocess", params=params).status_code == 200
    c.post(a + "register", json={**creds, "email": "second@example.org"})
    other = c.post(b, json={"name": "Other"}).json()["id"]
    assert c.get(path, params=params).status_code == 404
    assert c.get(path, params={"business_id": other}).status_code == 404
    assert c.delete(path, params={"business_id": other}).status_code == 404
    c.post(a + "login", json=creds)
    assert c.delete(path, params=params).status_code == 200
    assert c.get(path, params=params).status_code == 404


def test_robots(monkeypatch):
    from backend.app import extraction
    import httpx

    pages = {
        "https://example.org/robots.txt": "User-agent: *\nDisallow: /private",
        "https://example.org/": '<script>bad</script>Hi<a href="/private">Link</a><a href="/faq">FAQ</a><a href="/missing">404</a>',
        "https://example.org/faq": "Answer",
    }

    def fake_fetch(url, *args):
        if url == "https://example.org/missing":
            req = httpx.Request("GET", url)
            raise httpx.HTTPStatusError("404", request=req, response=httpx.Response(404, request=req))
        return pages[url]

    monkeypatch.setattr(extraction, "fetch", fake_fetch)
    result = crawl("https://example.org/")
    assert "Answer" in result and "bad" not in result
