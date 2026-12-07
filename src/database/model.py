"""Per-chat settings stored in SQLite."""

from contextlib import contextmanager
from pathlib import Path
from typing import Literal

from alembic import command
from alembic.config import Config
from sqlalchemy import BigInteger, CheckConstraint, Column, String, create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

from config import DB_DSN

Base = declarative_base()


class Setting(Base):
    __tablename__ = "chat_settings"
    chat_id = Column(BigInteger, primary_key=True)
    quality = Column(String(6), nullable=False, default="high", server_default="high")
    format = Column(String(8), nullable=False, default="video", server_default="video")
    __table_args__ = (
        CheckConstraint("quality IN ('high', 'medium', 'low')", name="ck_chat_settings_quality"),
        CheckConstraint("format IN ('video', 'audio', 'document')", name="ck_chat_settings_format"),
    )


engine = create_engine(DB_DSN, **({"connect_args": {"timeout": 30}} if DB_DSN.startswith("sqlite:") else {}))
SessionFactory = sessionmaker(bind=engine)


def migrate():
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    config.attributes["connection"] = engine.connect()
    try:
        command.upgrade(config, "head")
    finally:
        config.attributes["connection"].close()


@contextmanager
def session_manager(*, write=False):
    with SessionFactory() as session:
        try:
            if write and session.bind.dialect.name == "sqlite":
                session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise


def get_quality_settings(chat_id: int) -> Literal["high", "medium", "low"]:
    with session_manager() as session:
        setting = session.get(Setting, chat_id)
        return setting.quality if setting else "high"


def get_format_settings(chat_id: int) -> Literal["video", "audio", "document"]:
    with session_manager() as session:
        setting = session.get(Setting, chat_id)
        return setting.format if setting else "video"


def set_user_settings(chat_id: int, key: str, value: str):
    allowed = {"quality": {"high", "medium", "low"}, "format": {"video", "audio", "document"}}
    if key not in allowed or value not in allowed[key]:
        raise ValueError("Invalid setting")
    with session_manager(write=True) as session:
        setting = session.get(Setting, chat_id)
        if setting is None:
            setting = Setting(chat_id=chat_id)
            session.add(setting)
        setattr(setting, key, value)
