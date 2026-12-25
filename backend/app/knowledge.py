from fastapi import APIRouter, Depends, HTTPException, UploadFile, Request
from pydantic import BaseModel, Field, HttpUrl
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from .businesses import tenant, require, dbdep, Session
from .auth import digest
from .knowledge_models import Source, Chunk
from .extraction import clean, extract, validate
from .worker import configured

router = APIRouter(prefix="/knowledge")


def manager(ctx=Depends(tenant)):
    require(ctx[1], "owner", "admin")
    return ctx[0].id


scope = Depends(manager)


class Manual(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=400000)


class Website(BaseModel):
    url: HttpUrl


def view(s):
    return dict(
        id=s.id,
        title=s.title,
        kind=s.title.rsplit(".", 1)[-1].upper() if s.kind == "file" else s.kind,
        attempts=s.attempts,
        failure=s.failure,
        retry_at=s.retry_at,
        created=s.created_at,
        needs_setup=s.status == "Embedding pending" and not configured(),
        chunks=s.count,
        status=s.status,
        updated=s.updated_at,
    )


def insert(db, bid, title, kind, text):
    try:
        text = clean(text)
    except ValueError:
        raise HTTPException(422, "Provide readable text under 400,000 characters.")
    item = Source(
        business_id=bid,
        title=title[:220],
        kind=kind,
        content=text,
        fingerprint=digest(text),
    )
    db.add(item)
    try:
        db.commit()
    except IntegrityError:
        raise HTTPException(409, "This source already exists.")
    return view(item)


@router.post("/manual", status_code=201)
def manual(data: Manual, bid=scope, db: Session = dbdep):
    return insert(db, bid, data.title, "text", data.content)


@router.post("/website", status_code=201)
def website(data: Website, bid=scope, db: Session = dbdep):
    url = str(data.url).split("#")[0]
    if len(url) > 220:
        raise HTTPException(422, "Use a URL of at most 220 characters.")
    try:
        validate(url)
    except (OSError, ValueError):
        raise HTTPException(
            422, "Use a public HTTPS page without a query or credentials."
        )
    return insert(db, bid, url, "website", url)


@router.post("/upload", status_code=201)
def upload(file: UploadFile, bid=scope, db: Session = dbdep):
    if file.size is not None and file.size > 5242880:
        raise HTTPException(413, "File exceeds 5 MB.")
    if not file.filename or len(file.filename) > 220 or "." not in file.filename:
        raise HTTPException(
            422, "Provide a file name with an extension under 221 characters."
        )
    try:
        text = extract(file.filename, file.file.read(5242881))
    except Exception:
        raise HTTPException(
            422, "Use a readable PDF, DOCX, UTF-8 TXT or CSV up to 5 MB."
        )
    return insert(db, bid, file.filename, "file", text)


@router.get("/sources")
def sources(bid=scope, db: Session = dbdep):
    return [
        view(s)
        for s in db.scalars(
            select(Source).filter_by(business_id=bid).order_by(Source.created_at.desc())
        )
    ]


def source(request: Request, source_id: str, bid=scope, db: Session = dbdep):
    query = select(Source).filter_by(id=source_id, business_id=bid)
    if request.method != "GET":
        query = query.with_for_update(nowait=True)
    try:
        s = db.scalar(query)
    except OperationalError as exc:
        if exc.orig.args[0] in (1205, 3572):
            raise HTTPException(409, "Source is being processed. Try again shortly.")
        raise
    if not s:
        raise HTTPException(404, "Source unavailable.")
    return s


@router.get("/sources/{source_id}")
def detail(s=Depends(source), db: Session = dbdep):
    first = db.scalar(
        select(Chunk.content).filter_by(
            business_id=s.business_id, source_id=s.id, position=0
        )
    )
    return {
        **view(s),
        "preview": (first or (s.content if s.kind != "website" else ""))[:1400],
    }


@router.post("/sources/{source_id}/reprocess")
@router.post("/sources/{source_id}/retry")
def retry(s=Depends(source), db: Session = dbdep):
    s.status = "Queued"
    s.attempts = 0
    s.failure = s.retry_at = None
    db.commit()
    return view(s)


@router.delete("/sources/{source_id}")
def remove(s=Depends(source), db: Session = dbdep):
    if s.vector_store:
        from .vectors import purge

        try:
            purge(s)
        except Exception:
            raise HTTPException(
                503,
                "Vector deletion failed. Reconnect the original Qdrant store and retry.",
            )
    elif s.status == "Indexed":
        raise HTTPException(503, "Reconnect Qdrant before deleting.")
    db.delete(s)
    db.commit()
    return {"ok": True}
