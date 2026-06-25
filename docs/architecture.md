# Architecture

Career Memory turns raw work notes (journal entries, voice memos, project zips)
into structured, searchable **achievements**, then lets you query and export
them through a chat agent and an MCP server.

## High-level flow

```mermaid
flowchart TD
    subgraph Frontend["Frontend — Next.js 15"]
        UI[Journal / Projects / Timeline / Chat / Export]
    end

    subgraph API["Backend — FastAPI (/api/v1)"]
        Entries[entries]
        Voice[voice]
        Projects[projects]
        Achievements[achievements]
        Chat[chat - SSE]
        Export[export]
        Admin[admin]
    end

    subgraph Services["Services"]
        LLM[LLM wrapper - LiteLLM]
        Embed[EmbeddingService - sentence-transformers]
        Transcribe[Transcription - Whisper via LiteLLM]
    end

    subgraph Agents["LangGraph agents"]
        Ingestion[Ingestion agent\nfind_related → extract → critic ↔ refine → persist]
        Conversation[Conversation agent\nroute → retrieve → tools → synthesize]
    end

    DB[(Postgres + pgvector\nraw_entries, achievements,\nevidence_links, conversations, messages)]
    Scheduler[APScheduler\nevery N minutes]
    MCP[MCP server\ncareer-memory tools]

    UI -->|REST + SSE| API
    Entries --> DB
    Voice --> Transcribe --> DB
    Projects --> DB
    Achievements --> DB

    Admin --> Ingestion
    Scheduler --> Ingestion
    Ingestion --> Embed
    Ingestion --> LLM
    Ingestion --> DB

    Chat --> Conversation
    Conversation --> LLM
    Conversation --> Embed
    Conversation --> DB

    Export --> LLM
    Export --> DB

    MCP --> DB
    MCP --> LLM
```

## Pipeline in words

1. **Capture.** Journal text, transcribed voice, and project-zip summaries are
   all stored as `raw_entries`.
2. **Ingest.** On a schedule (or via the admin endpoint), unprocessed entries
   are clustered and run through the ingestion LangGraph: it finds related
   existing achievements, extracts a draft, critiques and refines it (up to two
   rounds), then persists an `achievement` with an embedding and links to the
   evidence entries.
3. **Review.** The Timeline UI lists achievements; they can be edited, approved,
   or hidden through the achievements API.
4. **Query & export.** The chat agent answers questions grounded in retrieved
   achievements (hybrid pgvector + full-text search) and can draft resume
   bullets, reviews, STAR stories, and promotion packets — the same tools are
   exposed to Claude Desktop through the MCP server.

## Key technical choices

- **Hybrid search** — semantic (pgvector cosine) and full-text (`ts_rank`)
  results are fused with Reciprocal Rank Fusion (k=60).
- **Provider-agnostic LLM** — all model calls go through LiteLLM, so the model
  is swappable via `LLM_MODEL` + the matching provider key.
- **Streaming chat** — the conversation graph streams tokens through LangGraph's
  stream writer, which the chat endpoint forwards as Server-Sent Events.
