# app/database.py

from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker, declarative_base
from app.config import settings

# Base для моделей
Base = declarative_base()

# URL базы из настроек
SQLALCHEMY_DATABASE_URL = settings.DATABASE_URL

# Асинхронный движок
engine = create_async_engine(
    SQLALCHEMY_DATABASE_URL,
    echo=False
)

# Асинхронная сессия
AsyncSessionLocal = sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=bool(settings.LOG_PRINT_DB)
)
                          
# Инициализация базы (создание таблиц)
async def init_db():
    from app.models import lead  # импорт моделей
    from app.models import dialog_history  # импорт моделей
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
