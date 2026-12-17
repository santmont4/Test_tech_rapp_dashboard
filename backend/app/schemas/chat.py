from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

# Tope duro del esquema; el límite configurable (CHAT_MAX_MESSAGE_CHARS) se valida en el router.
HARD_MAX_MESSAGE_CHARS = 5000


class ChatRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    message: str = Field(min_length=1, max_length=HARD_MAX_MESSAGE_CHARS)
    from_: datetime | None = Field(default=None, alias="from")  # rango visible en el dashboard
    to: datetime | None = None
    metric: str | None = None


class RangeUsed(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    from_: datetime = Field(alias="from")
    to: datetime  # exclusivo
    origin: str  # "mensaje", "visible" o "por defecto"


class ChatResponse(BaseModel):
    answer: str
    intent: str
    data: dict[str, Any]  # los números usados en la respuesta, tal como los dio el servicio
    source: list[str]  # servicios que produjeron esos números
    suggestions: list[str]  # 3 preguntas rápidas
    found: bool
    range_used: RangeUsed | None = None
