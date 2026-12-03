# Phase 4 — Chat Architecture

## Scope and provider boundary

The chatbot is a conversational feature, not a research orchestrator. LangGraph-based research planning and execution remain Phase 5 work. The Angular client talks to the FastAPI chat routes; conversation rules, authorization, tool execution, persistence, and provider selection stay in the backend.

`backend/app/modules/chat/providers.py` defines the normalized streaming contract (`ChatProvider`, `ChatProviderRequest`, and `ChatProviderEvent`). The development-only `deterministic_fake` adapter remains available. The Gemini adapter uses the Google Generative Language streaming API, keeps the key in an HTTP header, supports JSON-mode planning and the registered Company Context function, and never exposes provider error bodies or credentials.

`CHAT_PROVIDER`/`CHAT_MODEL` can explicitly select Gemini. If the chat provider is left at its deterministic default and the optional LLM configuration selects Gemini with a key, MISA uses that configured Gemini model. A selected provider with a missing key fails visibly instead of silently falling back to simulated responses.

## Request and streaming flow

1. Authenticated users create a standalone conversation or bind it to one of their own Company Contexts. The binding is fixed for that conversation.
2. The send endpoint verifies ownership and feature permission, validates the message and idempotency key, then persists the user message and queued assistant attempt before returning an SSE response.
3. `ChatService` builds a bounded conversation history and sends a normalized request to the selected adapter. Gemini text deltas are appended to the assistant message as they arrive.
4. The stream emits typed `start`, `delta`, `tool`, `citations`, `error`, `cancelled`, and `done` events. A reconnect with the same send key replays the completed response instead of inserting another assistant message.
5. A provider or connection failure leaves the partial assistant content persisted and the attempt marked failed. Retry creates a distinct assistant attempt associated with the original user message. Cancellation is recorded server-side and checked between provider events.

The Angular `ApiService` incrementally decodes UTF-8 SSE frames rather than assuming a frame aligns with a network chunk. The chat component restores conversations and messages from the API, routes conversation selection by ID, and renders model output as escaped text rather than HTML.

## Persistence and ownership

The additive `r13_0005` migration leaves the existing `misa_chat_conversations` table in place and adds owner-scoped messages, tool execution history, and citations. Composite owner/conversation and owner/message foreign keys prevent child records from being attached across users. Reads and mutations filter by the authenticated owner; browser-supplied owner IDs are never accepted.

Provider mode/name, model name, prompt version, execution duration, status, and error code are retained on message records. Usage remains unknown when an adapter does not report it; the fake adapter does not claim token usage.

## Tools and sources

`ChatToolRegistry` exposes a single read-only `get_company_context` tool. Gemini receives only its function declaration when the conversation is bound to an owned Company Context. Its input and output use strict Pydantic schemas, context and owner IDs come from the authenticated conversation (not model arguments), execution is time-bounded, and every call is recorded. Tool results are returned to Gemini only to complete that response. No arbitrary SQL, filesystem, URL-fetch, or destructive action tool is available.

Citations are created only after the referenced Company Context, approved website source, or document is verified against the conversation owner and bound context. Citation retrieval repeats the access check. The client only opens HTTP(S) citation links.

## Configuration and verification boundary

Runtime settings include provider/model selection, message/history/output limits, request/tool timeouts, retry limits, and tool-round limits. Gemini credentials and optional default-model settings are read from `.env` or the ignored `.env.discovery.local`; `.env.example` contains names only. Gemini receives the submitted conversation and, when selected by the user, the bound Company Context returned by the registered read-only tool. Do not send information that should not be processed by Google.

Mocked tests cover Gemini streaming, tool-call round trips, request failures, and deterministic-fake behavior. Live Gemini connectivity is verified separately with a generic prompt; it does not certify SQL Server compatibility or every production deployment setting.
