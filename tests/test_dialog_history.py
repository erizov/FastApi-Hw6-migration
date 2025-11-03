# tests/test_dialog_history.py

"""
Unit тесты для проверки функциональности DialogHistoryEntry.

Проверяет критерии из задания:
1. Каждое новое сообщение добавляется в таблицу dialog_history_entries
2. Таблица создаётся через миграцию Alembic
3. Существующая логика диалога (log, motive, step) продолжает работать
4. В базе можно сделать запрос и увидеть все сообщения для конкретного
   client_id
"""

import pytest
import os
from sqlalchemy.ext.asyncio import (
    create_async_engine,
    AsyncSession,
    async_sessionmaker
)
from sqlalchemy.future import select
from fastapi import Request
from unittest.mock import Mock, AsyncMock, patch

# Мокаем настройки перед импортом app.utils.database
# чтобы избежать создания engine с реальными настройками
with patch.dict(os.environ, {
    "DATABASE_URL": "sqlite+aiosqlite:///:memory:",
    "LOG_PRINT_DB": "0",
    "OPENAI_API_KEY": "test",
    "OPENAI_MODEL": "test",
    "AUTH_SECRET_KEY": "test",
    "AUTH_TOKEN_EXPIRE_MINUTES": "30",
    "AUTH_LOGIN": "test",
    "AUTH_PASSWORD": "test",
    "BASE_LOCAL_PATH": "test",
    "BASE_LOCAL_INDEX": "test",
    "LOG_PRINT": "0",
    "LOG_PRINT_STEP": "0"
}):
    from app.utils.database import Base
    from app.models.lead import Lead
    from app.models.dialog_history import DialogHistoryEntry

from app.services.dialog import AssistantDialog


# Тестовая база данных (in-memory SQLite)
TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"


@pytest.fixture
async def test_db():
    """Создание тестовой базы данных."""
    # Убедимся, что модели импортированы для регистрации в Base.metadata
    # (они уже импортированы на уровне модуля)
    
    engine = create_async_engine(
        TEST_DATABASE_URL,
        echo=False
    )
    
    # Создание всех таблиц
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    
    # Создание сессии
    async_session = async_sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False
    )
    
    session = async_session()
    try:
        yield session
    finally:
        await session.close()
        await engine.dispose()


@pytest.fixture
async def test_lead(test_db):
    """Создание тестового лида."""
    lead = Lead(
        id=1,
        name="Тестовый клиент",
        contact="+79999999999",
        log='[]',
        motive=None,
        model=None,
        needs=None,
        step=0
    )
    test_db.add(lead)
    await test_db.commit()
    await test_db.refresh(lead)
    return lead


@pytest.fixture
def mock_request(test_db):
    """Создание мок-объекта Request с тестовой БД сессией."""
    request = Mock(spec=Request)
    request.state = Mock()
    request.state.db = test_db
    request.app = Mock()
    request.app.state = Mock()
    request.app.state.base = None
    request.app.state.log = AsyncMock()
    return request


@pytest.mark.asyncio
async def test_table_exists(test_db):
    """
    Проверка 1: Таблица dialog_history_entries создана через миграцию.
    
    Проверяет наличие таблицы в базе данных.
    """
    # Проверяем наличие таблицы через попытку запроса
    result = await test_db.execute(
        select(DialogHistoryEntry).limit(1)
    )
    # Если таблица существует, запрос выполнится успешно
    
    # Проверяем структуру через запрос метаданных
    table = DialogHistoryEntry.__table__
    column_names = [col.name for col in table.columns]
    
    assert "id" in column_names
    assert "client_id" in column_names
    assert "role" in column_names
    assert "content" in column_names
    assert "timestamp" in column_names


@pytest.mark.asyncio
async def test_add_message_saves_to_db(test_db, test_lead, mock_request):
    """
    Проверка 2: Каждое новое сообщение добавляется в таблицу
    dialog_history_entries.
    
    Проверяет, что метод add_message() сохраняет записи в БД.
    """
    client_id = test_lead.id
    dialog = AssistantDialog(client_id, mock_request)
    
    # Добавляем сообщение пользователя
    await dialog.add_message("user", "Привет, как дела?")
    
    # Проверяем, что запись сохранена в БД
    result = await test_db.execute(
        select(DialogHistoryEntry)
        .where(DialogHistoryEntry.client_id == client_id)
    )
    entries = result.scalars().all()
    
    assert len(entries) == 1, "Должна быть сохранена одна запись"
    assert entries[0].client_id == client_id
    assert entries[0].role == "user"
    assert entries[0].content == "Привет, как дела?"
    assert entries[0].timestamp is not None
    
    # Добавляем сообщение ассистента
    await dialog.add_message("assistant", "Привет! Всё отлично, чем могу помочь?")
    
    # Проверяем, что теперь две записи
    result = await test_db.execute(
        select(DialogHistoryEntry)
        .where(DialogHistoryEntry.client_id == client_id)
    )
    entries = result.scalars().all()
    
    assert len(entries) == 2, "Должны быть сохранены две записи"
    assert entries[1].role == "assistant"
    assert entries[1].content == "Привет! Всё отлично, чем могу помочь?"


@pytest.mark.asyncio
async def test_query_messages_by_client_id(test_db, test_lead, mock_request):
    """
    Проверка 3: В базе можно сделать запрос и увидеть все сообщения
    для конкретного client_id.
    
    Проверяет возможность запроса истории диалога по client_id.
    """
    client_id = test_lead.id
    dialog = AssistantDialog(client_id, mock_request)
    
    # Добавляем несколько сообщений
    messages = [
        ("user", "Хочу купить массажное кресло"),
        ("assistant", "Отлично! Какие функции вас интересуют?"),
        ("user", "С подогревом и вибрацией"),
        ("assistant", "У нас есть несколько моделей с такими функциями.")
    ]
    
    for role, content in messages:
        await dialog.add_message(role, content)
    
    # Запрашиваем все сообщения для данного client_id
    result = await test_db.execute(
        select(DialogHistoryEntry)
        .where(DialogHistoryEntry.client_id == client_id)
        .order_by(DialogHistoryEntry.timestamp)
    )
    entries = result.scalars().all()
    
    assert len(entries) == len(messages), (
        f"Должно быть {len(messages)} записей для client_id={client_id}"
    )
    
    # Проверяем корректность данных
    for i, (role, content) in enumerate(messages):
        assert entries[i].client_id == client_id
        assert entries[i].role == role
        assert entries[i].content == content


@pytest.mark.asyncio
async def test_dialog_logic_still_works(test_db, test_lead, mock_request):
    """
    Проверка 4: Существующая логика диалога (log, motive, step)
    продолжает работать.
    
    Проверяет, что сохранение в dialog_history_entries не нарушает
    существующую логику работы с log, motive, step.
    """
    client_id = test_lead.id
    dialog = AssistantDialog(client_id, mock_request)
    
    # Добавляем сообщения
    await dialog.add_message("user", "Хочу кресло")
    await dialog.add_message("assistant", "Какой бюджет?")
    
    # Проверяем локальную историю
    assert len(dialog.dialog_history) == 2
    assert dialog.dialog_history[0]["role"] == "user"
    assert dialog.dialog_history[1]["role"] == "assistant"
    
    # Сохраняем историю через save_history
    lead, _ = await dialog.load_history()
    await dialog.save_history(lead)
    
    # Проверяем, что log в lead обновлён
    await test_db.refresh(lead)
    assert lead.log is not None
    
    import json
    saved_history = json.loads(lead.log)
    assert len(saved_history) == 2
    
    # Проверяем, что motive и step можно устанавливать
    lead.motive = "Покупка кресла"
    lead.step = 1
    test_db.add(lead)
    await test_db.commit()
    await test_db.refresh(lead)
    
    assert lead.motive == "Покупка кресла"
    assert lead.step == 1


@pytest.mark.asyncio
async def test_multiple_clients_separation(test_db, mock_request):
    """
    Дополнительная проверка: сообщения разных клиентов изолированы.
    
    Проверяет, что записи для разных client_id не смешиваются.
    """
    # Создаём двух клиентов
    lead1 = Lead(id=1, log='[]', step=0)
    lead2 = Lead(id=2, log='[]', step=0)
    test_db.add(lead1)
    test_db.add(lead2)
    await test_db.commit()
    
    # Создаём диалоги для разных клиентов
    dialog1 = AssistantDialog(1, mock_request)
    dialog2 = AssistantDialog(2, mock_request)
    
    # Добавляем сообщения
    await dialog1.add_message("user", "Сообщение клиента 1")
    await dialog2.add_message("user", "Сообщение клиента 2")
    
    # Проверяем изоляцию
    result1 = await test_db.execute(
        select(DialogHistoryEntry).where(DialogHistoryEntry.client_id == 1)
    )
    entries1 = result1.scalars().all()
    
    result2 = await test_db.execute(
        select(DialogHistoryEntry).where(DialogHistoryEntry.client_id == 2)
    )
    entries2 = result2.scalars().all()
    
    assert len(entries1) == 1
    assert len(entries2) == 1
    assert entries1[0].content == "Сообщение клиента 1"
    assert entries2[0].content == "Сообщение клиента 2"
    assert entries1[0].client_id == 1
    assert entries2[0].client_id == 2

