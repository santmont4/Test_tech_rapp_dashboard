"""POST /chat: chatbot por reglas. Sin lógica propia: valida, limita y llama al servicio."""

import logging
import math

from fastapi import APIRouter, Request

from app.errors import InvalidParameterError, RateLimitedError
from app.rate_limit import RateLimiter
from app.routers.deps import RepoDep, SettingsDep, resolve_metric, to_local
from app.schemas.chat import ChatRequest, ChatResponse
from app.services.chatbot import answer

router = APIRouter(tags=["chat"])
logger = logging.getLogger(__name__)


def get_limiter(request: Request) -> RateLimiter:
    return request.app.state.chat_limiter


@router.post("/chat")
def chat(body: ChatRequest, request: Request, repo: RepoDep, settings: SettingsDep) -> ChatResponse:
    # Detrás de un proxy, uvicorn --proxy-headers pone aquí la IP real del cliente.
    ip = request.client.host if request.client else "desconocida"
    retry_after = get_limiter(request).hit(ip)
    if retry_after is not None:
        logger.warning("chat rate limit ip=%s", ip)
        seconds = math.ceil(retry_after)
        raise RateLimitedError(
            f"Hiciste muchas preguntas seguidas. Espera {seconds} s y vuelve a intentarlo.",
            {"retry_after_seconds": seconds},
        )
    if len(body.message) > settings.chat_max_message_chars:
        raise InvalidParameterError(
            f"El mensaje es muy largo: máximo {settings.chat_max_message_chars} caracteres.",
            {"max_chars": settings.chat_max_message_chars, "chars": len(body.message)},
        )
    tz = settings.timezone
    full = repo.get_series(resolve_metric(repo, body.metric), None, None)
    return answer(body.message, full, tz, to_local(body.from_, tz), to_local(body.to, tz))
