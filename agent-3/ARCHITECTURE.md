# YouTube Agent 3.0 — Architecture

## Design goals

- Multi-channel and provider-neutral.
- Human-supervised autonomy, not an opaque autopilot.
- Reproducible workflows with durable state.
- Evidence and provenance attached to editorial claims.
- Cost, quota and permission controls before execution.
- Modular enough to run locally or as a hosted MCP service.

## High-level architecture

```mermaid
flowchart TD
  U[Creator / Operator] --> UI[ChatGPT app, CLI or Web UI]
  UI --> MCP[MCP Gateway]
  MCP --> ORCH[Agent Orchestrator]
  ORCH --> POLICY[Policy and Approval Engine]
  ORCH --> PLAN[Planner and Job Queue]
  PLAN --> RESEARCH[Research and Topic Intelligence]
  PLAN --> EDIT[Editorial and Script Studio]
  PLAN --> MEDIA[Media Production Pipeline]
  PLAN --> PUBLISH[Publishing Operations]
  PLAN --> ANALYTICS[Analytics and Experiments]
  RESEARCH --> STORE[(State, Sources and Audit Store)]
  EDIT --> STORE
  MEDIA --> STORE
  PUBLISH --> STORE
  ANALYTICS --> STORE
  POLICY --> STORE
  RESEARCH --> PROVIDERS[External Provider Adapters]
  MEDIA --> PROVIDERS
  PUBLISH --> YT[YouTube APIs]
  ANALYTICS --> YTA[YouTube Analytics API]
```

## Layers

### 1. Experience layer
ChatGPT app via MCP, command-line interface and (later) web dashboard. The UI presents plans, approvals, run status, artefacts and audit history. The agent must work without relying on a single chat transcript as its database.

### 2. MCP gateway
A narrow, typed tool surface. Tools should be task-oriented (for example `research_topics`, `draft_video`, `prepare_upload`, `request_publish_approval`) rather than exposing unrestricted shell or arbitrary HTTP access. Use MCP over Streamable HTTP for hosted deployments and stdio for local development where supported.

### 3. Orchestrator
Turns a goal into a dependency graph of jobs. Each job has:
- stable ID and idempotency key;
- channel and project scope;
- input and output schemas;
- provider and model selection;
- expected cost/quota;
- deadline and retry policy;
- approval requirements;
- provenance and audit events.

### 4. Policy and approval engine
Evaluates permissions before every external side effect. Approval is scoped to the exact action, channel, asset, destination, price and time window. A prior approval must not silently authorise materially different actions.

### 5. Specialist services
- **Research:** topic discovery, source retrieval, competitor/outlier analysis and claim ledger.
- **Editorial:** brief, thesis, script, chapter structure, fact-check and SEO.
- **Media:** narration, image/video generation, editing, captions and thumbnail variants.
- **Publishing:** upload metadata, privacy state, scheduling, captions and publish operation.
- **Analytics:** channel/video metrics, retention analysis and controlled experiments.

### 6. Provider adapters
Each adapter implements a documented interface and maps provider-specific APIs into stable internal models. Provider outages must not corrupt project state. Provider choice and model version are recorded for reproducibility.

### 7. Persistence and observability
Use PostgreSQL for production state, object storage for media, and a durable queue for jobs. Store source records, script versions, approvals, costs, API responses (redacted), retries and publish IDs. Provide structured logs, metrics and tracing.

## Core data entities

- **Channel:** owner, platform ID, locale, niche, permissions and preferences.
- **Project:** one video or series episode, with brief, evidence, script and assets.
- **Source:** URL, publisher, author, publication date, retrieval date, excerpts/notes and reliability assessment.
- **Claim:** statement, supporting sources, confidence, counter-evidence and review status.
- **Asset:** media type, provider, model, prompt, licence/provenance and storage location.
- **Job:** task state, dependencies, retries, cost and output references.
- **Approval:** exact action, scope, expiry, approver and decision.
- **Publication:** YouTube video ID, metadata, privacy status and timestamps.
- **MetricSnapshot:** metric values, period, source and collection time.
- **Experiment:** hypothesis, variants, start/end, success metric and result.

## Video lifecycle

`IDEA → RESEARCH → BRIEF → SCRIPT → FACT_CHECK → MEDIA_PLAN → ASSETS → EDIT → QA → APPROVAL → UPLOAD → PUBLISH → MEASURE → LEARN`

Each transition is explicit and persisted. A failed job can resume from its last successful checkpoint. An edited script invalidates dependent narration and edit jobs, but does not erase previous versions.

## Failure handling

- Retry transient provider errors with bounded exponential backoff.
- Do not retry non-idempotent publish actions blindly; reconcile against YouTube first.
- Quarantine malformed or policy-violating outputs.
- Pause a workflow when spend, quota or permissions exceed configured limits.
- Escalate missing evidence, uncertain rights, copyright flags and unexpected public actions.
- Never represent a queued or failed task as completed.

## Security

OAuth tokens are encrypted at rest and scoped to the minimum required API permissions. Use per-user/per-channel isolation, tenant-aware authorisation, secret redaction, audit trails and deletion/export controls. Do not request or store YouTube passwords.
