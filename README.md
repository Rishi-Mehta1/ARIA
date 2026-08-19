# ARIA

A full-stack Generative AI application with intelligent web search, multi-turn conversation management, and extensible tool execution architecture.

## Table of Contents

- [Overview](#overview)
- [Features](#features)
- [Tech Stack](#tech-stack)
- [Architecture](#architecture)
- [Project Structure](#project-structure)
- [Prerequisites](#prerequisites)
- [Installation](#installation)
- [Configuration](#configuration)
- [Usage](#usage)
- [API Reference](#api-reference)
- [Implementation Details](#implementation-details)
- [Testing](#testing)

## Overview

ARIA is a production-ready GenAI application designed to deliver intelligent, context-aware conversations with real-time web search capabilities. The system combines multiple search engines with fallback mechanisms, preserves reasoning traces across multi-turn conversations, and implements a modular tool execution architecture that separates static tool definitions from request-scoped execution logic.

The application is optimized for local development and testing environments, running directly via uvicorn without containerization. It leverages OpenRouter for LLM inference, providing flexibility in model selection while maintaining OpenAI API compatibility.

## Features

- **Hybrid Search System**: Primary Tavily integration with automatic Serper fallback for high availability
- **Multi-Turn Conversations**: Complete message history with reasoning trace preservation
- **Flexible LLM Integration**: OpenRouter-based inference with environment-configurable model selection
- **In-Memory Document Retrieval**: BM25 search index repopulated on server restart
- **Modular Tool Architecture**: Separated ToolRegistry and InternalToolExecutor for clean context isolation
- **FastAPI Backend**: High-performance async API with automatic OpenAPI documentation
- **Type-Safe Data Models**: Pydantic-based validation and settings management

## Tech Stack

### Core Technologies

| Technology | Version | Purpose |
|------------|---------|---------|
| Python | 3.11 | Runtime environment |
| FastAPI | Latest | Web framework |
| uvicorn | Latest | ASGI server |
| Pydantic | Latest | Data validation |

### AI and Search Infrastructure

| Service | Provider | Role |
|---------|----------|------|
| LLM Inference | OpenRouter | OpenAI-compatible API gateway |
| Primary Search | Tavily | AI-optimized web search |
| Fallback Search | Serper | Google Search API redundancy |
| Document Index | BM25 (rank-bm25) | In-memory full-text search |

### Additional Dependencies

- httpx: Async HTTP client for API calls
- python-dotenv: Environment variable management
- pytest: Testing framework
- black: Code formatting
- flake8: Linting
- mypy: Static type checking

## Architecture

### System Design

ARIA follows a layered architecture pattern:

1. **Client Layer**: FastAPI endpoints handling HTTP requests
2. **Orchestration Layer**: Conversation management and agent core logic
3. **Service Layer**: LLM, search, and indexing services
4. **Tool Layer**: Registry and executor components
5. **Data Layer**: In-memory BM25 index and message stores

### Component Diagram

```
+---------------------------+
|     FastAPI Endpoints     |
|   /chat, /search, /api    |
+---------------------------+
             |
             v
+---------------------------+
|  Orchestration Layer      |
|  - Conversation Manager   |
|  - Agent Core             |
+---------------------------+
             |
    +--------+--------+
    |                 |
    v                 v
+--------+       +--------+
| Search |       |  LLM   |
| Layer  |       | Layer  |
+--------+       +--------+
    |                 |
    v                 v
+--------+       +--------+
| Tavily |       |OpenRtr |
| Serper |       |        |
+--------+       +--------+
    |
    v
+---------------------------+
|   BM25 In-Memory Index    |
|   (repopulated on start)  |
+---------------------------+
```

### Design Decisions

**No Docker Deployment**

The application runs locally via uvicorn for development simplicity and direct environment control. This eliminates container overhead during active development and debugging.

**Hybrid Search Strategy**

Tavily serves as the primary search engine with automatic fallback to Serper on failure. This ensures high availability and broad search coverage without manual intervention.

**LLM Abstraction**

All language model calls route through OpenRouter, enabling model switching via environment variables without code changes. The API maintains OpenAI compatibility for seamless integration.

**Reasoning Preservation**

Multi-turn conversations include detailed reasoning traces in message history, supporting chain-of-thought analysis, debugging, and improved context understanding.

**In-Memory Indexing**

The BM25 search index resides in memory for fast retrieval and repopulates on server restart via the re-ingestion pipeline, eliminating persistent storage complexity.

**Separated Tool Architecture**

ToolRegistry maintains static tool definitions and metadata, while InternalToolExecutor handles request-scoped execution with context injection. This separation enables cleaner testing and isolation.

## Project Structure

```
aria/
├── app/
│   ├── __init__.py
│   ├── main.py                 # FastAPI application entry point
│   ├── config.py               # Configuration and environment settings
│   ├── models/
│   │   ├── __init__.py
│   │   ├── message.py          # Message and conversation schemas
│   │   ├── tool.py             # Tool definition schemas
│   │   └── search.py           # Search request/response models
│   ├── services/
│   │   ├── __init__.py
│   │   ├── llm.py              # OpenRouter LLM service
│   │   ├── search/
│   │   │   ├── __init__.py
│   │   │   ├── base.py         # Abstract search service interface
│   │   │   ├── tavily.py       # Tavily search implementation
│   │   │   ├── serper.py       # Serper search implementation
│   │   │   └── hybrid.py       # Fallback orchestration logic
│   │   └── index/
│   │       ├── __init__.py
│   │       └── bm25.py         # BM25 index management
│   ├── tools/
│   │   ├── __init__.py
│   │   ├── registry.py         # ToolRegistry (static definitions)
│   │   ├── executor.py         # InternalToolExecutor (request-scoped)
│   │   └── internal/           # Built-in tool implementations
│   │       ├── __init__.py
│   │       └── search_tool.py
│   └── orchestration/
│       ├── __init__.py
│       ├── agent.py            # Core agent logic and routing
│       └── conversation.py     # Multi-turn conversation management
├── tests/
│   ├── __init__.py
│   ├── conftest.py             # Pytest fixtures and configuration
│   ├── test_search.py          # Search service tests
│   ├── test_llm.py             # LLM service tests
│   ├── test_tools.py           # Tool execution tests
│   └── test_conversation.py    # Conversation flow tests
├── scripts/
│   ├── __init__.py
│   └── reingest.py             # BM25 index population script
├── .env                        # Environment variables (gitignored)
├── .env.example                # Example environment configuration
├── .gitignore
├── requirements.txt            # Python dependencies
├── pyproject.toml              # Project metadata and tool config
├── pytest.ini                  # Pytest configuration
├── mypy.ini                    # Type checking configuration
└── README.md                   # This file
```

## Prerequisites

Before installation, ensure the following are available:

- Python 3.11 (tested with 3.11.0 and above)
- pip or uv package manager
- API keys for:
  - OpenRouter (LLM inference)
  - Tavily (primary search)
  - Serper (fallback search)

Verify Python version:

```bash
python --version
```

## Installation

### Step 1: Clone Repository

```bash
git clone <repository-url>
cd aria
```

### Step 2: Create Virtual Environment

Using venv:

```bash
python -m venv venv
```

Activate on Linux/macOS:

```bash
source venv/bin/activate
```

Activate on Windows:

```bash
venv\Scripts\activate
```

### Step 3: Install Dependencies

```bash
pip install -r requirements.txt
```

Alternatively, using uv:

```bash
uv pip install -r requirements.txt
```

### Step 4: Configure Environment

Copy the example environment file:

```bash
cp .env.example .env
```

Edit `.env` with your API keys (see [Configuration](#configuration)).

### Step 5: Verify Installation

Run a quick health check:

```bash
python -c "from app.main import app; print('Application loaded successfully')"
```

## Configuration

### Environment Variables

Create a `.env` file in the project root with the following variables:

```bash
# OpenRouter Configuration
OPENROUTER_API_KEY=your_openrouter_api_key
OPENROUTER_MODEL=meta-llama/llama-3.1-70b-instruct

# Search Configuration
TAVILY_API_KEY=your_tavily_api_key
SERPER_API_KEY=your_serper_api_key

# Application Settings
APP_ENV=development
LOG_LEVEL=INFO
HOST=0.0.0.0
PORT=8000

# BM25 Index Configuration
BM25_K1=1.5
BM25_B=0.75
```

### Configuration Reference

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| OPENROUTER_API_KEY | Yes | - | OpenRouter API authentication key |
| OPENROUTER_MODEL | Yes | - | Model identifier (e.g., meta-llama/llama-3.1-70b-instruct) |
| TAVILY_API_KEY | Yes | - | Tavily search API key |
| SERPER_API_KEY | Yes | - | Serper API key for fallback search |
| APP_ENV | No | development | Environment mode (development, staging, production) |
| LOG_LEVEL | No | INFO | Logging level (DEBUG, INFO, WARNING, ERROR) |
| HOST | No | 0.0.0.0 | Server bind address |
| PORT | No | 8000 | Server port |
| BM25_K1 | No | 1.5 | BM25 term frequency parameter |
| BM25_B | No | 0.75 | BM25 length normalization parameter |

### Environment-Specific Configuration

**Development**

```bash
APP_ENV=development
LOG_LEVEL=DEBUG
```

**Production**

```bash
APP_ENV=production
LOG_LEVEL=WARNING
```

## Usage

### Starting the Server

Development mode with auto-reload:

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Production mode:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4
```

### Accessing API Documentation

Once running, access the interactive API documentation:

- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc

### Basic Chat Example

```bash
curl -X POST "http://localhost:8000/chat" \
  -H "Content-Type: application/json" \
  -d '{
    "message": "What are the latest developments in quantum computing?",
    "conversation_id": null
  }'
```

### Multi-Turn Conversation

```bash
# First message
curl -X POST "http://localhost:8000/chat" \
  -H "Content-Type: application/json" \
  -d '{
    "message": "Explain neural networks",
    "conversation_id": null
  }'

# Response includes conversation_id, use it for follow-up
curl -X POST "http://localhost:8000/chat" \
  -H "Content-Type: application/json" \
  -d '{
    "message": "How do they compare to traditional algorithms?",
    "conversation_id": "conv-12345"
  }'
```

### Search Endpoint

```bash
curl -X POST "http://localhost:8000/search" \
  -H "Content-Type: application/json" \
  -d '{
    "query": "machine learning best practices 2024"
  }'
```

## API Reference

### Endpoints

#### POST /chat

Initiates or continues a conversation.

**Request Body:**

```json
{
  "message": "string (required)",
  "conversation_id": "string (optional)"
}
```

**Response:**

```json
{
  "conversation_id": "conv-12345",
  "message": {
    "id": "msg-67890",
    "role": "assistant",
    "content": "Response text...",
    "reasoning": {
      "search_query": "original search query",
      "sources_used": ["source-1", "source-2"],
      "confidence_score": 0.87
    },
    "timestamp": "2024-01-15T10:30:00Z"
  }
}
```

**Status Codes:**

- 200: Success
- 400: Invalid request
- 429: Rate limit exceeded
- 500: Internal server error

#### POST /search

Performs a web search using the hybrid Tavily/Serper system.

**Request Body:**

```json
{
  "query": "string (required)",
  "num_results": "integer (optional, default: 5)"
}
```

**Response:**

```json
{
  "results": [
    {
      "title": "Result title",
      "url": "https://example.com",
      "snippet": "Result snippet...",
      "source": "tavily"
    }
  ],
  "search_time_ms": 234
}
```

#### GET /conversations/{conversation_id}

Retrieves complete conversation history with reasoning traces.

**Response:**

```json
{
  "id": "conv-12345",
  "messages": [
    {
      "id": "msg-001",
      "role": "user",
      "content": "Initial question",
      "timestamp": "2024-01-15T10:00:00Z"
    },
    {
      "id": "msg-002",
      "role": "assistant",
      "content": "Response...",
      "reasoning": {
        "search_query": "...",
        "sources_used": [...],
        "confidence_score": 0.92
      },
      "timestamp": "2024-01-15T10:00:05Z"
    }
  ],
  "created_at": "2024-01-15T10:00:00Z",
  "updated_at": "2024-01-15T10:05:00Z"
}
```

#### DELETE /conversations/{conversation_id}

Deletes a conversation and all associated messages.

**Status Codes:**

- 204: Success (no content)
- 404: Conversation not found

#### GET /health

Health check endpoint.

**Response:**

```json
{
  "status": "healthy",
  "timestamp": "2024-01-15T10:00:00Z",
  "services": {
    "llm": "operational",
    "search": "operational",
    "index": "operational"
  }
}
```

### Data Models

#### Message

```python
class Message(BaseModel):
    id: str
    role: Literal["user", "assistant", "system"]
    content: str
    reasoning: Optional[ReasoningTrace] = None
    timestamp: datetime
```

#### ReasoningTrace

```python
class ReasoningTrace(BaseModel):
    search_query: Optional[str]
    sources_used: List[str]
    confidence_score: float
    tool_calls: Optional[List[ToolCall]] = None
```

#### Conversation

```python
class Conversation(BaseModel):
    id: str
    messages: List[Message]
    created_at: datetime
    updated_at: datetime
```

## Implementation Details

### Hybrid Search Service

The search layer implements a fallback pattern with automatic retry:

```python
class HybridSearchService:
    def __init__(self, tavily: TavilyService, serper: SerperService):
        self.primary = tavily
        self.fallback = serper
    
    async def search(self, query: str, num_results: int = 5) -> SearchResults:
        try:
            return await self.primary.search(query, num_results)
        except SearchServiceError as e:
            logger.warning(f"Primary search failed: {e}, falling back to Serper")
            return await self.fallback.search(query, num_results)
```

### BM25 Index Initialization

The in-memory index populates on application startup:

```python
@app.on_event("startup")
async def initialize_bm25_index():
    documents = await load_documents_from_source()
    bm25 = BM25Okapi(k1=BM25_K1, b=BM25_B)
    bm25.index(documents)
    app.state.bm25_index = bm25
    logger.info(f"BM25 index initialized with {len(documents)} documents")
```

### Tool Execution Architecture

```python
# Static tool definitions
class ToolRegistry:
    _instance = None
    
    def __init__(self):
        self.tools: Dict[str, ToolDefinition] = {}
    
    def register(self, tool: ToolDefinition) -> None:
        self.tools[tool.name] = tool
    
    def get(self, name: str) -> ToolDefinition:
        return self.tools[name]

# Request-scoped execution
class InternalToolExecutor:
    def __init__(self, registry: ToolRegistry, context: RequestContext):
        self.registry = registry
        self.context = context
    
    async def execute(self, tool_name: str, params: Dict[str, Any]) -> Any:
        tool = self.registry.get(tool_name)
        return await tool.handler(params, context=self.context)
```

### Conversation Management

```python
class ConversationManager:
    def __init__(self):
        self.conversations: Dict[str, Conversation] = {}
    
    async def create(self, first_message: Message) -> Conversation:
        conv_id = generate_id()
        conversation = Conversation(
            id=conv_id,
            messages=[first_message],
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow()
        )
        self.conversations[conv_id] = conversation
        return conversation
    
    async def append(self, conversation_id: str, message: Message) -> None:
        conversation = self.conversations[conversation_id]
        conversation.messages.append(message)
        conversation.updated_at = datetime.utcnow()
```

## Testing

### Running Tests

Execute the full test suite:

```bash
pytest tests/ -v
```

With coverage reporting:

```bash
pytest tests/ -v --cov=app --cov-report=html
```

### Test Structure

- `test_search.py`: Unit tests for Tavily, Serper, and hybrid search
- `test_llm.py`: LLM service integration tests with mocked OpenRouter
- `test_tools.py`: Tool registry and executor tests
- `test_conversation.py`: Multi-turn conversation flow tests
- `test_api.py`: End-to-end API endpoint tests

### Example Test

```python
async def test_hybrid_search_fallback():
    tavily_mock = AsyncMock(side_effect=SearchServiceError("Tavily unavailable"))
    serper_mock = AsyncMock(return_value=SearchResults([...]))
    
    service = HybridSearchService(tavily_mock, serper_mock)
    results = await service.search("test query")
    
    assert len(results) > 0
    serper_mock.assert_called_once()
```

Enable debug logging:

```bash
LOG_LEVEL=DEBUG uvicorn app.main:app --reload
```

To clear and reinitialize the BM25 index:

```bash
python scripts/reingest.py
```

## Deployment

### Local Production

Run with multiple workers:

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4
```

### Environment Configuration

Ensure production environment variables:

```bash
APP_ENV=production
LOG_LEVEL=WARNING
OPENROUTER_API_KEY=prod_key
TAVILY_API_KEY=prod_key
SERPER_API_KEY=prod_key
```

### Health Monitoring

Implement health checks for load balancers:

```bash
curl http://localhost:8000/health
```