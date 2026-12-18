# Research Architecture

## Scope

The Research Center creates private research jobs from approved company profiles, competitors, website sources, geographic scope and focus areas. Its four editable templates cover competitor comparisons, buyer research, pricing and content strategy. Templates set an objective and available focus areas. Users choose their own sources and confirm the plan before execution.

The history cards filter jobs by status. Search matches the objective, current agent or provider. The discovery notice reports the configured provider mode. Review individual results for simulation labels and evidence.

The standalone Agents page provides a direct run for a supported independent agent. Direct runs use the normal owner and scope checks and open in Research Details after dispatch.

## Components

- `backend/app/api/v1/research.py`: owner-authorized job, iteration, approval and control routes
- `backend/app/modules/research/service.py`: scope validation and durable plan/job persistence
- `backend/app/modules/research/planner.py`: structured plan selection
- `backend/app/modules/research/registry.py`: registered agent definitions and availability
- `backend/app/modules/research/agents.py`: evidence-bound agent implementations
- `backend/app/modules/research/graph.py`: graph scheduling and task dependencies
- `backend/app/modules/research/checkpoint.py`: separate LangGraph checkpoint storage
- `backend/app/modules/research/findings.py`: finding normalization and evidence association
- `frontend/src/app/features/research/`: Research Center and Details
- `frontend/src/app/features/agents/`: independent agent catalog and run form

## Registered agents

| Agent | Independent run | Current behavior |
|---|---:|---|
| Reader | Yes | Deterministic extraction from selected context, competitor or cached approved content |
| Crawler | Yes | Fetches only explicitly approved public website sources through the configured website adapter |
| Discover | Yes | Live Exa discovery when configured; otherwise mock/simulated discovery |
| Instagram | Conditional | Reads an authorized application-wide Instagram account |
| Social Post Analyst | Conditional | Collects approved Instagram posts first, then reports sample statistics and source-backed content insights |
| Synthesizer | No | Combines upstream findings and requires dependent tasks |

Standalone Discover accepts inline company name, website, products and India geography. It does not silently create a permanent Company Context. Candidate matches remain suggestions until evidence is reviewed.

### Instagram post research

From **Agents → Instagram** or **Agents → Social Post Analyst**, select your Company Context and choose **Our company account** or **Competitor account**. Enter a public professional username for competitors. Fetch the posts, review the saved profile, and confirm or change suggested post types. Filter by type and select a group or individual posts. The analysis run uses that exact saved selection and links back to the collection.

In **Research Center**, enter the username or choose **Social media strategy** or **Content patterns** to include Instagram in a broader workflow.

Use the objective to name the buyer, the question you want answered, and the decision you plan to make. For example:

> Review this account’s recent posts for messages aimed at small foundry owners and production managers. Identify recurring hooks, formats, product demos, proof points and calls to action. Compare visible likes and comments where both are reported. Cite the relevant posts and propose two BWays content tests, each with a metric we can track on our own account.

The analyst uses up to 12 recent posts and links findings to posts collected in the same research run. The report separates what captions show, why it may matter to a named or inferred buyer, and what remains uncertain. A recurring pattern needs checked quotes from at least two posts. Content tests link back to an insight and specify a control, variant, things to keep constant, one metric, and a comparison rule.

A configured language model receives the selected captions and metadata for qualitative analysis. Sample coverage and visible engagement remain available without it. The report summarizes likes and comments only within groups of at least two posts of the same format and publication week where both counters were available. It cannot measure conversion rates, infer unseen visuals, or establish why a post performed well.

## Execution flow

```text
approved request
  -> validate owner and scope
  -> create job and iteration
  -> create a registered plan
  -> dispatch ready tasks
  -> run independent tasks
  -> gate dependent synthesis
  -> persist findings and events
  -> user review / reanalysis
```

Ready independent tasks may execute concurrently. Dependent tasks wait for predecessors. Approval and control operations are persisted. Retry preserves attempt history without duplicating completed task records. Stop is cooperative and may wait for a bounded adapter call to finish.

## Scope and evidence

Plans are validated against:

- User ownership
- Existing or inline approved Company Context scope
- Selected competitor IDs
- Selected approved source IDs
- Geographic tier and location
- Research focus
- Registered agent availability

Agent findings carry source references and evidence excerpts. Evidence is rechecked against the owning job scope before it is persisted or returned. Source confidence is not substituted for evidence quality.

## Persistence

Jobs, iterations, tasks, agent runs, findings, approvals and tool executions are application records. LangGraph stores graph state separately through `RESEARCH_CHECKPOINT_URL`.

When LangGraph or its serializer cannot load in background mode, the local runner executes the same registered tasks sequentially. It uses committed task rows to resume work and writes progress snapshots to the existing research checkpoint table. Execution events identify the runner. A local iteration stays on that runner when resumed after an approval or pause. Celery requires the LangGraph dependencies. Neither runner changes discovery provider configuration or grants access to additional sources.

The implemented checkpoint adapter is SQLite. In-memory checkpoints are rejected in production. The checkpoint file and application database are separate files/resources and must be included in operational backup planning.

FastAPI background tasks are the default. Celery/Redis is available as an optional dispatch mode but is not a source of truth for job or checkpoint state.

## Provider boundary

- Reader and Synthesizer implementations are deterministic in the current repository.
- Crawler uses Firecrawl or the safe HTTP adapter for an approved source.
- Discover uses Exa only when explicitly configured; otherwise discovery is visibly labeled mock/simulated.
- Gemini may create plans, but generated planning is subject to strict schema and scope validation.
- Instagram access is read-only and only available after integration test/default selection.

No external provider response is considered verified merely because an HTTP adapter is implemented.
