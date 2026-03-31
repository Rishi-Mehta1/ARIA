"""Central API router registry."""

from fastapi import APIRouter

from api.routes.auth import router as auth_router
from api.routes.chat import router as chat_router
from api.routes.graph import router as graph_router
from api.routes.ingest import router as ingest_router
from api.routes.query import router as query_router

api_router = APIRouter()

api_router.include_router(ingest_router)
api_router.include_router(query_router)
api_router.include_router(chat_router)
api_router.include_router(graph_router)
api_router.include_router(auth_router)

