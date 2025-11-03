# app/services/assistant/agent_00_dispetcher.py
# Агент "Диспетчер" — управляет выбором следующего шага (этапа) диалога.

from typing import Optional, Dict, List
from fastapi import Request

from app.services.assistant.agent_01_consultant import ConsultantStage
from app.services.assistant.agent_02_hello import HelloStage

class Dispatcher:
    """
    Диспетчер выбирает, какой stage (агент) должен обработать текущее сообщение.
    Теперь get_stage_messages принимает dialog_history и lead, и возвращает:
      {"stage": "<имя>", "messages": [...]}
    где messages — список сообщений (dict) формата для GPT.
    """

    def __init__(self, client_id: int, request: Request = None):
        self.client_id = client_id
        self.request = request
        self.log = request.app.state.log if request else None

    async def get_stage_messages(
        self,
        user_input: str,
        lead: Optional[object] = None,
        dialog_history: Optional[List[Dict]] = None,
    ) -> Dict:
        """
        Выбирает HelloStage или ConsultantStage на основе полей lead.
        Правило выбора:
          - если у lead есть непустое поле 'motive'/'motivation' -> переходим к ConsultantStage
          - иначе (нет мотивации) -> HelloStage
        dialog_history передаём дальше в stage.run(), чтобы stage формировал промпт с учётом истории.
        """
        stage_name = "unknown"

        # Получаем мотивацию (поддерживаем оба возможных имени поля: 'motive' и 'motivation')
        motive = None
        if lead:
            motive = getattr(lead, "motive", None) or getattr(lead, "motivation", None)

        # Выбор стадии
        if not motive:
            # Если мотивации нет — используем HelloStage (приветствие и сбор мотивации)
            stage = HelloStage(self.client_id, self.request)
            msgs = await stage.run(user_input=user_input, dialog_history=dialog_history, lead=lead)
            stage_name = "hello"
        else:
            # Если мотивация уже есть — используем ConsultantStage
            stage = ConsultantStage(self.client_id, self.request, base=self.request.app.state.base if getattr(self.request.app.state, "base", None) else None)
            msgs = await stage.run(user_input=user_input, dialog_history=dialog_history, lead=lead)
            stage_name = "consultant"

        # Логирование
        if self.log:
            await self.log.log_info("dispatcher", f"Выбранный агент: {stage_name}", {"client_id": self.client_id})

        return {"stage": stage_name, "messages": msgs}
