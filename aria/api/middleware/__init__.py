"""API middleware package for ARIA."""

from __future__ import annotations

import time

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from core.logger import get_logger

logger = get_logger(__name__)


class RequestLoggingMiddleware(BaseHTTPMiddleware):
	"""Structured request logging middleware."""

	async def dispatch(self, request: Request, call_next):
		start = time.perf_counter()
		response = await call_next(request)
		duration_ms = (time.perf_counter() - start) * 1000

		payload = {
			"method": request.method,
			"path": request.url.path,
			"status_code": response.status_code,
			"duration_ms": round(duration_ms, 2),
		}

		if response.status_code >= 500:
			logger.error("Request completed", extra=payload)
		elif response.status_code >= 400:
			logger.warning("Request completed", extra=payload)
		else:
			logger.info("Request completed", extra=payload)

		return response

