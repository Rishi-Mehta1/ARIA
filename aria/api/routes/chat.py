"""Chat endpoints."""

from fastapi import APIRouter

router = APIRouter(prefix="/chat", tags=["Chat"])


@router.get("/")
async def chat_root() -> dict[str, str]:
    return {"message": "chat router live"}
