from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase
from .config import settings


class Base(DeclarativeBase):
    pass


engine = create_engine(
    settings.database_url, pool_pre_ping=True, pool_recycle=1800, hide_parameters=True
)
Session = sessionmaker(engine, expire_on_commit=False)


def database():
    with Session() as session:
        yield session
