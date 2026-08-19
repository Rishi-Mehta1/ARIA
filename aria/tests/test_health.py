import pytest
from httpx import ASGITransport, AsyncClient

from agent.models import ChatStreamEvent, ChatStreamEventType
from api.routes import chat as chat_routes
from main import app

pytestmark = pytest.mark.asyncio


async def _get_client() -> AsyncClient:
    transport = ASGITransport(app=app)
    return AsyncClient(transport=transport, base_url="http://test")


async def test_health_returns_expected_shape() -> None:
    async with await _get_client() as client:
        response = await client.get("/health")

    assert response.status_code == 200
    payload = response.json()

    assert payload["status"] == "ok"
    assert "env" in payload
    assert payload["version"] == "0.1.0"
    assert "embedding_model" in payload
    assert "llm_model" in payload
    assert "services" in payload
    assert "qdrant" in payload["services"]
    assert "neo4j" in payload["services"]


async def test_ingest_route_live() -> None:
    async with await _get_client() as client:
        response = await client.get("/api/v1/ingest/")
    assert response.status_code == 200


async def test_query_route_live() -> None:
    async with await _get_client() as client:
        response = await client.get("/api/v1/query/")
    assert response.status_code == 200


async def test_chat_route_live() -> None:
    async with await _get_client() as client:
        response = await client.get("/api/v1/chat/")
    assert response.status_code == 200


async def test_graph_route_live() -> None:
    async with await _get_client() as client:
        response = await client.get("/api/v1/graph/")
    assert response.status_code == 200


class _FakeStreamingAgent:
    async def run_streaming(self, request):
        sid = request.session_id
        yield ChatStreamEvent(
            event_type=ChatStreamEventType.DELTA,
            session_id=sid,
            iteration=1,
            data={"delta": "Hello"},
        )
        yield ChatStreamEvent(
            event_type=ChatStreamEventType.TOOL_CALL,
            session_id=sid,
            iteration=1,
            data={"tool_name": "rag_search", "tool_input": {"query": "hello"}},
        )
        yield ChatStreamEvent(
            event_type=ChatStreamEventType.TOOL_RESULT,
            session_id=sid,
            iteration=1,
            data={"tool_name": "rag_search", "success": True, "result": "doc hit"},
        )
        yield ChatStreamEvent(
            event_type=ChatStreamEventType.FINAL_ANSWER,
            session_id=sid,
            iteration=1,
            data={"answer": "Final answer"},
        )
        yield ChatStreamEvent(
            event_type=ChatStreamEventType.DONE,
            session_id=sid,
            iteration=1,
            data={"iterations": 1},
        )


def _collect_sse(raw: str) -> tuple[list[str], list[str]]:
    events: list[str] = []
    payloads: list[str] = []
    for line in raw.splitlines():
        if line.startswith("event: "):
            events.append(line.split("event: ", 1)[1])
        if line.startswith("data: "):
            payloads.append(line.split("data: ", 1)[1])
    return events, payloads


async def test_chat_session_crud() -> None:
    async with await _get_client() as client:
        create = await client.post("/api/v1/chat/sessions", json={})
        assert create.status_code == 200
        session_id = create.json()["session_id"]

        listed = await client.get("/api/v1/chat/sessions")
        assert listed.status_code == 200
        assert any(item["session_id"] == session_id for item in listed.json()["sessions"])

        fetched = await client.get(f"/api/v1/chat/sessions/{session_id}")
        assert fetched.status_code == 200
        assert fetched.json()["session_id"] == session_id

        deleted = await client.delete(f"/api/v1/chat/sessions/{session_id}")
        assert deleted.status_code == 200
        assert deleted.json() == {"session_id": session_id, "deleted": True}


async def test_chat_stream_emits_required_events(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chat_routes, "get_agent", lambda: _FakeStreamingAgent())

    async with await _get_client() as client:
        async with client.stream("POST", "/api/v1/chat/", json={"message": "hello"}) as response:
            assert response.status_code == 200
            assert response.headers["content-type"].startswith("text/event-stream")
            raw = ""
            async for chunk in response.aiter_text():
                raw += chunk

    events, payloads = _collect_sse(raw)
    assert "delta" in events
    assert "tool_call" in events
    assert "tool_result" in events
    assert "final_answer" in events
    assert "done" in events
    assert any('"session_id"' in payload for payload in payloads)


async def test_chat_stream_requires_message() -> None:
    async with await _get_client() as client:
        response = await client.post("/api/v1/chat/", json={"session_id": "abc"})
    assert response.status_code == 422


async def test_openapi_examples_present_for_core_contracts() -> None:
    async with await _get_client() as client:
        response = await client.get("/openapi.json")

    assert response.status_code == 200
    openapi = response.json()
    schemas = openapi["components"]["schemas"]

    expected_schema_examples = [
        "ChatRequest",
        "AgentRequest",
        "RAGResponse",
        "FusionRequest",
        "URLIngestRequest",
        "GraphSearchRequest",
        "ExploreRequest",
        "AuthStatusResponse",
    ]

    for schema_name in expected_schema_examples:
        assert schema_name in schemas
        assert "example" in schemas[schema_name]

    upload_url_body = openapi["paths"]["/api/v1/ingest/upload-url"]["post"]["requestBody"]["content"]["application/json"]
    if "examples" not in upload_url_body:
        schema_ref = upload_url_body["schema"]["$ref"].split("/")[-1]
        assert "example" in schemas[schema_ref]
