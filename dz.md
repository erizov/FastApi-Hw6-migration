# Домашнее задание

## Цель
Научиться создавать новую таблицу в базе данных через SQLAlchemy и Alembic, а также сохранять данные асинхронно в FastAPI.

## Навыки, которые отрабатываются

1. Создание новой модели SQLAlchemy и миграций через Alembic.  
2. Асинхронная работа с базой данных в FastAPI.  
3. Работа с ForeignKey и связью с существующей таблицей leads.  
4. Хранение и структурирование истории диалога для аналитики.

## Задача

1. Создать новую модель SQLAlchemy DialogHistoryEntry для хранения сообщений диалога с характеристиками:
- `id` (автоинкремент)
- `client_id` - ID из модели `lead`
- `role` (текст) - роль 'user' или 'assistant'
- `content` (текст) - содержимое сообщения
- `timestamp` - дата и время изменения

```
# app/models/dialog_history.py

Ваш код

```

2. Сделать миграцию через Alembic и применить её:

```
alembic revision --autogenerate -m "create dialog_history_entries table"
alembic upgrade head
```

3. Изменить метод add_message() класса AssistantDialog:

```
async def add_message(self, role: str, message: str):
    # добавляем в локальную историю
    self.dialog_history.append({"role": role, "content": message})

    # сохраняем отдельной записью в базе
    # ваш код

```

## Что проверять

- Каждое новое сообщение добавляется в таблицу dialog_history_entries.
- Таблица создаётся через миграцию Alembic.
- Существующая логика диалога (log, motive, step) продолжает работать.
- В базе можно сделать запрос и увидеть все сообщения для конкретного client_id.

## Результат

В качестве результата предоставить ссылку на архив проекта или GitHub