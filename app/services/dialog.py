# app/services/dialog.py

import json
from typing import Optional, Tuple, List, Dict
from fastapi import Request
from app.config import settings

from app.services.gpt import gpt_request
from app.services.profile import create_lead_service, read_lead_service, update_lead_service
from app.schemas.lead import LeadCreate, LeadBase
from app.services.assistant.agent_00_dispetcher import Dispatcher
from app.models.dialog_history import DialogHistoryEntry


class AssistantDialog:
    """
    Класс, управляющий диалогом с ассистентом для конкретного client_id.
    Основные обязанности:
      - загрузить lead и историю (один запрос),
      - добавить сообщение пользователя в локальную историю,
      - вызвать Dispatcher -> этап (stage) для формирования промпта,
      - выполнить поиск в базе (если есть) и добавить контекст (если найден),
      - отправить messages в gpt_request,
      - распарсить JSON-ответ модели (model_answer, motivation, step),
      - сохранить и lead (step/motive) и историю ОДНИМ вызовом.
    """

    def __init__(self, client_id: int, request: Request):
        self.client_id = client_id
        self.request = request
        # self.base и self.log берём из состояния приложения (middleware/инъекция)
        self.base = request.app.state.base if getattr(request.app.state, "base", None) else None
        self.log = request.app.state.log if getattr(request.app.state, "log", None) else None
        # локальная история в виде списка dict: {"role": "user"|"assistant", "content": "..."}
        self.dialog_history: List[Dict] = []

    # ------------------------------
    # Загрузка истории и lead — ОДИН вызов
    # ------------------------------
    async def load_history(self) -> Tuple[Optional[object], List[Dict]]:
        """
        Читает lead из профиля и возвращает кортеж (lead, dialog_history).
        Если записи нет или при ошибке — возвращает (None, []).
        Это предотвращает двойное чтение профиля в step().
        """
        try:
            lead = await read_lead_service(self.client_id, self.request)
            # Если у lead есть поле log — ожидаем JSON-строку
            if getattr(lead, "log", None):
                try:
                    history = json.loads(lead.log)
                    # защита: если в БД лежит не список — приводим к пустому
                    if isinstance(history, list):
                        return lead, history
                    else:
                        return lead, []
                except Exception:
                    # если парсинг сломался — возвращаем пустую историю, но сохраним lead
                    return lead, []
            else:
                return lead, []
        except Exception:
            # если чтение lead не удалось (нет записи или ошибка) — вернуть пустые значения
            return None, []

    # -------------------------
    # Сохранение истории и lead
    # -------------------------
    async def save_history(self, lead: Optional[object]):
        """
        Сохраняет в профиль (lead) одновременно:
          - лог диалога (self.dialog_history)
          - данные профиля: lead
        Логика:
          - если lead существует -> update_lead_service
          - если lead нет -> create_lead_service
        Это предотвращает двойную запись (сначала лог, потом отдельно поля lead).
        """
        # подготовка полей для создания/обновления
        payload = {"log": json.dumps(self.dialog_history, ensure_ascii=False)}

        # Создаём объекты схем только с теми полями, что нужны
        if lead:
            # Подготовим LeadBase с доступными полями (LeadBase должен поддерживать соответствующие поля)
            lead_data = LeadBase(**payload)
            await update_lead_service(self.client_id, lead_data, self.request)
        else:
            # Создаём новую запись (LeadCreate) — обязательно указываем id
            payload["id"] = self.client_id
            lead_create = LeadCreate(**payload)
            await create_lead_service(lead_create, self.request)

    # ------------------------------
    # Утилита добавления сообщения в локальную историю
    # ------------------------------
    async def add_message(self, role: str, message: str):
        """
        Добавляет сообщение в локальную историю в формате:
          {"role": role, "content": message}
        И сохраняет отдельной записью в базе данных.
        """
        # добавляем в локальную историю
        self.dialog_history.append({"role": role, "content": message})

        # сохраняем отдельной записью в базе
        try:
            db = self.request.state.db
            entry = DialogHistoryEntry(
                client_id=self.client_id,
                role=role,
                content=message
            )
            db.add(entry)
            await db.commit()
            if self.log:
                await self.log.log_info(
                    "dialog",
                    "Сообщение сохранено в БД",
                    {"client_id": self.client_id, "role": role}
                )
        except Exception as e:
            if self.log:
                await self.log.log_error(
                    "dialog",
                    f"Ошибка сохранения сообщения в БД: {e}",
                    {"client_id": self.client_id, "role": role}
                )

    # ---------------------------------
    # Очистка диалога и профиля клиента
    # ---------------------------------     
    async def clear_dialog(self):
        """Полностью очищает профиль клиента и диалог, оставляя только id."""
        # очищаем историю в памяти
        self.dialog_history = []

        # создаём пустую заготовку профиля
        empty_lead = LeadBase(
            name=None,
            contact=None,
            log=json.dumps([], ensure_ascii=False),  # пустая история
            motive=None,
            model=None,
            needs=None,
            step=0
        )

        # пробуем обновить, если лид уже есть
        try:
            existing_lead = await read_lead_service(self.client_id, self.request)
        except Exception:
            existing_lead = None

        if existing_lead:
            await update_lead_service(self.client_id, empty_lead, self.request)
            if self.log:
                await self.log.log_info("dialog", "Лид очищен", {"lead_id": self.client_id})
        else:
            # если лида ещё не было — создаём пустого
            from app.schemas.lead import LeadCreate
            empty_create = LeadCreate(
                id=self.client_id,
                **empty_lead.model_dump()
            )
            await create_lead_service(empty_create, self.request)
            if self.log:
                await self.log.log_info("dialog", "Создан пустой лид", {"lead_id": self.client_id})        

    # ------------------------------
    # Основной шаг диалога
    # ------------------------------
    async def step(self, user_input: str) -> str:
        """
        Выполняет один шаг диалога:
          - загружает lead+history (ОДИН вызов),
          - добавляет сообщение пользователя в локальную историю,
          - вызывает Dispatcher -> получает stage и messages,
          - при необходимости дополняет системное сообщение контекстом из base,
          - отправляет в GPT,
          - парсит JSON-ответ (model_answer, motivation, step),
          - добавляет ответ ассистента в историю,
          - сохраняет lead + историю ОДНИМ вызовом,
          - возвращает текст (model_answer).
        """
        # стартовый лог
        if self.log:
            await self.log.log_info("dialog_step", "START step()", {"client_id": self.client_id, "user_input": user_input})

        # ----- Загружаем lead и историю -----
        lead, history = await self.load_history()
        self.dialog_history = history or []
        if self.log:
            await self.log.log_info("dialog_step", "", {"step_before": lead.step, "motive": lead.motive}, bool(settings.LOG_PRINT_STEP))
            await self.log.log_info("dialog_step", "", {"user": user_input}, bool(settings.LOG_PRINT_STEP))                        

        # ----- Добавляем вход пользователя в локальную историю -----
        await self.add_message("user", user_input)

        # ----- Диспетчер: определяем текущую стадию и получаем messages от stage -----
        dispatcher = Dispatcher(self.client_id, self.request)
        # Передаём dialog_history и lead в диспетчер — чтобы stage мог сформировать корректный промпт
        stage_payload = await dispatcher.get_stage_messages(user_input=user_input, lead=lead, dialog_history=self.dialog_history)
        # stage_payload должен быть {"stage": "...", "messages": [...]}
        stage_messages = stage_payload.get("messages", [])

        # ----- Поиск в базе (если есть) -----
        # Важно: stage уже встроил dialog_history в prompt при необходимости — поэтому
        # мы добавляем сюда только дополнительный "контекст из базы" (если он есть),
        # и делаем это как отдельное системное сообщение (чтобы не дублировать диалог).
        messages = list(stage_messages)  # копируем, чтобы не изменять исход
        if self.base:
            try:
                chunks = await self.base.search_chunks(user_input, k=3)
                context = "\n\n".join([c["content"] for c in chunks])
                if context:
                    # Добавляем контекст как системное сообщение — модель может использовать его.
                    messages.append({"role": "system", "content": f"Контекст из базы:\n{context}"})
                    if self.log:
                        await self.log.log_info("dialog_step", "Добавлен контекст из базы", {"chunks_count": len(chunks)})
            except Exception as e:
                if self.log:
                    await self.log.log_error("dialog_step", f"Ошибка поиска контекста: {e}")

        # ----- Запрос к GPT -----
        raw_response = await gpt_request(messages)

        # ----- Парсинг ответа (ожидаем JSON) -----
        parsed = None
        try:
            parsed = json.loads(raw_response)
        except json.JSONDecodeError:
            # Если невалидный JSON — fallback: весь ответ как model_answer
            parsed = {"model_answer": raw_response}

        # Если пришёл список вместо словаря, берём первый элемент или приводим к dict
        if isinstance(parsed, list) and parsed:
            first_item = parsed[0]
            if isinstance(first_item, dict):
                parsed = first_item
            else:
                parsed = {"model_answer": str(first_item)}
        elif not isinstance(parsed, dict):
            # Любой другой тип — приводим к dict с model_answer
            parsed = {"model_answer": str(parsed)}

        # ----- Извлекаем ключевые поля из parsed -----
        model_answer = parsed.get("model_answer", "")
        # motivation 
        motivation = parsed.get("motivation", "")
        if motivation == '': motivation = lead.motive
        # step — если есть в parsed, иначе оставляем текущее значение lead
        step_val = parsed.get("step", getattr(lead, "step", None) if lead else None)

        # Обновляем lead
        if motivation is not None and lead:
            setattr(lead, "motive", motivation)
        if step_val is not None and lead:
            setattr(lead, "step", step_val)
        if self.log:
            await self.log.log_info("dialog_step", "", {"step_after": lead.step, "motive": lead.motive}, bool(settings.LOG_PRINT_STEP))
            await self.log.log_info("dialog_step", "", {"model": model_answer}, bool(settings.LOG_PRINT_STEP))

        # ----- Добавляем ответ ассистента в локальную историю -----
        await self.add_message("assistant", model_answer)

        # ----- Сохраняем историю и lead -----
        try:
            await self.save_history(lead=lead)
        except Exception as e:
            if self.log:
                await self.log.log_error("dialog_step", f"Ошибка сохранения истории/lead: {e}")

        # ----- Логирование и возврат финального текста -----
        if self.log:
            await self.log.log_info("dialog_step", "Ассистентский ответ добавлен и сохранён", {"assistant_text": model_answer})
            await self.log.log_info("dialog_step", "END step()", {"result": model_answer})

        return model_answer