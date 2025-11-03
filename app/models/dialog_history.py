# app/models/dialog_history.py

from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey
from sqlalchemy.sql import func
from app.utils.database import Base


class DialogHistoryEntry(Base):
    __tablename__ = "dialog_history_entries"

    id = Column(Integer, primary_key=True, index=True)
    client_id = Column(
        Integer,
        ForeignKey("leads.id"),
        nullable=False,
        index=True
    )
    role = Column(String, nullable=False)  # 'user' или 'assistant'
    content = Column(Text, nullable=False)
    timestamp = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

