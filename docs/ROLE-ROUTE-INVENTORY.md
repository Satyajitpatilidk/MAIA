# Role route inventory

The operation column identifies the handler and action. Private operations require an active session and the applicable feature permissions. SA, A and U may use their own business data. An explicit scoped read requires a live independent approval. A may only inspect U records. The absence of a grant check on a private route leaves it owner-only. Reads never imply permission to mutate or export. Platform configuration and unredacted audit events are sensitive.

| Method and path | Operation | Boundary |
|---|---|---|
| `GET /api/health` | health | Public liveness only |
| `GET /api/metrics` | metrics | SA or A with monitoring read, aggregate or restricted job metadata |
| `GET /api/v1/accounts` | list_accounts | SA or directory read for A targeting U |
| `POST /api/v1/accounts` | create_account | SA for A/U or delegated create for U. Separate issue permission |
| `GET /api/v1/accounts/security` | directory | SA or A with directory or detailed read. A targets U only |
| `GET /api/v1/accounts/security-events` | activity | Own or SA or A with security activity for U. Redacted for non-SA |
| `GET /api/v1/accounts/security-permissions` | permissions | Own effective capabilities only |
| `GET /api/v1/accounts/{account_id}` | get_account | Own or explicit account read grant |
| `POST /api/v1/accounts/{account_id}/credentials/regenerate` | reset_password | SA for A/U or delegated issue for first setup or reset for U |
| `POST /api/v1/accounts/{account_id}/password-reset` | reset_password | SA for A/U or delegated issue for first setup or reset for U |
| `PATCH /api/v1/accounts/{account_id}/status` | update_account_status | SA for A/U or delegated suspend/reactivate for U. Offboard SA only |
| `GET /api/v1/accounts/{account_id}/status-history` | account_status_history | SA or directory read for A targeting U |
| `POST /api/v1/accounts/{uid}/credential-pdf` | download | SA or delegated PDF for U. Issuer only, fresh credential |
| `GET /api/v1/accounts/{uid}/sessions` | sessions | Own or SA or delegated security read for U |
| `POST /api/v1/accounts/{uid}/sessions/revoke` | end | Own or SA for A/U or delegated revoke_sessions for U |
| `GET /api/v1/admin/access-grants` | grants | SA only, privileged platform data. Role changes limited to A/U |
| `POST /api/v1/admin/access-grants` | create_access_grant | SA only, privileged platform data. Role changes limited to A/U |
| `DELETE /api/v1/admin/access-grants/{grant_id}` | revoke_access_grant | SA only, privileged platform data. Role changes limited to A/U |
| `GET /api/v1/admin/active-jobs` | jobs | SA or A with monitoring read, aggregate or restricted job metadata |
| `POST /api/v1/admin/active-jobs/{job_id}/stop` | stop | SA or A with monitoring read and delegated stop for U, audited |
| `GET /api/v1/admin/agent-configurations` | list_agent_configurations | SA only, privileged platform data. Role changes limited to A/U |
| `POST /api/v1/admin/agents/{agent_name}/configuration` | create_agent_configuration | SA only, privileged platform data. Role changes limited to A/U |
| `GET /api/v1/admin/audit-logs` | search_audit_logs | SA or A with admin.audit.read, operational allowlist for A |
| `GET /api/v1/admin/audit-logs/{event_id}` | get_audit_log | SA or A with admin.audit.read, operational allowlist for A |
| `GET /api/v1/admin/database/schema` | get_database_schema | SA only, privileged platform data. Role changes limited to A/U |
| `GET /api/v1/admin/feature-permissions` | list_feature_permissions | SA only, privileged platform data. Role changes limited to A/U |
| `PUT /api/v1/admin/feature-permissions` | set_feature_permission | SA only, privileged platform data. Role changes limited to A/U |
| `GET /api/v1/admin/integrations` | list_integration_connections | SA only, privileged platform data. Role changes limited to A/U |
| `POST /api/v1/admin/integrations` | create_integration_connection | SA only, privileged platform data. Role changes limited to A/U |
| `POST /api/v1/admin/integrations/instagram/facebook-login/start` | start_instagram_facebook_login | SA only, privileged platform data. Role changes limited to A/U |
| `GET /api/v1/admin/integrations/instagram/graph-token` | get_instagram_graph_token_status | SA only, privileged platform data. Role changes limited to A/U |
| `POST /api/v1/admin/integrations/instagram/graph-token/test` | test_instagram_graph_token | SA only, privileged platform data. Role changes limited to A/U |
| `PATCH /api/v1/admin/integrations/{connection_id}` | update_integration_connection | SA only, privileged platform data. Role changes limited to A/U |
| `PUT /api/v1/admin/integrations/{connection_id}/credential` | set_integration_credential | SA only, privileged platform data. Role changes limited to A/U |
| `POST /api/v1/admin/integrations/{connection_id}/default` | set_default_integration | SA only, privileged platform data. Role changes limited to A/U |
| `PATCH /api/v1/admin/integrations/{connection_id}/enabled` | set_integration_enabled | SA only, privileged platform data. Role changes limited to A/U |
| `POST /api/v1/admin/integrations/{connection_id}/test` | test_integration_connection | SA only, privileged platform data. Role changes limited to A/U |
| `GET /api/v1/admin/integrations/{connection_id}/tests` | get_integration_test_history | SA only, privileged platform data. Role changes limited to A/U |
| `GET /api/v1/admin/keys` | inventory | SA only, privileged platform data. Role changes limited to A/U |
| `POST /api/v1/admin/keys/{key}` | change | SA only, privileged platform data. Role changes limited to A/U |
| `GET /api/v1/admin/monitoring` | get_admin_monitoring | SA or A with monitoring read, aggregate or restricted job metadata |
| `GET /api/v1/admin/monitoring/storage` | get_storage_monitoring | SA or A with monitoring read, aggregate or restricted job metadata |
| `GET /api/v1/admin/permissions` | get_permission_defaults | SA only, privileged platform data. Role changes limited to A/U |
| `PUT /api/v1/admin/policy` | policy | SA only, privileged platform data. Role changes limited to A/U |
| `GET /api/v1/admin/policy/history` | policy_history | SA only, privileged platform data. Role changes limited to A/U |
| `POST /api/v1/admin/policy/preview` | preview_policy | SA only, privileged platform data. Role changes limited to A/U |
| `GET /api/v1/admin/providers` | list_provider_connections | SA only, privileged platform data. Role changes limited to A/U |
| `POST /api/v1/admin/providers` | create_provider_connection | SA only, privileged platform data. Role changes limited to A/U |
| `PATCH /api/v1/admin/providers/{connection_id}` | update_provider_connection | SA only, privileged platform data. Role changes limited to A/U |
| `PUT /api/v1/admin/providers/{connection_id}/credential` | set_provider_credential | SA only, privileged platform data. Role changes limited to A/U |
| `POST /api/v1/admin/providers/{connection_id}/default` | set_default_provider | SA only, privileged platform data. Role changes limited to A/U |
| `PATCH /api/v1/admin/providers/{connection_id}/enabled` | set_provider_enabled | SA only, privileged platform data. Role changes limited to A/U |
| `POST /api/v1/admin/providers/{connection_id}/test` | test_provider_connection | SA only, privileged platform data. Role changes limited to A/U |
| `GET /api/v1/admin/providers/{connection_id}/tests` | get_provider_test_history | SA only, privileged platform data. Role changes limited to A/U |
| `GET /api/v1/admin/providers/{connection_id}/usage` | get_provider_usage | SA only, privileged platform data. Role changes limited to A/U |
| `POST /api/v1/admin/users/{uid}/role` | change_role | SA only, privileged platform data. Role changes limited to A/U |
| `GET /api/v1/admin/users/{user_id}/permissions` | get_user_permission_overrides | SA only, privileged platform data. Role changes limited to A/U |
| `PUT /api/v1/admin/users/{user_id}/permissions` | set_user_permission_override | SA only, privileged platform data. Role changes limited to A/U |
| `POST /api/v1/auth/change-password` | change | Authenticated self only |
| `POST /api/v1/auth/login` | login | Public credential exchange |
| `POST /api/v1/auth/logout` | logout | Authenticated self only |
| `GET /api/v1/auth/me` | current_account | Authenticated self only |
| `POST /api/v1/auth/password-setup` | setup | Single-use setup session required |
| `POST /api/v1/auth/reauthenticate` | reauthenticate | Authenticated self only |
| `GET /api/v1/brand-analysis/{jid}` | progress | brand_profiles / brand_ideas private, own |
| `POST /api/v1/brand-analysis/{jid}/cancel` | cancel | brand_profiles / brand_ideas private, own, requires brand_profiles:analysis.cancel |
| `GET /api/v1/brand-analysis/{jid}/evidence` | inventory | brand_profiles / brand_ideas private, own |
| `POST /api/v1/brand-analysis/{jid}/retry` | retry | brand_profiles / brand_ideas private, own, requires brand_profiles:analysis.retry |
| `GET /api/v1/brand-idea-sets/{rid}` | show | brand_profiles / brand_ideas private, own or brand_idea:read grant |
| `GET /api/v1/brand-idea-sets/{rid}/export` | export | brand_profiles / brand_ideas private, own |
| `POST /api/v1/brand-ideas/{iid}/copy` | copy | brand_profiles / brand_ideas private, own, requires brand_ideas:idea.copy |
| `POST /api/v1/brand-ideas/{iid}/feedback` | feedback | brand_profiles / brand_ideas private, own, requires brand_ideas:idea.feedback |
| `POST /api/v1/brand-ideas/{iid}/score` | rescore | brand_profiles / brand_ideas private, own, requires brand_ideas:idea.rescore |
| `GET /api/v1/brand-profiles/{pid}` | details | brand_profiles / brand_ideas private, own or brand_profile:read grant |
| `GET /api/v1/brand-profiles/{pid}/analysis` | history | brand_profiles / brand_ideas private, own |
| `POST /api/v1/brand-profiles/{pid}/analysis` | analyze | brand_profiles / brand_ideas private, own |
| `POST /api/v1/brand-profiles/{pid}/default` | default | brand_profiles / brand_ideas private, own, requires brand_profiles:guide.default |
| `GET /api/v1/brand-profiles/{pid}/idea-sets` | runs | brand_profiles / brand_ideas private, own |
| `POST /api/v1/brand-profiles/{pid}/idea-sets` | generate | brand_profiles / brand_ideas private, own, brand_ideas:generation action checks |
| `POST /api/v1/brand-profiles/{pid}/import` | edit | brand_profiles / brand_ideas private, own, requires brand_profiles:guide.edit |
| `POST /api/v1/brand-profiles/{pid}/manage` | change_guide | brand_profiles / brand_ideas private, own, brand_profiles:guide action checks |
| `GET /api/v1/brand-profiles/{pid}/sources` | sources | brand_profiles / brand_ideas private, own |
| `POST /api/v1/brand-profiles/{pid}/sources` | files | brand_profiles / brand_ideas private, own, requires brand_profiles:source.upload |
| `POST /api/v1/brand-profiles/{pid}/sources/text` | paste | brand_profiles / brand_ideas private, own, requires brand_profiles:source.paste |
| `DELETE /api/v1/brand-profiles/{pid}/sources/{sid}` | remove | brand_profiles / brand_ideas private, own, requires brand_profiles:source.delete |
| `GET /api/v1/brand-profiles/{pid}/versions` | versions | brand_profiles / brand_ideas private, own or brand_profile:read grant |
| `POST /api/v1/brand-profiles/{pid}/versions` | edit | brand_profiles / brand_ideas private, own, requires brand_profiles:guide.edit |
| `GET /api/v1/brand-profiles/{pid}/versions/{vid}` | read | brand_profiles / brand_ideas private, own or brand_profile:read grant |
| `POST /api/v1/brand-profiles/{pid}/versions/{vid}/approve` | approve | brand_profiles / brand_ideas private, own |
| `GET /api/v1/brand-profiles/{pid}/versions/{vid}/download` | download | Owner only, feature read and files.read + files.download, requires brand_profiles:guide.download |
| `GET /api/v1/chat/citations/{citation_id}` | get_citation | chat private, own, requires chat:citation.view |
| `GET /api/v1/chat/contexts` | list_chat_contexts | chat private, own |
| `GET /api/v1/chat/conversations` | list_conversations | chat private, own |
| `POST /api/v1/chat/conversations` | create_conversation | chat private, own |
| `PATCH /api/v1/chat/conversations/{conversation_id}` | rename_conversation | chat private, own, requires chat:conversation.rename |
| `GET /api/v1/chat/conversations/{conversation_id}/messages` | list_messages | chat private, own |
| `POST /api/v1/chat/conversations/{conversation_id}/messages/stream` | send_message | chat private, own |
| `GET /api/v1/chat/conversations/{conversation_id}/tool-executions` | list_tool_executions | chat private, own, requires chat:tools.view |
| `POST /api/v1/chat/messages/{message_id}/cancel` | cancel_message | chat private, own |
| `POST /api/v1/chat/messages/{message_id}/retry/stream` | retry_message | chat private, own |
| `GET /api/v1/chat/provider/status` | provider_status | chat private, own |
| `GET /api/v1/companies/{company}/brand-profiles` | listing | brand_profiles / brand_ideas private, own |
| `POST /api/v1/companies/{company}/brand-profiles` | create | brand_profiles / brand_ideas private, own, requires brand_profiles:guide.create |
| `GET /api/v1/companies/{company}/our-posts` | listing | company_context / brand_profiles private, own |
| `POST /api/v1/companies/{company}/our-posts` | create | company_context / brand_profiles private, own, requires brand_profiles:post.create |
| `GET /api/v1/companies/{company}/our-posts/connections` | connections | company_context / brand_profiles private, own |
| `POST /api/v1/companies/{company}/our-posts/connections/{key}/{action}` | sync | company_context / brand_profiles private, own, brand_profiles:social action checks |
| `POST /api/v1/companies/{company}/our-posts/extract` | extract | company_context / brand_profiles private, own, requires brand_profiles:post.extract |
| `POST /api/v1/companies/{company}/our-posts/import` | apply_batch | company_context / brand_profiles private, own, requires brand_profiles:post.import |
| `GET /api/v1/companies/{company}/our-posts/imports` | imports | company_context / brand_profiles private, own |
| `POST /api/v1/companies/{company}/our-posts/imports/{batch}/reverse` | reverse | company_context / brand_profiles private, own, requires brand_profiles:post.reverse |
| `GET /api/v1/companies/{company}/our-posts/media/{aid}` | download | company_context / brand_profiles private, own, requires brand_profiles:post.download |
| `POST /api/v1/companies/{company}/our-posts/preview` | preview | company_context / brand_profiles private, own |
| `POST /api/v1/companies/{company}/our-posts/research` | research | company_context / brand_profiles private, own, requires brand_profiles:post.research |
| `GET /api/v1/companies/{company}/our-posts/samples` | samples | company_context / brand_profiles private, own |
| `GET /api/v1/companies/{company}/our-posts/styles` | style_versions | company_context / brand_profiles private, own |
| `PUT /api/v1/companies/{company}/our-posts/{pid}` | edit | company_context / brand_profiles private, own, requires brand_profiles:post.edit |
| `POST /api/v1/companies/{company}/our-posts/{pid}/archive` | archive | company_context / brand_profiles private, own, requires brand_profiles:post.archive |
| `GET /api/v1/companies/{company}/our-posts/{pid}/history` | revisions | company_context / brand_profiles private, own |
| `POST /api/v1/companies/{company}/our-posts/{pid}/media` | attach | company_context / brand_profiles private, own, requires brand_profiles:post.upload |
| `POST /api/v1/companies/{company}/our-posts/{pid}/snapshots` | observe | company_context / brand_profiles private, own, requires brand_profiles:post.metrics |
| `POST /api/v1/companies/{company}/style-questionnaire` | questionnaire | brand_profiles / brand_ideas private, own, requires brand_profiles:guide.questionnaire |
| `GET /api/v1/company-contexts` | list_company_contexts | company_context private, own or category-wide grant |
| `POST /api/v1/company-contexts` | create_company_context | company_context private, own |
| `GET /api/v1/company-contexts/{context_id}` | get_company_context | company_context private, own or company_context:read on parent |
| `PATCH /api/v1/company-contexts/{context_id}` | update_company_context | company_context private, own |
| `GET /api/v1/company-contexts/{context_id}/audience-segments` | list_audiences | company_context private, own or company_context:read on parent, requires company_context:audience.list |
| `POST /api/v1/company-contexts/{context_id}/audience-segments` | create_audience | company_context private, own |
| `DELETE /api/v1/company-contexts/{context_id}/audience-segments/{segment_id}` | delete_audience | company_context private, own |
| `PATCH /api/v1/company-contexts/{context_id}/audience-segments/{segment_id}` | update_audience | company_context private, own |
| `GET /api/v1/company-contexts/{context_id}/documents` | list_company_documents | company_context private, own or company_context:read on parent, requires company_context:document.list |
| `POST /api/v1/company-contexts/{context_id}/documents` | upload_company_document | company_context private, own |
| `GET /api/v1/company-contexts/{context_id}/locations` | list_locations | company_context private, own or company_context:read on parent, requires company_context:location.list |
| `POST /api/v1/company-contexts/{context_id}/locations` | create_location | company_context private, own |
| `DELETE /api/v1/company-contexts/{context_id}/locations/{location_id}` | delete_location | company_context private, own |
| `PATCH /api/v1/company-contexts/{context_id}/locations/{location_id}` | update_location | company_context private, own |
| `GET /api/v1/company-contexts/{context_id}/markets` | list_markets | company_context private, own or company_context:read on parent, requires company_context:market.list |
| `POST /api/v1/company-contexts/{context_id}/markets` | create_market | company_context private, own |
| `DELETE /api/v1/company-contexts/{context_id}/markets/{market_id}` | delete_market | company_context private, own |
| `PATCH /api/v1/company-contexts/{context_id}/markets/{market_id}` | update_market | company_context private, own |
| `GET /api/v1/company-contexts/{context_id}/offerings` | list_offerings | company_context private, own or company_context:read on parent, requires company_context:offering.list |
| `POST /api/v1/company-contexts/{context_id}/offerings` | create_offering | company_context private, own |
| `DELETE /api/v1/company-contexts/{context_id}/offerings/{offering_id}` | delete_offering | company_context private, own |
| `PATCH /api/v1/company-contexts/{context_id}/offerings/{offering_id}` | update_offering | company_context private, own |
| `GET /api/v1/company-contexts/{context_id}/overview` | company_context_overview | company_context private, own or company_context:read on parent |
| `GET /api/v1/company-contexts/{context_id}/reader-suggestions` | list_reader_suggestions | company_context private, own or company_context:read on parent, requires company_context:suggestion.list |
| `POST /api/v1/company-contexts/{context_id}/reader-suggestions/bulk-decision` | decide_reader_suggestions_bulk | company_context private, own, requires company_context:suggestion.bulk_review |
| `POST /api/v1/company-contexts/{context_id}/reader-suggestions/bulk-preview` | preview_bulk_decision | company_context private, own |
| `POST /api/v1/company-contexts/{context_id}/restore` | restore_context_revision | company_context private, own |
| `GET /api/v1/company-contexts/{context_id}/revisions` | list_context_revisions | company_context private, own or company_context:read on parent, requires company_context:revision.list |
| `GET /api/v1/company-contexts/{context_id}/revisions/compare` | compare_context_revisions | company_context private, own or company_context:read on parent, requires company_context:revision.compare |
| `GET /api/v1/company-contexts/{context_id}/revisions/{revision_number}` | get_context_revision | company_context private, own or company_context:read on parent, requires company_context:revision.view |
| `GET /api/v1/company-contexts/{context_id}/sources` | list_website_sources | company_context private, own or company_context:read on parent, requires company_context:source.list |
| `POST /api/v1/company-contexts/{context_id}/sources` | add_website_source | company_context private, own |
| `GET /api/v1/company-contexts/{context_id}/website-intelligence` | overview | company-contexts own workspace, approved targets for collection |
| `POST /api/v1/company-contexts/{context_id}/website-intelligence/apply/{report_id}/{index}` | apply_quote | company-contexts own workspace, approved targets for collection, requires company_context:website.apply |
| `POST /api/v1/company-contexts/{context_id}/website-intelligence/batches` | start | company-contexts own workspace, approved targets for collection, requires company_context:website.collect |
| `POST /api/v1/company-contexts/{context_id}/website-intelligence/compare` | compare | company-contexts own workspace, approved targets for collection, requires company_context:website.compare |
| `GET /api/v1/company-contexts/{context_id}/website-intelligence/comparison-options` | options | company-contexts own workspace, approved targets for collection |
| `GET /api/v1/company-contexts/{context_id}/website-intelligence/posts` | post_sources | company-contexts own workspace, approved targets for collection |
| `POST /api/v1/company-contexts/{context_id}/website-intelligence/posts` | recommend_posts | company-contexts own workspace, approved targets for collection, requires company_context:recommendations.generate |
| `POST /api/v1/company-contexts/{context_id}/website-intelligence/posts/{run_id}/items/{index}/copy` | copy_post | company-contexts own workspace, approved targets for collection, requires company_context:recommendations.copy |
| `POST /api/v1/company-contexts/{context_id}/website-intelligence/posts/{run_id}/items/{index}/feedback` | post_feedback | company-contexts own workspace, approved targets for collection, requires company_context:recommendations.feedback |
| `POST /api/v1/company-contexts/{context_id}/website-intelligence/research` | research | company-contexts own workspace, approved targets for collection, requires company_context:website.research |
| `POST /api/v1/company-contexts/{context_id}/website-intelligence/review/{report_id}/{index}/{decision}` | review | company-contexts own workspace, approved targets for collection, requires company_context:website.review |
| `POST /api/v1/company-contexts/{context_id}/website-intelligence/schedule` | schedule | company-contexts own workspace, approved targets for collection, requires company_context:website.schedule |
| `GET /api/v1/company-contexts/{context_id}/website-intelligence/versions/{version}` | version_content | company-contexts own workspace, approved targets for collection, requires company_context:website.version |
| `GET /api/v1/competitor-discovery-sessions` | list_discovery_sessions | competitors private, own |
| `POST /api/v1/competitor-discovery-sessions` | create_discovery_session | competitors private, own, requires competitors:discovery.create |
| `GET /api/v1/competitor-discovery-sessions/{session_id}` | get_discovery_session | competitors private, own |
| `POST /api/v1/competitor-discovery-sessions/{session_id}/bulk-decision` | apply_bulk_candidate_decision | competitors private, own, requires competitors:candidate.bulk_review |
| `POST /api/v1/competitor-discovery-sessions/{session_id}/bulk-preview` | preview_bulk_candidate_decision | competitors private, own |
| `POST /api/v1/competitor-discovery-sessions/{session_id}/focus-decision` | decide_suggested_focus_area | competitors private, own, requires competitors:discovery.focus |
| `POST /api/v1/competitor-discovery-sessions/{session_id}/run` | run_discovery_session | competitors private, own, requires competitors:discovery.run |
| `GET /api/v1/competitor-discovery/available-sources` | discovery_available_sources | competitors private, own |
| `GET /api/v1/competitor-discovery/providers/status` | discovery_provider_status | competitors private, own |
| `GET /api/v1/competitors` | list_competitors | competitors private, own |
| `POST /api/v1/competitors` | create_competitor | competitors private, own |
| `GET /api/v1/competitors/directory` | list_competitor_directory | competitors private, own |
| `GET /api/v1/competitors/linkedin-analyses/{analysis_id}` | get_linkedin_analysis | competitors private, own |
| `GET /api/v1/competitors/linkedin-analyses/{analysis_id}/images/{image_index}` | get_linkedin_analysis_image | competitors private, own, requires competitors:linkedin.image |
| `DELETE /api/v1/competitors/{competitor_id}` | delete_competitor | competitors private, own, requires competitors:profile.delete |
| `GET /api/v1/competitors/{competitor_id}` | get_competitor | competitors private, own or competitor:read grant |
| `PATCH /api/v1/competitors/{competitor_id}` | patch_competitor | competitors private, own, requires competitors:profile.edit |
| `GET /api/v1/competitors/{competitor_id}/evidence` | list_competitor_evidence | competitors private, own or competitor:read grant, requires competitors:evidence.view |
| `POST /api/v1/competitors/{competitor_id}/instagram-suggestions` | suggest_competitor_instagram_accounts | competitors private, own, requires competitors:instagram.suggest |
| `GET /api/v1/competitors/{competitor_id}/linkedin-analysis` | list_linkedin_analyses | competitors private, own |
| `POST /api/v1/competitors/{competitor_id}/linkedin-analysis` | create_linkedin_analysis | competitors private, own, requires competitors:linkedin.analyze |
| `GET /api/v1/competitors/{competitor_id}/offerings` | list_competitor_offerings | competitors private, own or competitor:read grant |
| `POST /api/v1/competitors/{competitor_id}/offerings` | add_competitor_offering | competitors private, own, requires competitors:offering.add |
| `DELETE /api/v1/competitors/{competitor_id}/offerings/{offering_id}` | delete_competitor_offering | competitors private, own, requires competitors:offering.delete |
| `PATCH /api/v1/competitors/{competitor_id}/offerings/{offering_id}` | update_competitor_offering | competitors private, own, requires competitors:offering.edit |
| `GET /api/v1/competitors/{competitor_id}/profile` | get_competitor_profile | competitors private, own or competitor:read grant |
| `GET /api/v1/competitors/{competitor_id}/website-intelligence` | overview | competitors own workspace, approved targets for collection |
| `POST /api/v1/competitors/{competitor_id}/website-intelligence/apply/{report_id}/{index}` | apply_quote | competitors own workspace, approved targets for collection, requires competitors:website.apply |
| `POST /api/v1/competitors/{competitor_id}/website-intelligence/batches` | start | competitors own workspace, approved targets for collection, requires competitors:website.collect |
| `POST /api/v1/competitors/{competitor_id}/website-intelligence/compare` | compare | competitors own workspace, approved targets for collection, requires competitors:website.compare |
| `GET /api/v1/competitors/{competitor_id}/website-intelligence/comparison-options` | options | competitors own workspace, approved targets for collection |
| `GET /api/v1/competitors/{competitor_id}/website-intelligence/posts` | post_sources | competitors own workspace, approved targets for collection |
| `POST /api/v1/competitors/{competitor_id}/website-intelligence/posts` | recommend_posts | competitors own workspace, approved targets for collection |
| `POST /api/v1/competitors/{competitor_id}/website-intelligence/posts/{run_id}/items/{index}/copy` | copy_post | competitors own workspace, approved targets for collection |
| `POST /api/v1/competitors/{competitor_id}/website-intelligence/posts/{run_id}/items/{index}/feedback` | post_feedback | competitors own workspace, approved targets for collection |
| `POST /api/v1/competitors/{competitor_id}/website-intelligence/research` | research | competitors own workspace, approved targets for collection, requires competitors:website.research |
| `POST /api/v1/competitors/{competitor_id}/website-intelligence/review/{report_id}/{index}/{decision}` | review | competitors own workspace, approved targets for collection, requires competitors:website.review |
| `POST /api/v1/competitors/{competitor_id}/website-intelligence/schedule` | schedule | competitors own workspace, approved targets for collection, requires competitors:website.schedule |
| `GET /api/v1/competitors/{competitor_id}/website-intelligence/versions/{version}` | version_content | competitors own workspace, approved targets for collection, requires competitors:website.version |
| `GET /api/v1/discovery-candidates/{candidate_id}` | get_discovery_candidate | competitors private, own |
| `POST /api/v1/discovery-candidates/{candidate_id}/decision` | decide_discovery_candidate | competitors private, own, requires competitors:candidate.review |
| `GET /api/v1/discovery-candidates/{candidate_id}/evidence` | get_discovery_candidate_evidence | competitors private, own |
| `GET /api/v1/documents/{file_id}` | get_document | company_context private, own or company_context:read on parent |
| `GET /api/v1/documents/{file_id}/download` | download_document | Owner only, feature read and files.read + files.download, requires company_context:document.download |
| `POST /api/v1/documents/{file_id}/reader-runs` | read_company_document | company_context private, own, requires company_context:document.analyze |
| `GET /api/v1/files` | files_list | files.read, own record and version only |
| `GET /api/v1/files/{file_id}` | file_detail | files.read, own record and version only, requires files:file.details |
| `GET /api/v1/files/{file_id}/download` | file_download | files.read + download, own record and version only |
| `GET /api/v1/files/{file_id}/preview` | file_preview | files.read, own record and version only, requires files:file.preview |
| `POST /api/v1/geo/lookup` | lookup | geo private, own, requires geo:run.lookup |
| `GET /api/v1/geo/overrides` | overrides | geo private, own |
| `POST /api/v1/geo/overrides` | create | geo private, own, requires geo:override.add |
| `GET /api/v1/geo/overrides/impact` | impact | geo private, own |
| `GET /api/v1/geo/overrides/prefixes` | prefixes | geo private, own |
| `DELETE /api/v1/geo/overrides/{key}` | drop | geo private, own, requires geo:override.delete |
| `PATCH /api/v1/geo/overrides/{key}` | edit | geo private, own, requires geo:override.edit |
| `GET /api/v1/geo/runs` | history | geo private, own |
| `DELETE /api/v1/geo/runs/{key}` | remove | geo private, own, requires geo:run.delete |
| `GET /api/v1/geo/runs/{key}` | detail | geo private, own or geo.read grant on run |
| `GET /api/v1/geo/runs/{key}/audience` | audience | geo private, own or geo.read grant on run, requires geo:audience.view |
| `POST /api/v1/geo/runs/{key}/cancel` | cancel | geo private, own, requires geo:run.cancel |
| `GET /api/v1/geo/runs/{key}/export` | download | geo private, own, requires geo:run.export |
| `GET /api/v1/geo/runs/{key}/traffic` | traffic | geo private, own or geo.read grant on run, requires geo:traffic.view |
| `GET /api/v1/geo/runs/{key}/traffic/export` | export_traffic | geo private, own, requires geo:traffic.export |
| `GET /api/v1/geo/settings` | limits | geo private, own |
| `GET /api/v1/geo/template` | template | geo private, own |
| `POST /api/v1/geo/upload` | upload | geo private, own, requires geo:run.upload |
| `GET /api/v1/me/preferences` | get_preferences | Authenticated self only |
| `PATCH /api/v1/me/preferences` | update_preferences | Authenticated self only |
| `GET /api/v1/me/profile` | get_my_profile | Authenticated self only |
| `PATCH /api/v1/me/profile` | update_my_profile | Authenticated self only |
| `GET /api/v1/me/profile/picture` | get_profile_picture | Authenticated self only |
| `POST /api/v1/me/profile/picture` | upload_profile_picture | Authenticated self only |
| `GET /api/v1/me/usage` | my_usage | Authenticated self only |
| `GET /api/v1/notifications` | list_notifications | notifications.read, own only |
| `POST /api/v1/notifications/read-all` | mark_all_notifications_read | notifications.read, own only, requires notifications:message.mark_all |
| `GET /api/v1/notifications/unread-count` | notification_unread_count | notifications.read, own only |
| `POST /api/v1/notifications/{notification_id}/read` | mark_notification_read | notifications.read, own only, requires notifications:message.mark_read |
| `GET /api/v1/opportunities/access` | access | opportunities private, own |
| `GET /api/v1/opportunities/links/{kind}/{key}` | resolve_link | opportunities private, own |
| `GET /api/v1/opportunities/{context_id}` | workspace | opportunities private, own |
| `PUT /api/v1/opportunities/{context_id}` | save | opportunities private, own, requires opportunities:configuration.edit |
| `POST /api/v1/opportunities/{context_id}/accounts` | account | opportunities private, own |
| `GET /api/v1/opportunities/{context_id}/analytics` | insights | opportunities private, own |
| `POST /api/v1/opportunities/{context_id}/bookmarks` | bookmark | opportunities private, own, requires opportunities:lead.bookmark |
| `POST /api/v1/opportunities/{context_id}/campaigns` | campaign | opportunities private, own, requires opportunities:campaign.create |
| `POST /api/v1/opportunities/{context_id}/campaigns/{campaign_id}/{action}` | manage | opportunities private, own, opportunities:campaign action checks |
| `DELETE /api/v1/opportunities/{context_id}/leads/{lead_id}` | remove_lead | opportunities private, own, requires opportunities:lead.delete |
| `GET /api/v1/opportunities/{context_id}/leads/{lead_id}` | lead_detail | opportunities private, own |
| `PATCH /api/v1/opportunities/{context_id}/leads/{lead_id}` | review | opportunities private, own, requires opportunities:lead.review |
| `POST /api/v1/opportunities/{context_id}/leads/{lead_id}/outreach` | respond | opportunities private, own, opportunities:outreach action checks |
| `POST /api/v1/opportunities/{context_id}/reddit-search` | reddit_search | opportunities private, own, requires opportunities:discovery.reddit |
| `POST /api/v1/opportunities/{context_id}/run` | run | opportunities private, own, requires opportunities:discovery.run |
| `GET /api/v1/opportunities/{context_id}/runs/{run_id}` | progress | opportunities private, own |
| `POST /api/v1/opportunities/{context_id}/runs/{run_id}/{action}` | control | opportunities private, own, opportunities:discovery action checks |
| `POST /api/v1/opportunities/{context_id}/suggest` | suggestions | opportunities private, own, requires opportunities:discovery.suggest |
| `POST /api/v1/reader-suggestions/{suggestion_id}/decision` | decide_reader_suggestion | company_context private, own |
| `GET /api/v1/reports` | reports_list | reports.read, own record and version only |
| `POST /api/v1/reports` | report_create | reports.read + create, own record and version only |
| `GET /api/v1/reports/options` | report_options | reports.read, own record and version only |
| `GET /api/v1/reports/{report_id}` | report_detail | reports.read, own record and version only |
| `POST /api/v1/reports/{report_id}/versions` | report_new_version | reports.read + create, own record and version only, requires reports:version.create |
| `GET /api/v1/reports/{report_id}/versions/{version_id}/preview` | report_version_preview | reports.read, own record and version only, requires reports:version.preview |
| `GET /api/v1/research/admin/agents` | get_admin_agents | SA only, privileged platform data. Role changes limited to A/U |
| `PUT /api/v1/research/admin/agents/{agent_name}/availability` | update_agent_availability | SA only, privileged platform data. Role changes limited to A/U |
| `GET /api/v1/research/agents` | get_research_agents | research private, own |
| `POST /api/v1/research/agents/{agent_name}/run` | run_agent_independently | research private, own, requires research:agent.run |
| `GET /api/v1/research/jobs` | list_jobs | research private, own |
| `POST /api/v1/research/jobs` | create_job | research private, own |
| `GET /api/v1/research/jobs/{job_id}` | get_job | research private, own |
| `GET /api/v1/research/jobs/{job_id}/conflicts` | get_conflicts | research private, own |
| `PATCH /api/v1/research/jobs/{job_id}/conflicts/{conflict_id}/review` | review_conflict | research private, own, requires research:conflict.review |
| `GET /api/v1/research/jobs/{job_id}/findings` | get_findings | research private, own |
| `POST /api/v1/research/jobs/{job_id}/findings/bulk-review/apply` | apply_bulk_finding_review | research private, own, requires research:finding.bulk_review |
| `POST /api/v1/research/jobs/{job_id}/findings/bulk-review/preview` | preview_bulk_finding_review | research private, own |
| `GET /api/v1/research/jobs/{job_id}/findings/{finding_id}` | get_finding_detail | research private, own, requires research:finding.detail |
| `PATCH /api/v1/research/jobs/{job_id}/findings/{finding_id}/review` | review_finding | research private, own, requires research:finding.review |
| `POST /api/v1/research/jobs/{job_id}/instagram/analyze` | analyze_instagram_collection | research private, own, requires research:instagram.analyze |
| `POST /api/v1/research/jobs/{job_id}/iterations` | reanalyze_job | research private, own, requires research:iteration.reanalyze |
| `GET /api/v1/research/jobs/{job_id}/iterations/compare` | compare_iterations | research private, own, requires research:iteration.compare |
| `GET /api/v1/research/jobs/{job_id}/iterations/{iteration_id}` | get_iteration | research private, own |
| `DELETE /api/v1/research/jobs/{job_id}/iterations/{iteration_id}/reddit` | clear_reddit | research private, own, requires research:reddit.clear |
| `POST /api/v1/research/jobs/{job_id}/iterations/{iteration_id}/reddit` | preview_reddit | research private, own, requires research:reddit.preview |
| `POST /api/v1/research/jobs/{job_id}/pause` | pause_job | research private, own |
| `PATCH /api/v1/research/jobs/{job_id}/results/{result_id}/review` | review_result | research private, own, requires research:result.review |
| `POST /api/v1/research/jobs/{job_id}/resume` | resume_job | research private, own |
| `POST /api/v1/research/jobs/{job_id}/start` | start_job | research private, own |
| `POST /api/v1/research/jobs/{job_id}/stop` | stop_job | research private, own |
| `POST /api/v1/research/jobs/{job_id}/tasks/{task_id}/approval` | approve_task | research private, own |
| `POST /api/v1/research/jobs/{job_id}/tasks/{task_id}/retry` | retry_task | research private, own |
| `GET /api/v1/research/options` | get_research_options | research private, own |
| `GET /api/v1/source-url-approvals` | list_source_url_approvals | competitors private, own |
| `POST /api/v1/source-url-approvals` | approve_crawl_url | competitors private, own, requires competitors:crawl.approve |
| `POST /api/v1/source-url-approvals/{approval_id}/revoke` | revoke_crawl_url | competitors private, own, requires competitors:crawl.revoke |
| `POST /api/v1/sources/{source_id}/check` | check_website_source | company_context private, own, requires company_context:source.check |
| `GET /api/v1/sources/{source_id}/checks` | list_source_checks | company_context private, own or company_context:read on parent |
| `POST /api/v1/sources/{source_id}/reader-runs` | read_website_source | company_context private, own, requires company_context:source.analyze |
| Hidden GET /api/v1/admin/integrations/instagram/facebook-login/callback | OAuth callback | Single-use state bound to initiating active SA session |
| GET /docs, /redoc, /docs/oauth2-redirect, /openapi.json | Framework documentation | Public API schema and documentation assets only |

## Angular navigation

The sign-in and password setup screens precede workspace access. The API checks each request independently.

- `/geo-locator`  Private workspace subject to feature permissions
- `/post-recommendations`  Private workspace subject to feature permissions
- `/opportunity-intelligence`  Private workspace subject to feature permissions
- `/`  Redirect to company contexts
- `/company-contexts/:id/website-intelligence`  Private workspace subject to feature permissions
- `/company-contexts`  Private workspace subject to feature permissions
- `/competitors`  Private workspace subject to feature permissions
- `/competitors/:id/linkedin`  Private workspace subject to feature permissions
- `/competitors/:id/website-intelligence`  Private workspace subject to feature permissions
- `/competitors/:id`  Private workspace subject to feature permissions
- `/competitor-discovery`  Private workspace subject to feature permissions
- `/competitor-discovery/:id`  Private workspace subject to feature permissions
- `/chat`  Private workspace subject to feature permissions
- `/chat/:id`  Private workspace subject to feature permissions
- `/research`  Private workspace subject to feature permissions
- `/research/:id`  Private workspace subject to feature permissions
- `/agents`  Business agent catalog, global changes SA only
- `/reports`  Private workspace subject to feature permissions
- `/files`  Private workspace subject to feature permissions
- `/admin`  SA and authorized A tabs, U redirected to profile
- `/notifications`  Personal notifications
- `/profile`  Personal security and usage
- `/**`  Fallback to company contexts

## Background work and delivery

- Research and exports check the active owner and feature access before publishing. File delivery requires a separate owner check.
- Geo jobs check the owner at progress checkpoints and before commit. Website collection checks approval and access before fetching and saving.
- Chat streams recheck the active owner and send or retry permission at provider events and before completion.
- Discovery, LinkedIn analysis, opportunity collection and brand analysis recheck owner access during execution. Support grants confer no worker authority.
- Credential monitoring and integration callbacks are platform operations. Operational views receive availability only.

## Permission catalogue

Scores rate potential impact. Parent requirements are additional to ownership and workflow checks. Detailed Company Context writes inherit Manage unless explicitly set.

| Action | Eligible scope | Required parent | Impact | Consequence |
|---|---|---|---|---|
| `admin.audit:read` | Admin | - | High 7/10 | Exposes information within the permitted scope. |
| `admin.monitoring:read` | Admin | - | Medium 6/10 | Exposes information within the permitted scope. |
| `admin.monitoring:stop` | Individual Admin | - | High 8/10 | Interrupts active processing. |
| `admin.security:activity` | Individual Admin | - | High 8/10 | Exposes account security events. |
| `admin.security:read` | Individual Admin | - | High 8/10 | Exposes information within the permitted scope. |
| `admin.users:create` | Individual Admin | - | High 8/10 | Adds new records or starts a workflow. |
| `admin.users:issue` | Individual Admin | - | Critical 10/10 | Issues credentials for another account. |
| `admin.users:pdf` | Individual Admin | - | Critical 10/10 | Provides a downloadable copy of credentials. |
| `admin.users:reactivate` | Individual Admin | - | Critical 9/10 | Restores access for a suspended account. |
| `admin.users:read` | Admin | - | High 7/10 | Exposes information within the permitted scope. |
| `admin.users:reset` | Individual Admin | - | Critical 10/10 | Changes another account's credentials. |
| `admin.users:revoke_sessions` | Individual Admin | - | High 8/10 | Ends another account's active sessions. |
| `admin.users:suspend` | Individual Admin | - | Critical 9/10 | Blocks another account from signing in. |
| `brand_ideas:export` | User and Admin | - | High 8/10 | Creates a portable copy of business data. |
| `brand_ideas:generate` | User and Admin | - | High 7/10 | May consume paid provider resources. |
| `brand_ideas:generation.another` | User and Admin | generate | High 7/10 | Generates marketing content and may consume provider credits. |
| `brand_ideas:generation.convert` | User and Admin | generate | High 7/10 | Generates marketing content and may consume provider credits. |
| `brand_ideas:generation.expand` | User and Admin | generate | High 7/10 | Generates marketing content and may consume provider credits. |
| `brand_ideas:generation.generate` | User and Admin | generate | High 7/10 | Generates marketing content and may consume provider credits. |
| `brand_ideas:generation.improve` | User and Admin | generate | High 7/10 | Generates marketing content and may consume provider credits. |
| `brand_ideas:generation.restore` | User and Admin | generate | High 7/10 | Generates marketing content and may consume provider credits. |
| `brand_ideas:generation.section` | User and Admin | generate | High 7/10 | Generates marketing content and may consume provider credits. |
| `brand_ideas:idea.copy` | User and Admin | review | High 7/10 | Copies business content for use outside the workspace. |
| `brand_ideas:idea.feedback` | User and Admin | review | Medium 5/10 | Changes the feedback used to refine recommendations. |
| `brand_ideas:idea.rescore` | User and Admin | generate | High 7/10 | Re-evaluates ideas and may consume provider credits. |
| `brand_ideas:review` | User and Admin | - | Medium 5/10 | Changes review decisions that influence later work. |
| `brand_profiles:analysis.cancel` | User and Admin | analyze | Medium 6/10 | Stops processing before results are complete. |
| `brand_profiles:analysis.retry` | User and Admin | analyze | High 8/10 | May consume paid provider resources. |
| `brand_profiles:analyze` | User and Admin | - | High 7/10 | May consume paid provider resources. |
| `brand_profiles:approve` | User and Admin | - | High 8/10 | Authorizes the next stage of a workflow. |
| `brand_profiles:guide.archive` | User and Admin | manage | High 7/10 | Removes the record from active use. |
| `brand_profiles:guide.create` | User and Admin | manage | Medium 5/10 | Adds new records or starts a workflow. |
| `brand_profiles:guide.default` | User and Admin | manage | High 7/10 | Changes the default style guide for new work. |
| `brand_profiles:guide.delete` | User and Admin | manage | Critical 9/10 | Removes a saved record from the company. |
| `brand_profiles:guide.download` | User and Admin | read | High 8/10 | Copies stored documents outside the workspace. |
| `brand_profiles:guide.duplicate` | User and Admin | manage | Medium 5/10 | Copies an existing configuration. |
| `brand_profiles:guide.edit` | User and Admin | manage | High 7/10 | Updates stored business information. |
| `brand_profiles:guide.questionnaire` | User and Admin | manage | Medium 6/10 | Saves style preferences used for future content. |
| `brand_profiles:guide.rename` | User and Admin | manage | Medium 5/10 | Changes the display name of a saved record. |
| `brand_profiles:guide.restore` | User and Admin | manage | High 8/10 | Returns an archived style guide to active use. |
| `brand_profiles:manage` | User and Admin | - | High 8/10 | Allows broad changes to stored data. |
| `brand_profiles:post.archive` | User and Admin | manage | High 7/10 | Removes the record from active use. |
| `brand_profiles:post.create` | User and Admin | manage | Medium 6/10 | Adds new records or starts a workflow. |
| `brand_profiles:post.download` | User and Admin | read | High 8/10 | Copies stored documents outside the workspace. |
| `brand_profiles:post.edit` | User and Admin | manage | High 7/10 | Updates stored business information. |
| `brand_profiles:post.extract` | User and Admin | manage | High 7/10 | Processes uploaded material to extract reusable content. |
| `brand_profiles:post.import` | User and Admin | manage | High 8/10 | Writes multiple records in one operation. |
| `brand_profiles:post.metrics` | User and Admin | manage | Medium 6/10 | Changes performance measurements used in analysis. |
| `brand_profiles:post.research` | User and Admin | manage | High 8/10 | Starts external research that may consume credits. |
| `brand_profiles:post.reverse` | User and Admin | manage | Critical 9/10 | Undoes a previous import and removes records. |
| `brand_profiles:post.upload` | User and Admin | manage | High 7/10 | Stores documents that may contain sensitive data. |
| `brand_profiles:read` | User and Admin | - | Medium 4/10 | Exposes information within the permitted scope. |
| `brand_profiles:social.connect` | User and Admin | manage | Critical 9/10 | Links an external account. |
| `brand_profiles:social.disconnect` | User and Admin | manage | High 8/10 | Interrupts access to a linked account. |
| `brand_profiles:social.next` | User and Admin | manage | High 7/10 | Retrieves more posts from a connected account. |
| `brand_profiles:social.sync` | User and Admin | manage | High 8/10 | Transfers data from a connected account. |
| `brand_profiles:source.delete` | User and Admin | manage | High 8/10 | Removes a saved record from the company. |
| `brand_profiles:source.paste` | User and Admin | manage | Medium 6/10 | Adds supplied text to the evidence used in analysis. |
| `brand_profiles:source.upload` | User and Admin | manage | High 7/10 | Stores documents that may contain sensitive data. |
| `chat:cancel` | User and Admin | - | Low 3/10 | Stops processing before results are complete. |
| `chat:citation.view` | User and Admin | read | Medium 5/10 | Displays information within the permitted scope. |
| `chat:conversation.rename` | User and Admin | create | Medium 4/10 | Changes the display name of a saved record. |
| `chat:create` | User and Admin | - | Low 3/10 | Adds new records or starts a workflow. |
| `chat:read` | User and Admin | - | Medium 5/10 | Exposes information within the permitted scope. |
| `chat:retry` | User and Admin | - | Medium 6/10 | May consume paid provider resources. |
| `chat:send` | User and Admin | - | High 7/10 | May consume paid provider resources. |
| `chat:tools.view` | User and Admin | read | Medium 6/10 | Displays information within the permitted scope. |
| `company_context:audience.add` | User and Admin | - | Medium 5/10 | Creates a new business record. |
| `company_context:audience.delete` | User and Admin | - | High 8/10 | Removes a saved record from the company. |
| `company_context:audience.edit` | User and Admin | - | Medium 6/10 | Updates stored business information. |
| `company_context:audience.list` | User and Admin | read | Medium 5/10 | Displays this list in Company Context. Other modules and snapshots have separate permissions. |
| `company_context:create` | User and Admin | - | Medium 5/10 | Adds new records or starts a workflow. |
| `company_context:document.analyze` | User and Admin | manage | High 7/10 | May consume paid provider resources. |
| `company_context:document.download` | User and Admin | read | High 8/10 | Copies stored documents outside the workspace. |
| `company_context:document.list` | User and Admin | read | Medium 5/10 | Displays this list in Company Context. Other modules and snapshots have separate permissions. |
| `company_context:document.upload` | User and Admin | - | High 7/10 | Stores documents that may contain sensitive data. |
| `company_context:information.edit` | User and Admin | - | High 7/10 | Updates stored business information. |
| `company_context:location.add` | User and Admin | - | Medium 5/10 | Creates a new business record. |
| `company_context:location.delete` | User and Admin | - | High 8/10 | Removes a saved record from the company. |
| `company_context:location.edit` | User and Admin | - | Medium 6/10 | Updates stored business information. |
| `company_context:location.list` | User and Admin | read | Medium 4/10 | Displays this list in Company Context. Other modules and snapshots have separate permissions. |
| `company_context:manage` | User and Admin | - | High 8/10 | Controls other workspace writes and supplies the default for detailed edits. |
| `company_context:market.add` | User and Admin | - | Medium 5/10 | Creates a new business record. |
| `company_context:market.delete` | User and Admin | - | High 8/10 | Removes a saved record from the company. |
| `company_context:market.edit` | User and Admin | - | Medium 6/10 | Updates stored business information. |
| `company_context:market.list` | User and Admin | read | Medium 4/10 | Displays this list in Company Context. Other modules and snapshots have separate permissions. |
| `company_context:offering.add` | User and Admin | - | Medium 5/10 | Creates a new business record. |
| `company_context:offering.delete` | User and Admin | - | High 8/10 | Removes a saved record from the company. |
| `company_context:offering.edit` | User and Admin | - | Medium 6/10 | Updates stored business information. |
| `company_context:offering.list` | User and Admin | read | Medium 4/10 | Displays this list in Company Context. Other modules and snapshots have separate permissions. |
| `company_context:read` | User and Admin | - | Medium 4/10 | Exposes information within the permitted scope. |
| `company_context:recommendations.copy` | User and Admin | read | High 7/10 | Copies business content for use outside the workspace. |
| `company_context:recommendations.feedback` | User and Admin | manage | Medium 5/10 | Changes the feedback used to refine recommendations. |
| `company_context:recommendations.generate` | User and Admin | manage | High 8/10 | May consume paid provider resources. |
| `company_context:restore` | User and Admin | - | Critical 9/10 | Replaces current information and related records with a saved revision. |
| `company_context:review` | User and Admin | - | Medium 6/10 | Changes review decisions that influence later work. |
| `company_context:revision.compare` | User and Admin | read | Medium 5/10 | Compares stored information and may process external content. |
| `company_context:revision.list` | User and Admin | read | Medium 5/10 | Displays this list in Company Context. Other modules and snapshots have separate permissions. |
| `company_context:revision.view` | User and Admin | read | Medium 5/10 | Displays information within the permitted scope. |
| `company_context:source.add` | User and Admin | - | Medium 5/10 | Creates a new business record. |
| `company_context:source.analyze` | User and Admin | manage | High 7/10 | May consume paid provider resources. |
| `company_context:source.check` | User and Admin | manage | Medium 6/10 | Contacts an external website to verify a source. |
| `company_context:source.list` | User and Admin | read | Medium 5/10 | Displays this list in Company Context. Other modules and snapshots have separate permissions. |
| `company_context:suggestion.bulk_review` | User and Admin | review | High 8/10 | Applies decisions across multiple records. |
| `company_context:suggestion.list` | User and Admin | read | Medium 5/10 | Displays this list in Company Context. Other modules and snapshots have separate permissions. |
| `company_context:switch` | User and Admin | - | Low 2/10 | Changes the active company for subsequent work. |
| `company_context:website.apply` | User and Admin | manage | High 7/10 | Copies website findings into stored business records. |
| `company_context:website.collect` | User and Admin | manage | High 8/10 | Fetches content from approved websites. |
| `company_context:website.compare` | User and Admin | manage | High 7/10 | Compares stored information and may process external content. |
| `company_context:website.research` | User and Admin | manage | High 8/10 | Starts external research that may consume credits. |
| `company_context:website.review` | User and Admin | manage | Medium 6/10 | Changes review decisions that influence later work. |
| `company_context:website.schedule` | User and Admin | manage | High 8/10 | Enables repeated collection and provider costs. |
| `company_context:website.version` | User and Admin | read | Medium 5/10 | Reads a previously collected page version. |
| `competitors:candidate.bulk_review` | User and Admin | review | High 8/10 | Applies decisions across multiple records. |
| `competitors:candidate.review` | User and Admin | review | Medium 6/10 | Changes review decisions that influence later work. |
| `competitors:crawl.approve` | User and Admin | manage | High 8/10 | Authorizes the next stage of a workflow. |
| `competitors:crawl.revoke` | User and Admin | manage | High 7/10 | Withdraws approval to collect a website. |
| `competitors:create` | User and Admin | - | Medium 5/10 | Adds new records or starts a workflow. |
| `competitors:discover` | User and Admin | - | High 7/10 | May consume paid provider resources. |
| `competitors:discovery.create` | User and Admin | discover | Medium 5/10 | Adds new records or starts a workflow. |
| `competitors:discovery.focus` | User and Admin | discover | Medium 6/10 | Changes which areas discovery investigates. |
| `competitors:discovery.run` | User and Admin | discover | High 8/10 | Starts processing that may consume paid resources. |
| `competitors:evidence.view` | User and Admin | read | Medium 5/10 | Displays information within the permitted scope. |
| `competitors:instagram.suggest` | User and Admin | read | High 7/10 | Requests suggestions and may consume paid provider credits. |
| `competitors:linkedin.analyze` | User and Admin | manage | High 8/10 | May consume paid provider resources. |
| `competitors:linkedin.image` | User and Admin | read | Medium 5/10 | Opens an uploaded LinkedIn analysis image. |
| `competitors:manage` | User and Admin | - | High 8/10 | Allows broad changes to stored data. |
| `competitors:offering.add` | User and Admin | manage | Medium 5/10 | Creates a new business record. |
| `competitors:offering.delete` | User and Admin | manage | High 8/10 | Removes a saved record from the company. |
| `competitors:offering.edit` | User and Admin | manage | Medium 6/10 | Updates stored business information. |
| `competitors:profile.delete` | User and Admin | manage | Critical 9/10 | Removes a saved record from the company. |
| `competitors:profile.edit` | User and Admin | manage | High 7/10 | Updates stored business information. |
| `competitors:read` | User and Admin | - | Medium 4/10 | Exposes information within the permitted scope. |
| `competitors:review` | User and Admin | - | Medium 6/10 | Changes review decisions that influence later work. |
| `competitors:website.apply` | User and Admin | manage | High 7/10 | Copies website findings into stored business records. |
| `competitors:website.collect` | User and Admin | manage | High 8/10 | Fetches content from approved websites. |
| `competitors:website.compare` | User and Admin | manage | High 7/10 | Compares stored information and may process external content. |
| `competitors:website.research` | User and Admin | manage | High 8/10 | Starts external research that may consume credits. |
| `competitors:website.review` | User and Admin | manage | Medium 6/10 | Changes review decisions that influence later work. |
| `competitors:website.schedule` | User and Admin | manage | High 8/10 | Enables repeated collection and provider costs. |
| `competitors:website.version` | User and Admin | read | Medium 5/10 | Reads a previously collected page version. |
| `files:download` | User and Admin | - | High 8/10 | Copies stored documents outside the workspace. |
| `files:file.details` | User and Admin | read | Medium 4/10 | Displays private file metadata. |
| `files:file.preview` | User and Admin | read | Medium 5/10 | Displays content without downloading the original. |
| `files:read` | User and Admin | - | Medium 5/10 | Exposes information within the permitted scope. |
| `geo:audience.view` | User and Admin | read | Medium 5/10 | Displays information within the permitted scope. |
| `geo:export` | User and Admin | - | High 8/10 | Creates a portable copy of business data. |
| `geo:manage` | User and Admin | - | High 7/10 | Allows broad changes to stored data. |
| `geo:override.add` | User and Admin | manage | Medium 6/10 | Creates a new business record. |
| `geo:override.delete` | User and Admin | manage | High 8/10 | Removes a saved record from the company. |
| `geo:override.edit` | User and Admin | manage | High 7/10 | Updates stored business information. |
| `geo:read` | User and Admin | - | Medium 4/10 | Exposes information within the permitted scope. |
| `geo:run.cancel` | User and Admin | manage | Medium 6/10 | Stops processing before results are complete. |
| `geo:run.delete` | User and Admin | manage | High 8/10 | Removes a saved record from the company. |
| `geo:run.export` | User and Admin | export | High 8/10 | Creates a portable copy of business data. |
| `geo:run.lookup` | User and Admin | manage | High 7/10 | Processes IP addresses and may consume provider quota. |
| `geo:run.upload` | User and Admin | manage | High 8/10 | Stores documents that may contain sensitive data. |
| `geo:traffic.export` | User and Admin | export | High 8/10 | Creates a portable copy of business data. |
| `geo:traffic.view` | User and Admin | read | Medium 5/10 | Displays information within the permitted scope. |
| `notifications:message.mark_all` | User and Admin | read | Low 3/10 | Marks all personal notifications as read. |
| `notifications:message.mark_read` | User and Admin | read | Low 2/10 | Marks a personal notification as read. |
| `notifications:read` | User and Admin | - | Low 2/10 | Exposes information within the permitted scope. |
| `opportunities:analytics` | User and Admin | - | Medium 5/10 | Reveals campaign performance measurements. |
| `opportunities:approve` | User and Admin | - | High 8/10 | Authorizes the next stage of a workflow. |
| `opportunities:campaign.create` | User and Admin | campaigns | High 7/10 | Adds new records or starts a workflow. |
| `opportunities:campaign.delete` | User and Admin | campaigns | Critical 9/10 | Removes a saved record from the company. |
| `opportunities:campaign.duplicate` | User and Admin | campaigns | Medium 6/10 | Copies an existing configuration. |
| `opportunities:campaign.pause` | User and Admin | campaigns | Medium 5/10 | Interrupts scheduled or active processing. |
| `opportunities:campaign.resume` | User and Admin | campaigns | High 7/10 | May consume paid provider resources. |
| `opportunities:campaign.run` | User and Admin | campaigns | High 8/10 | Starts processing that may consume paid resources. |
| `opportunities:campaigns` | User and Admin | - | High 8/10 | Changes campaign operations. |
| `opportunities:configuration.edit` | User and Admin | manage | High 7/10 | Updates stored business information. |
| `opportunities:connect` | User and Admin | - | Critical 9/10 | Links an external account. |
| `opportunities:discover` | User and Admin | - | High 7/10 | May consume paid provider resources. |
| `opportunities:discovery.cancel` | User and Admin | discover | Medium 6/10 | Stops processing before results are complete. |
| `opportunities:discovery.reddit` | User and Admin | discover | High 7/10 | Sends search requests to external providers. |
| `opportunities:discovery.retry` | User and Admin | discover | High 8/10 | May consume paid provider resources. |
| `opportunities:discovery.run` | User and Admin | discover | High 8/10 | Starts processing that may consume paid resources. |
| `opportunities:discovery.suggest` | User and Admin | discover | High 7/10 | Requests suggestions and may consume paid provider credits. |
| `opportunities:draft` | User and Admin | - | Medium 6/10 | Prepares outreach content for later review. |
| `opportunities:export` | User and Admin | - | High 8/10 | Creates a portable copy of business data. |
| `opportunities:lead.bookmark` | User and Admin | review | Medium 5/10 | Saves a discussion as an opportunity. |
| `opportunities:lead.delete` | User and Admin | manage | High 8/10 | Removes a saved record from the company. |
| `opportunities:lead.review` | User and Admin | review | Medium 6/10 | Changes review decisions that influence later work. |
| `opportunities:manage` | User and Admin | - | High 8/10 | Allows broad changes to stored data. |
| `opportunities:outreach.ai` | User and Admin | draft | High 8/10 | Sends content to a model and can consume paid credits. |
| `opportunities:outreach.discard` | User and Admin | draft | High 7/10 | Removes an outreach draft. |
| `opportunities:outreach.edit` | User and Admin | draft | Medium 6/10 | Updates stored business information. |
| `opportunities:outreach.generate` | User and Admin | draft | Medium 6/10 | May consume paid provider resources. |
| `opportunities:publish` | User and Admin | - | Critical 10/10 | Publishes externally under a connected identity. |
| `opportunities:read` | User and Admin | - | Medium 4/10 | Exposes information within the permitted scope. |
| `opportunities:review` | User and Admin | - | Medium 6/10 | Changes review decisions that influence later work. |
| `reports:create` | User and Admin | - | Medium 6/10 | Adds new records or starts a workflow. |
| `reports:read` | User and Admin | - | Medium 5/10 | Exposes information within the permitted scope. |
| `reports:version.create` | User and Admin | create | High 7/10 | Adds new records or starts a workflow. |
| `reports:version.preview` | User and Admin | read | Medium 5/10 | Displays content without downloading the original. |
| `research:agent.run` | User and Admin | start | High 8/10 | Starts processing that may consume paid resources. |
| `research:approve` | User and Admin | - | High 8/10 | Authorizes the next stage of a workflow. |
| `research:conflict.review` | User and Admin | review | High 7/10 | Changes review decisions that influence later work. |
| `research:create` | User and Admin | - | Medium 5/10 | Adds new records or starts a workflow. |
| `research:finding.bulk_review` | User and Admin | review | High 8/10 | Applies decisions across multiple records. |
| `research:finding.detail` | User and Admin | read | Medium 5/10 | Reveals supporting evidence for a finding. |
| `research:finding.review` | User and Admin | review | Medium 6/10 | Changes review decisions that influence later work. |
| `research:instagram.analyze` | User and Admin | start | High 8/10 | May consume paid provider resources. |
| `research:iteration.compare` | User and Admin | read | Medium 5/10 | Compares stored information and may process external content. |
| `research:iteration.reanalyze` | User and Admin | create | High 8/10 | Creates another iteration that can consume provider credits. |
| `research:pause` | User and Admin | - | Medium 5/10 | Interrupts scheduled or active processing. |
| `research:read` | User and Admin | - | Medium 5/10 | Exposes information within the permitted scope. |
| `research:reddit.clear` | User and Admin | read | High 7/10 | Removes the current preview or selection. |
| `research:reddit.preview` | User and Admin | read | Medium 6/10 | Displays content without downloading the original. |
| `research:result.review` | User and Admin | review | Medium 6/10 | Changes review decisions that influence later work. |
| `research:resume` | User and Admin | - | High 7/10 | May consume paid provider resources. |
| `research:retry` | User and Admin | - | High 7/10 | May consume paid provider resources. |
| `research:review` | User and Admin | - | Medium 6/10 | Changes review decisions that influence later work. |
| `research:start` | User and Admin | - | High 8/10 | May consume paid provider resources. |
| `research:stop` | User and Admin | - | High 7/10 | Interrupts active processing. |
| `research:write` | User and Admin | - | High 7/10 | Modifies research content. |
