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

## Tech Stack

| Layer      | Technology                                       |
| ---------- | ------------------------------------------------ |
| Backend    | Python 3.11+, FastAPI, Uvicorn                   |
| Frontend   | Vue 3, TypeScript, Vite, PDF.js, D3              |
| Vector DB  | Qdrant                                           |
| Graph DB   | Kuzu                                             |
| Relational | PostgreSQL 16                                    |
| LLM        | Ollama (local), DeepSeek API, OpenAI-compatible   |
| Embedding  | BAAI/bge-m3 via Ollama or SiliconFlow API        |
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

## Configuration

| Variable                    | Description                   | Default                          |
| --------------------------- | ----------------------------- | -------------------------------- |
| `LLM_MODEL`                 | LLM backend (ollama/deepseek) | `ollama`                         |
| `DEEPSEEK_API_KEY`          | DeepSeek API key              | —                                |
| `EMBEDDING_MODEL`           | Embedding backend             | `ollama`                         |
| `OPENAI_EMBEDDING_API_KEY`  | OpenAI-compatible API key     | —                                |
| `OPENAI_EMBEDDING_MODEL`    | Embedding model name          | `BAAI/bge-m3`                    |
| `MINERU_ENABLED`            | Enable MinerU PDF parsing     | `true`                           |
| `GRAPH_ENABLED`             | Enable GraphRAG pipeline      | `true`                           |

See `app/config.py` for all available settings.

## API Endpoints

| Method | Path                       | Description              |
| ------ | -------------------------- | ------------------------ |
| GET    | `/health`                  | Health check             |
| POST   | `/api/documents/upload`    | Upload document          |
| GET    | `/api/documents`           | List documents           |
| DELETE | `/api/documents/{id}`      | Delete document          |
| POST   | `/api/chat/query`          | Send chat query          |
| GET    | `/api/sessions`            | List chat sessions       |
| GET    | `/api/graph/entities`      | Get extracted entities   |
| GET    | `/api/graph/communities`   | Get community summaries  |
| GET    | `/api/graph/local`         | Local graph search       |

## Project Structure

```
.
├── app/
│   ├── api/            # FastAPI routes
│   ├── chunking/       # Document chunking pipeline
│   ├── config.py       # Settings (pydantic-settings)
│   ├── extraction/     # Entity extraction logic
│   ├── generation/     # LLM prompt building & hallucination check
│   ├── graph/          # GraphRAG (Kuzu, community, fusion)
│   ├── ingestion/      # Document upload & parsing
│   ├── llm/            # LLM client & embedder adapters
│   ├── models/         # Pydantic data models
│   ├── reranking/      # Result reranking
│   ├── retrieval/      # Search & retrieval logic
│   └── storage/        # Postgres, Qdrant, file store
├── frontend/           # Vue 3 + TypeScript SPA
├── migrations/         # SQL migration scripts
├── eval/               # Evaluation configs & datasets
├── data/               # Runtime storage (gitignored)
└── docker-compose.yml
```

## License

MIT
