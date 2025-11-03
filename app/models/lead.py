# app/models/lead.py

from sqlalchemy import Column, Integer, String, Text, DateTime
from sqlalchemy.sql import func
from app.utils.database import Base

class Lead(Base):
    __tablename__ = "leads"

    id = Column(Integer, primary_key=True, index=True)  # автоинкремент
    name = Column(String, nullable=True)
    contact = Column(String, nullable=True)
    log = Column(Text, nullable=True)       # JSON-храним как текст
    motive = Column(Text, nullable=True)    # мотивация / цель
    model = Column(String, nullable=True)   # выбранная модель
    needs = Column(Text, nullable=True)
    timestamp = Column(DateTime(timezone=True), server_default=func.now())
    step = Column(Integer, default=0)       # номер шага    
    # model_answer = Column(Text, nullable=True)

