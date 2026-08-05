# RAG Knowledge Base System

An end-to-end Retrieval-Augmented Generation (RAG) system with GraphRAG capabilities, supporting multi-format document ingestion, semantic search, and LLM-powered question answering.

## Architecture

```
Document → Parsing → Chunking → Embedding → Qdrant (Vector DB)
                         ↓
                  Entity Extraction → Kuzu (Graph DB) → Community Detection
                         ↓
                  PostgreSQL (Metadata)
                         ↓
                  Retrieval → Reranking → Generation → Answer
```

### Key Components

- **Document Ingestion** — PDF (PyMuPDF/MinerU), Word, Excel, and plain text parsing with intelligent chunking
- **Vector Search** — Qdrant-based semantic retrieval with configurable embedding backends (Ollama, OpenAI-compatible APIs)
- **GraphRAG** — Automatic entity-relationship extraction, knowledge graph construction (Kuzu), Leiden community detection, and multi-level graph summarization
- **LLM Generation** — Pluggable LLM backends (Ollama, DeepSeek) with context-aware prompt construction and hallucination detection
- **Session Management** — Multi-turn conversations with chat history stored in PostgreSQL
- **Multi-Tenant Auth** — JWT-based authentication with tenant isolation and RBAC (owner/admin/editor/viewer roles)
- **Knowledge Base Management** — Create and manage multiple knowledge bases with shared/private visibility and per-user permissions
- **Context Management** — Automatic conversation history compression with LLM-generated summaries for efficient multi-turn dialogue
- **Graph-Based Recall** — Entity extraction from queries with local graph traversal and global community summary search
- **MCP Server Integration** — Expose RAG capabilities as MCP tools for AI agent integration
- **Redis Caching** — Session summary caching for faster context retrieval

## Tech Stack

| Layer      | Technology                                       |
| ---------- | ------------------------------------------------ |
| Backend    | Python 3.11+, FastAPI, Uvicorn                   |
| Frontend   | Vue 3, TypeScript, Vite, PDF.js, D3              |
| Vector DB  | Qdrant                                           |
| Graph DB   | Kuzu                                             |
| Relational | PostgreSQL 16                                    |
| Cache      | Redis                                            |
| LLM        | Ollama (local), DeepSeek API, OpenAI-compatible   |
| Embedding  | BAAI/bge-m3 via Ollama or SiliconFlow API        |
| Reranker   | BAAI/bge-reranker-v2-m3                          |
| PDF Parse  | PyMuPDF, MinerU (optional high-precision)        |

## Quick Start

### Prerequisites

- Python 3.11+
- Node.js 20+
- Docker & Docker Compose
- [uv](https://docs.astral.sh/uv/) (Python package manager)
- [Ollama](https://ollama.com) (for local LLM/embedding)

### 1. Start Infrastructure

```bash
# Start PostgreSQL and Qdrant
docker compose up -d postgres qdrant

# Initialize database tables
docker compose exec -T postgres psql -U rag -d rag < migrations/001_init.sql
docker compose exec -T postgres psql -U rag -d rag < migrations/002_chat_sessions.sql
```

### 2. Start Backend

```bash
# Install dependencies and create venv
uv sync

# Pull models (if using Ollama)
ollama pull bge-m3
ollama pull qwen3.5:9b

# Start API server
uv run uvicorn app.main:app --reload --port 8000
```

### 3. Start Frontend

```bash
cd frontend
npm install
npm run dev
```

Visit http://localhost:3000

### 4. Full Stack (Docker)

```bash
# Set LLM credentials
cp .env.example .env  # edit with your API keys

# Start all services
docker compose --profile full up -d
```

## Operation
1）上传文件，选择解析方式；
<img width="3024" height="1812" alt="image" src="https://github.com/user-attachments/assets/28380bf7-1166-4390-8fe4-23229c0b6f3a" />
2）自动构造图谱（异步）
<img width="3024" height="1814" alt="image" src="https://github.com/user-attachments/assets/d6f482c6-2afb-4f41-8ac5-21ad8e6ad96f" />
3）问询
<img width="3024" height="1812" alt="image" src="https://github.com/user-attachments/assets/f64b0833-d6b8-407f-bd95-708df34e0e86" />


## Evaluation Results

RAGChecker evaluation on 280 questions (2026-07-21):

| Category | Metric | Value |
|----------|--------|-------|
| **Retrieval** | Chunk Precision@K | 0.1481 |
| | Chunk Recall@K | 0.7607 |
| | Chunk MRR | 0.6007 |
| **Generation** | Faithfulness | 0.8623 |
| | Correctness | 0.5648 |
| | Hallucination Rate | 0.1377 |
| | Missing Rate | 0.1885 |

**Per Question Type:**

| Metric | Type A (Single-Chunk) | Type B (Multi-Chunk) | Type C (Cross-Doc) |
|--------|----------------------|---------------------|-------------------|
| Count | 203 | 68 | 9 |
| Recall@K | 0.8571 | 0.5368 | 0.2778 |
| Faithfulness | 0.9107 | 0.7230 | 0.8222 |
| Correctness | 0.5924 | 0.5074 | 0.3778 |

**Key Findings:**
- Faithfulness is strong (86.2%) - answers stay grounded in retrieved context
- Type A (single-chunk) performs best with 85.7% recall and 91.1% faithfulness
- Type B/C (multi-chunk/cross-doc) show retrieval degradation, indicating need for multi-hop retrieval
- LLM: Xiaomi MiMo v2.5 Pro | Embedding: BAAI/bge-m3 | Reranker: BAAI/bge-reranker-v2-m3

See `scripts/ragchecker_full_report.md` for detailed analysis.

---
## Configuration

| Variable                    | Description                      | Default                          |
| --------------------------- | -------------------------------- | -------------------------------- |
| `LLM_MODEL`                 | LLM backend                      | `ollama`                         |
| `DEEPSEEK_API_KEY`          | DeepSeek API key                 | —                                |
| `XIAOMI_API_KEY`            | Xiaomi MiMo API key              | —                                |
| `EMBEDDING_MODEL`           | Embedding backend                | `ollama`                         |
| `OPENAI_EMBEDDING_API_KEY`  | OpenAI-compatible embedding key  | —                                |
| `OPENAI_EMBEDDING_MODEL`    | Embedding model name             | `BAAI/bge-m3`                    |
| `RERANKER_MODEL`            | Reranker model                   | `BAAI/bge-reranker-v2-m3`       |
| `RERANKER_API_KEY`          | Reranker API key (SiliconFlow)   | —                                |
| `MINERU_ENABLED`            | Enable MinerU PDF parsing        | `true`                           |
| `GRAPH_ENABLED`             | Enable GraphRAG pipeline         | `true`                           |
| `REDIS_HOST`                | Redis host for caching           | `localhost`                      |
| `JWT_SECRET`                | JWT signing secret               | (change in production)           |

See `app/config.py` for all available settings.

## API Endpoints

| Method | Path                         | Description                    |
| ------ | ---------------------------- | ------------------------------ |
| GET    | `/health`                    | Health check                   |
| POST   | `/api/auth/login`            | User login (returns JWT)       |
| GET    | `/api/auth/me`               | Get current user info          |
| POST   | `/api/auth/change-password`  | Change password                |
| POST   | `/api/knowledge-bases/`      | Create knowledge base          |
| GET    | `/api/knowledge-bases/`      | List knowledge bases           |
| POST   | `/api/documents/upload`      | Upload document                |
| GET    | `/api/documents`             | List documents                 |
| DELETE | `/api/documents/{id}`        | Delete document                |
| POST   | `/api/chat/`                 | Send chat query (RAG)          |
| GET    | `/api/sessions/`             | List chat sessions             |
| GET    | `/api/graph/search`          | Search entities by keyword     |
| GET    | `/api/graph/overview`        | Graph statistics               |
| GET    | `/api/graph/explore`         | Explore top entities           |

## Project Structure

```
.
├── app/
│   ├── api/            # FastAPI routes (auth, chat, documents, graph, KB)
│   ├── auth/           # JWT auth, password hashing, RBAC permissions
│   ├── chunking/       # Document chunking pipeline
│   ├── config.py       # Settings (pydantic-settings)
│   ├── context/        # Multi-turn context manager with summary compression
│   ├── extraction/     # Entity extraction logic
│   ├── generation/     # LLM prompt building & hallucination check
│   ├── graph/          # GraphRAG (Kuzu, community, fusion, recall)
│   ├── ingestion/      # Document upload & parsing
│   ├── llm/            # LLM client & embedder adapters
│   ├── models/         # Pydantic data models
│   ├── reranking/      # Result reranking
│   ├── retrieval/      # Search & retrieval logic
│   └── storage/        # Postgres, Qdrant, Redis, file store
├── frontend/           # Vue 3 + TypeScript SPA (with LoginView, KBView)
├── migrations/         # SQL migration scripts (001-006)
├── scripts/            # Evaluation scripts & RAGChecker results
├── mcp_server.py       # MCP server wrapper for AI agent integration
├── eval/               # Evaluation configs & datasets
├── data/               # Runtime storage (gitignored)
└── docker-compose.yml
```

## MCP Server

The system includes an MCP server (`mcp_server.py`) for AI agent integration:

```bash
# Run as stdio transport (for Claude Code, etc.)
python mcp_server.py

# Run as SSE transport
MCP_TRANSPORT=sse MCP_PORT=9000 python mcp_server.py
```

Available MCP tools:
- `rag_login` — Authenticate and store JWT token
- `rag_list_knowledge_bases` — List accessible knowledge bases
- `rag_create_knowledge_base` — Create a new knowledge base
- `rag_list_documents` — List documents in a KB
- `rag_upload_document` — Upload document for indexing
- `rag_get_document_chunks` — Get chunks of a document
- `rag_query` — Ask a question (core RAG tool)
- `rag_list_sessions` — List chat sessions
- `rag_search_graph` — Search entities in knowledge graph
- `rag_explore_graph` — Get graph overview

## License

MIT
