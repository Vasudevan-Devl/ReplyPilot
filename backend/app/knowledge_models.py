from sqlalchemy import (
    Column,
    String,
    Text,
    UniqueConstraint,
    ForeignKeyConstraint,
    Integer,
    DateTime,
)
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from .models import Record, ref


class Source(Record):
    __tablename__ = "knowledge_sources"
    __table_args__ = (
        UniqueConstraint("business_id", "fingerprint"),
        UniqueConstraint("business_id", "id"),
    )
    business_id = ref("businesses")
    title = Column(String(220), nullable=False)
    kind = Column(String(16), nullable=False)
    fingerprint = Column(String(64), nullable=False)
    content = Column(Text().with_variant(MEDIUMTEXT(), "mysql"), nullable=False)
    status = Column(String(48), nullable=False, default="Queued", index=True)
    attempts = Column(Integer, nullable=False, default=0)
    count = Column(Integer, nullable=False, default=0)
    retry_at = Column(DateTime)
    failure = Column(String(240))
    vector_store = Column(String(64))
    indexed_model = Column(String(200))


class Chunk(Record):
    __tablename__ = "knowledge_chunks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["business_id", "source_id"],
            ["knowledge_sources.business_id", "knowledge_sources.id"],
            ondelete="CASCADE",
        ),
    )
    business_id = ref("businesses")
    source_id = Column(String(36), nullable=False, index=True)
    position = Column(Integer, nullable=False)
    content = Column(Text, nullable=False)
