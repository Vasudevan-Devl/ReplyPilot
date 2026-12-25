from .config import settings as cfg
from functools import lru_cache
from hashlib import sha256
from .gemini import embed, ServiceError


def store_key():
    return sha256(cfg.qdrant_url.rstrip("/").encode()).hexdigest()


def check_store(source):
    if not cfg.qdrant_url or source.vector_store != store_key():
        raise RuntimeError("Reconnect the original Qdrant store")


def completed(result):
    from qdrant_client.models import UpdateStatus

    if result.status != UpdateStatus.COMPLETED:
        raise RuntimeError("Vector operation not confirmed")


@lru_cache
def qdrant():
    from qdrant_client import QdrantClient

    return QdrantClient(
        url=cfg.qdrant_url, api_key=cfg.qdrant_api_key or None, timeout=30
    )


def _retry_qdrant(fn):
    for attempt in range(2):
        try:
            return fn(qdrant())
        except ServiceError:
            raise
        except Exception:
            if hasattr(qdrant, "cache_clear"):
                qdrant.cache_clear()
            if attempt == 1:
                raise


collection = "replypilot"


def ensure_filters(client, name):
    """Cloud strict mode requires indexes before filtered reads or deletes."""
    from qdrant_client import models as m

    if not cfg.qdrant_url.startswith("https://"):
        return
    schema = client.get_collection(name).payload_schema or {}
    for key in ("business", "source", "model"):
        if key not in schema:
            completed(
                client.create_payload_index(
                    collection_name=name,
                    field_name=key,
                    field_schema=m.PayloadSchemaType.KEYWORD,
                    wait=True,
                )
            )


def metadata(row):
    # One extracted document per source in the Phase 3 schema.
    return dict(
        business=row.business_id,
        source=row.source_id,
        document=row.source_id,
        chunk=row.id,
        model=cfg.embedding_model,
    )


def search(business_id, source_ids, vector):
    if not source_ids:
        return []
    from qdrant_client import models as m

    conditions = [
        m.FieldCondition(key="business", match=m.MatchValue(value=business_id)),
        m.FieldCondition(key="source", match=m.MatchAny(any=list(source_ids))),
        m.FieldCondition(key="model", match=m.MatchValue(value=cfg.embedding_model)),
    ]
    try:
        return (
            qdrant()
            .query_points(
                collection_name=collection,
                query=vector,
                query_filter=m.Filter(must=conditions),
                limit=8,
                with_payload=True,
                with_vectors=False,
            )
            .points
        )
    except Exception:
        raise ServiceError(
            "Qdrant search failed. Check the server, collection and embedding dimensions."
        ) from None


def purge(source):
    from qdrant_client import models as m

    check_store(source)

    def _run(client):
        if client.collection_exists(collection):
            ensure_filters(client, collection)
            completed(
                client.delete(
                    collection,
                    points_selector=m.FilterSelector(
                        filter=m.Filter(
                            must=[
                                m.FieldCondition(key=k, match=m.MatchValue(value=v))
                                for k, v in [
                                    ("business", source.business_id),
                                    ("source", source.id),
                                ]
                            ]
                        )
                    ),
                    wait=True,
                )
            )

    _retry_qdrant(_run)


def index(source, rows):
    from qdrant_client import models as m

    for start in range(0, len(rows), 16):
        batch = rows[start : start + 16]
        vectors = embed([r.content for r in batch])

        def _upsert_and_verify(client):
            if not client.collection_exists(collection):
                client.create_collection(
                    collection,
                    vectors_config=m.VectorParams(
                        size=len(vectors[0]), distance=m.Distance.COSINE
                    ),
                )
            if start == 0:
                ensure_filters(client, collection)
            spec = client.get_collection(collection).config.params.vectors
            if spec.size != len(vectors[0]) or spec.distance != m.Distance.COSINE:
                raise ServiceError(
                    "Qdrant collection is incompatible with these embeddings."
                )
            completed(
                client.upsert(
                    collection,
                    points=[
                        m.PointStruct(
                            id=r.id,
                            vector=v,
                            payload=metadata(r),
                        )
                        for r, v in zip(batch, vectors, strict=True)
                    ],
                    wait=True,
                )
            )
            records = client.retrieve(
                collection, ids=[r.id for r in batch], with_payload=True, with_vectors=True
            )
            saved = {str(p.id): p for p in records}
            for row in batch:
                point = saved.get(row.id)
                if (
                    not point
                    or point.payload != metadata(row)
                    or not point.vector
                    or len(point.vector) != spec.size
                ):
                    raise ServiceError("Qdrant read-back verification failed.")

        _retry_qdrant(_upsert_and_verify)
