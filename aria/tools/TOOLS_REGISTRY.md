# ARIA Tool Registry

> Updated after every new tool is added.
> All tools are accessible via `POST /api/v1/chat/tools/execute`
> and automatically available to the Phase 6 orchestration agent.

## Registered Tools

| Tool Name          | Class               | Credentials Required              | Status          |
|--------------------|---------------------|-----------------------------------|-----------------|
| `echo`             | EchoTool            | None                              | Always ready    |
| `web_search`       | WebSearchTool       | TAVILY_API_KEY or SERPER_API_KEY  | Ready           |
| `gmail_search`     | GmailTool           | GOOGLE_REFRESH_TOKEN              | Ready           |
| `google_calendar`  | GoogleCalendarTool  | GOOGLE_REFRESH_TOKEN              | Ready           |
| `github_search`    | GitHubTool          | GITHUB_TOKEN (optional)           | Ready           |

## Adding a New Tool

1. Copy `tools/TOOL_TEMPLATE.py` → `tools/your_tool.py`
2. Implement `name`, `description`, `parameters`, `execute()`
3. Add credentials to `core/config.py` + `.env.example`
4. Register in `main.py` lifespan block
5. Add `tests/test_your_tool.py` with mocked HTTP
6. Update this table

## Tool Design Rules

- `execute()` must **never raise** — always return `ToolResult`
- Credential check at execute time, not `__init__`
- Return `ToolResult(success=False)` with a helpful `error` message if credentials missing
- Tool must register even without credentials — app startup must not fail
- All HTTP calls use `httpx.AsyncClient` with `timeout=15.0`
- Integration tests marked `@pytest.mark.integration`, skipped if credentials absent
- All inputs have defaults filled by `safe_execute()` before `execute()` is called

## Auth Patterns

| Pattern           | Example Tool       | How it works                                                |
|-------------------|--------------------|-------------------------------------------------------------|
| API key (header)  | WebSearchTool      | Key read from `get_settings()` at execute time              |
| API key (bearer)  | GitHubTool         | `Authorization: Bearer {token}` header                      |
| OAuth2 refresh    | GmailTool          | `GoogleTokenManager` singleton auto-refreshes access token  |

## Rate Limits Reference

| Service          | Unauthenticated | Authenticated             |
|------------------|-----------------|---------------------------|
| GitHub API       | 60 req/hr       | 5000 req/hr (PAT)         |
| Gmail API        | N/A             | 1B quota units/day        |
| Calendar API     | N/A             | 1M queries/day            |
| Tavily           | N/A             | 1000 searches/month (free)|
| Serper           | N/A             | 2500 queries (free tier)  |
