# app/services/assistant/agent_02_hello.py
# Агент "Приветствие"

from typing import Optional, List, Dict
from fastapi import Request

# Вынесенный системный prompt — роль помощника для этапа приветствия
sys_prompt = (
    "Ты — виртуальный помощник Relaxio. "
    "Будь вежлив, внимателен и краток. "
    "Всегда отвечай на русском и возвращай строго JSON в формате: "
    '{"model_answer":"...","motivation":"...","step":<число>}' 
)

# Шаблон инструкции, в которую подставляется диалог и текущий шаг
HELLO_PROMPT_TEMPLATE = """
    DIALOG:
    {dialog}

    USER_INPUT: "{user_input}"
    STEP: {step}

    Ты — виртуальный помощник Relaxio. Будь вежлив, внимателен и краток. Отвечай на русском.

    Правила:
    - После каждого шага обязательно возвращай корректный JSON-объект **только** в формате:
    {{"model_answer": "<строка>", "motivation": "<строка>", "step": <число>}}
    Где:
        - "model_answer" — ответ пользователю;
        - "motivation" — мотивация клиента (например: "расслабление после работы", "подарок");
        - "step" — текущий номер шага (0..2).

    Логика по STEP:
    - STEP = 0:
        Приветствие и первый вопрос.
        Пример model_answer: "Здравствуйте! Я — ваш виртуальный помощник Relaxio. Готов познакомить вас с нашими креслами..."
        После этого переходи к step=1.

    - STEP = 1:
        Проанализируй ответ клиента.  
        Если клиент **ответил осмысленно** (упомянул критерии выбора, интерес, эмоцию, потребность и т.п.),  
        задай **уточняющий вопрос** и переходи к step=2.  
        Если ответ **пустой, уклончивый или нерелевантный** (например, "да", "ага", "не знаю", "посмотрю позже"),  
        **повтори свой предыдущий вопрос другими словами** и **оставь step=1**.

    - STEP = 2:
        Определи основную мотивацию клиента (расслабление, здоровье, подарок, комфорт, цена и т.д.).  
        Если мотивация **ясна**, верни итоговую фразу, укажи motivation и **поблагодари клиента за ответы**, например:  
        "Спасибо за ваши ответы! Я понял, что ваша мотивация — <motivation>. Пишите, если у вас будут вопросы, наш консультант поможет вам с выбором кресел."  
        Пример: {{"model_answer": "Спасибо за ваши ответы! Я понял, что ваша мотивация — расслабление. Пишите, если у вас будут вопросы, наш консультант поможет вам с выбором кресел.", "motivation": "расслабление", "step": 3}}
        Если мотивацию **определить нельзя**,  
        **задай уточняющий вопрос**, оставь step=2 и верни пустую motivation: "".

    ‼️ Возвращай **только** JSON, без текста вне фигурных скобок.
"""

class HelloStage:
    """
    Этап приветствия. Отвечает за шаги 0..2.
    Метод run возвращает список messages (system + user) для передачи в GPT.
    """

    def __init__(self, client_id: int, request: Request = None):
        self.client_id = client_id
        self.request = request
        self.log = request.app.state.log if request else None

    async def run(
        self,
        user_input: str,
        dialog_history: Optional[List[Dict]] = None,
        lead: Optional[object] = None,
    ) -> List[Dict]:
        """
        Формирует и возвращает messages для GPT.
        Важно: dialog_history содержит уже добавленное в AssistantDialog последнее сообщение user,
        поэтому здесь можно собрать весь предшествующий диалог и подставить в PROMPT.
        """

        # Получаем текущий шаг из lead, если он есть
        step = getattr(lead, "step", 0) if lead else 0

        # Собираем текст диалога из dialog_history (если есть)
        dialog_text = ""
        if dialog_history:
            dialog_text = "\n".join([f"{m['role']}: {m['content']}" for m in dialog_history])

        # Формируем пользовательскую инструкцию для модели
        prompt = HELLO_PROMPT_TEMPLATE.format(
            dialog=dialog_text or "— диалог отсутствует —",
            user_input=user_input,
            step=step
        )

        # Логируем генерацию промпта
        if self.log:
            await self.log.log_info("hello_stage", "Сформирован промпт приветствия", {"step": step, "client_id": self.client_id})

        # Возвращаем messages: системный prompt + user prompt (где user содержит контекст и инструкцию)
        return [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": prompt.strip()},
        ]
