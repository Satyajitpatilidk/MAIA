# Optional Reddit research in MISA

## Product behavior

Research Center offers **Reddit discussions** alongside the current source controls. Every new request defaults to **Do not search Reddit**. Select an owned Company Context and an eligible method, enter a phrase, a subreddit or both, and review the plan. The search inputs are saved in private job history. Avoid entering sensitive data. Changing company clears the Reddit controls.

- **Reddit only** creates one direct collection task. It bypasses chat planning, social analysis, discovery and synthesis. Other explicit source selections must first be cleared.
- **Mixed research** appends one independent preview task to the existing plan. Other agents and the synthesizer use their existing inputs. They never receive the preview. A skipped or failed Reddit task can make the overall run partial while other work completes.
- An existing job retains its scope on reanalysis. To change providers or omit Reddit, create a new plan.
- **Native** requests one page of up to ten new or matching posts. A user can expand a returned post to request a partial thread of up to thirty comments across four levels. Parent IDs identify replies. No global comment keyword search, full archive, or full thread is promised.
- **Exa** reuses indexed search for up to ten post cards. Index coverage and dates vary. No native metrics or thread expansion are inferred. Provider credits may apply. Neither method falls back to the other.

## Deployment controls

Keep live collection disabled until the applicable agreement authorizes the provider, commercial purpose, temporary processing, customer display and deletion approach. Verify the actual OAuth grant, read entitlements and quota with Reddit. An existing opportunity token or Exa subscription does not switch on research. No app registration or live permission check occurs when the options page loads.

| Setting | Purpose |
| --- | --- |
| RESEARCH_REDDIT_ENABLED | Global opt-in. The existing Super Admin agent switch can still disable collection. |
| RESEARCH_REDDIT_NATIVE_AUTHORIZED | Operator confirmation of written rights for native search, selected threads and transient previews. |
| RESEARCH_REDDIT_EXA_AUTHORIZED | Separate confirmation of rights for indexed Reddit previews. Requires the existing Exa discovery provider and key. |
| RESEARCH_REDDIT_CLIENT_ID and RESEARCH_REDDIT_CLIENT_SECRET | Confidential application credentials for approved client credentials OAuth. Supply through protected backend configuration. |
| OPPORTUNITY_REDDIT_AGENT | Existing descriptive Reddit User-Agent used by native requests. |
| RESEARCH_REDDIT_QPM | Local per-method sliding-minute budget shared by research workers and API processes. Zero disables. Include token and retry traffic. Reserve headroom for other applications using the same provider. |
| RESEARCH_REDDIT_VOLATILE_URL | Shared Redis connection for encrypted temporary handoff and coordination. Use an isolated memory-only deployment with no backups. |

Use the same approved configuration and application signing secret on workers and API instances. Restart both after deployment changes. Never expose configuration values through Angular. Redis must allow the application to verify RDB and AOF are disabled, confirm primary role and no replicas, run atomic Lua operations and acquire short-lived locks. Use protected transport, appropriate access controls and a no-eviction policy. Keep the cache outside backups, snapshots, telemetry and the broker's persistence paths. The application cannot verify infrastructure-level backups, swap, traffic capture or provider-side logging. Disable HTTP query and body capture for provider calls.

## Execution and data boundaries

The research options endpoint reports configuration and entitlement checks. Runtime authentication, throttling and delivery failures are reported at task time. The task uses the regular research job, iteration, approval, dispatch and retry mechanisms. Celery receives only job, owner, iteration and dispatch identifiers. Provider choice comes from the selected job and task source reference. Workers recheck ownership, permissions, stop requests and provider eligibility. Collection uses the existing Opportunity Intelligence read connector and preview service. It never calls outreach.

The worker emits a fixed coverage description and no findings. An encrypted sample is keyed by owner, company, job and iteration. The 180-second lifetime begins at collection and reads never extend it. The shared OAuth token has its own provider-directed expiry with an early renewal margin. Tokens and samples use separate encryption contexts. No returned post bodies, author identities, permalinks or thread records are written into SQL Server, research task results, agent logs, checkpoints, reports, exports or vector stores by this workflow.

The owner-scoped endpoints under `/api/v1/research/jobs/{job_id}/iterations/{iteration_id}/reddit` support preview retrieval by POST, an optional selected post in the request body, and sample removal by DELETE. Responses tell the browser not to cache content. Thread results stay in the requesting view. The UI drops data on expiry or component teardown. Clear preview deletes the iteration sample and signals other open same-origin tabs. Inaccessible posts detected while opening a thread invalidate the sample. There is no automated upstream removal feed, cross-device purge service or continuous refresh. Independent samples expire separately. If the license requires stronger removal guarantees, keep the provider disabled until those controls exist.

Research AI, embeddings, durable content, quotations in findings and export are excluded. They have no enable switch in this version. Adding them requires separate authorization and downstream lifecycle work. Existing Explore Leads configuration and bookmarked links are independent.

## Verification and rollout

Run the backend suite from `backend` with `venv/Scripts/python.exe -m pytest -q -rs`. Run `npm.cmd test -- --watch=false` and `npm.cmd run build -- --configuration production` from `frontend`. The Reddit suite uses mocked HTTP and cache operations. It exercises real FastAPI job handling and graph execution, with a simulated Celery broker delivery. Before authorized production use, validate Redis ACLs and limits, worker-to-API handoff, actual provider field availability, permission revocation and removal behavior in a controlled deployment.

Official references include the [external access FAQ](https://developers.reddit.com/docs/guides/faq), [Reddit API overview](https://developers.reddit.com/docs/capabilities/server/reddit-api), [Data API Wiki](https://support.reddithelp.com/hc/en-us/articles/16160319875092-Reddit-Data-API-Wiki), [endpoint reference](https://www.reddit.com/dev/api/) and [Responsible Builder Policy](https://support.reddithelp.com/hc/en-us/articles/42728983564564-Responsible-Builder-Policy).
