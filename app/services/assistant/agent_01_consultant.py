# app/services/assistant/agent_01_consultant.py
# Агент-консультант: отвечает на вопросы клиента, используя базу знаний и контекст

from typing import List, Dict, Optional
from fastapi import Request

# Системный prompt для консультанта
sys_prompt = (
    "Ты — консультант Relaxio Comfort. "
    "Отвечай профессионально, дружелюбно, помогай клиенту подобрать модель массажного кресла. "
    "Используй контекст из диалога и базы знаний, но не выдумывай фактов. "
    "Возвращай строго JSON, минимум поле 'model_answer'."
)

class ConsultantStage:
    """
    Этап консультации — работает, когда мотивация клиента уже известна.
    Формирует аккуратный промпт с историей диалога и контекстом из базы.
    Ожидаемый ответ от модели — JSON: {"model_answer": "..."}
    """

    def __init__(self, client_id: int, request: Request = None, base=None):
        self.client_id = client_id
        self.request = request
        # База знаний (векторная база и т.д.), может быть None
        self.base = base or (request.app.state.base if request and getattr(request.app.state, "base", None) else None)
        self.log = request.app.state.log if request else None

    async def run(
        self,
        user_input: str,
        dialog_history: Optional[List[Dict]] = None,
        lead: Optional[object] = None,
    ) -> List[Dict]:
        """
        Формирует messages для запроса к GPT на стадии "консультант".
        Возвращает список сообщений формата [{"role":...,"content":...}, ...].
        В prompt включаем:
          - предыдущий диалог (dialog_history),
          - текущее user_input,
          - контекст из базы (если найден),
          - требование вернуть JSON.
        """

        # Собираем текст диалога
        dialog_text = ""
        if dialog_history:
            dialog_text = "\n".join([f"{m['role']}: {m['content']}" for m in dialog_history])

        # Получаем уже известную мотивацию (если есть) — чтобы консультант знал «почему» клиент
        existing_motivation = getattr(lead, "motive", None) if lead else ""

        # === Поиск контекста в базе ===
        context = ""
        '''
        if self.base:
            try:
                chunks = await self.base.search_chunks(user_input, k=3)
                context = "\n\n".join([c["content"] for c in chunks])
                if self.log:
                    await self.log.log_info("consultant_stage", "Контекст из базы добавлен", {"chunks_count": len(chunks)})
            except Exception as e:
                if self.log:
                    await self.log.log_error("consultant_stage", f"Ошибка поиска по базе: {e}")
                context = ""
        '''

        # === Инструкция (user-level) для консультанта ===
        # Просим модель вернуть JSON минимум с полем model_answer.
        instruction = f"""
            Ты — эксперт-консультант компании Relaxio Comfort, продающей массажные кресла премиум-класса.
            Отвечай профессионально, дружелюбно и по существу. Используй контекст и историю диалога.

            Диалог:
            {dialog_text or '— диалог отсутствует —'}

            Последнее сообщение клиента:
            "{user_input}"

            Известная мотивация клиента:
            "{existing_motivation or '— не указана —'}"

            Задача:
            Дай развёрнутый, полезный ответ (рекомендации, преимущества моделей, советы по выбору).
            Если необходим уточняющий вопрос — задай один короткий вопрос.

            ‼️ Верни строго JSON в формате:
            {{"model_answer": "Текст ответа пользователю"}}
            Без дополнительных символов/текста вне JSON.
        """

        # Логируем формирование инструкции
        if self.log:
            await self.log.log_info("consultant_stage", "Сформирована инструкция для консультанта", {"client_id": self.client_id})

        # Возвращаем system + user messages (system задаёт роль, user — инструкцию и контекст)
        return [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": instruction.strip()},
        ]
