import { Injectable, inject } from '@angular/core';
import { HttpClient, HttpHeaders, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';

export type ThemeMode = 'light' | 'dark' | 'system';

export interface DirectoryQuery {
  company_context_id?: string;
  product?: string;
  search?: string;
  classification?: string;
  geographic_tier?: string;
  industry?: string;
  location?: string;
  sort_by?: string;
  sort_dir?: string;
  page?: number;
  page_size?: number;
}

export interface ChatSseEvent {
  event: string;
  data: any;
}

export interface RedditPreview {
  provider: 'native' | 'exa';
  expires: number;
  coverage: string;
  items: Array<{
    ref: string; url: string; title: string; body: string; subreddit: string;
    published: string | null; score: number | null; comment_count: number | null; parent: string | null;
  }>;
}

export interface ResearchJob {
  id: string;
  objective: string;
  status: string;
  created_at: string;
  updated_at: string;
  progress_percent: number;
  current_agent?: string | null;
  provider_name?: string | null;
  model_name?: string | null;
  provider_mode?: string | null;
  context_snapshot?: {
    reddit?: { provider: 'native' | 'exa'; query: string; subreddit: string; only: boolean };
    instagram_collection?: { job_id: string; iteration_id: string } } | null;
  current_iteration: number;
  current_iteration_detail?: any;
  iterations: any[];
}

export interface ResearchAgentStatus {
  name: string;
  responsibility: string;
  available: boolean;
  optional: boolean;
  dependencies: string[];
  timeout_seconds: number;
  max_retries: number;
  reason?: string | null;
  independent_run_supported: boolean;
  independent_run_reason?: string | null;
}

export type ResearchFindingType = 'OBSERVED_FACT' | 'ANALYSIS' | 'INFERENCE' | 'UNCERTAIN' | 'CONFLICTING';
export type ResearchReviewStatus = 'PENDING' | 'ACCEPTED' | 'REJECTED' | 'NEEDS_RESEARCH';

export interface ResearchFindingSummary {
  id: string;
  research_job_id: string;
  iteration_id: string;
  competitor_id?: string | null;
  category: string;
  title: string;
  statement: string;
  explanation: string;
  finding_type: ResearchFindingType;
  confidence_level: 'HIGH' | 'MEDIUM' | 'LOW' | 'UNKNOWN';
  confidence_explanation: string;
  evidence_strength: 'HIGH' | 'MEDIUM' | 'LOW' | 'UNKNOWN';
  independent_source_count: number;
  provider_reported_confidence?: number | null;
  is_simulated: boolean;
  review_status: ResearchReviewStatus;
  reviewer_user_id?: string | null;
  reviewed_at?: string | null;
  first_observed_at: string;
  last_observed_at: string;
  created_at: string;
  evidence_count: number;
  conflict_count: number;
  source_refs: string[];
}

export interface ResearchEvidenceRecord {
  id: string;
  source_ref: string;
  source_type: string;
  source_label?: string | null;
  original_url?: string | null;
  original_post_permalink?: string | null;
  document_reference?: string | null;
  content_location?: string | null;
  relevant_excerpt?: string | null;
  collected_at: string;
  published_at?: string | null;
  agent_name: string;
  access_status: string;
  access_limitation?: string | null;
  source_authority?: string | null;
  is_simulated: boolean;
}

export interface ResearchFindingPage {
  items: ResearchFindingSummary[];
  total: number;
  limit: number;
  offset: number;
  iteration_id: string;
  summary: {
    total: number;
    by_category: Record<string, number>;
    by_finding_type: Record<string, number>;
    by_confidence: Record<string, number>;
    by_review_status: Record<string, number>;
    with_evidence: number;
    without_evidence: number;
    with_conflicts: number;
  };
  categories: Array<{ key: string; label: string }>;
}

export interface ResearchFindingDetail extends ResearchFindingSummary {
  legacy_evidence: unknown[];
  evidence_records: ResearchEvidenceRecord[];
  review_history: Array<{
    id: string;
    reviewer_user_id: string;
    previous_decision: ResearchReviewStatus | 'PENDING';
    decision: ResearchReviewStatus;
    note?: string | null;
    reviewed_at: string;
  }>;
  related_findings: Array<{ id: string; title: string; finding_type: ResearchFindingType; relation_type: string }>;
  conflicts: any[];
}

export interface ResearchFindingQuery {
  iteration_id?: string;
  search?: string;
  category?: string;
  finding_type?: ResearchFindingType;
  confidence_level?: 'HIGH' | 'MEDIUM' | 'LOW' | 'UNKNOWN';
  review_status?: ResearchReviewStatus;
  sort_by?: 'created_at' | 'title' | 'category' | 'confidence_level' | 'review_status';
  sort_order?: 'asc' | 'desc';
  limit?: number;
  offset?: number;
}

export interface ReportQuery {
  search?: string;
  report_type?: string;
  status?: string;
  sort_by?: string;
  sort_order?: 'asc' | 'desc';
  limit?: number;
  offset?: number;
}

@Injectable({ providedIn: 'root' })
export class ApiService {
  private http = inject(HttpClient);
  readonly api = (globalThis as any).__MISA_API_URL__ || 'http://localhost:8000/api/v1';

  getToken(): string {
    return sessionStorage.getItem('misa_token') || '';
  }

  private headers(): HttpHeaders {
    const token = this.getToken();
    return token ? new HttpHeaders({ Authorization: `Bearer ${token}` }) : new HttpHeaders();
  }

  request<T = any>(method: string, path: string, body?: any, params?: Record<string, any>): Observable<T> {
    let httpParams = new HttpParams();
    if (params) {
      for (const [key, value] of Object.entries(params)) {
        if (value !== undefined && value !== null && value !== '') {
          httpParams = httpParams.set(key, String(value));
        }
      }
    }
    return this.http.request<T>(method, `${this.api}${path}`, {
      headers: this.headers(),
      body,
      params: httpParams,
    });
  }

  credentialPdf(id:string,body:unknown) {
    return this.http.post(this.api+'/accounts/'+id+'/credential-pdf',body,{headers:this.headers(),responseType:'blob'});
  }

  privateMedia(path:string){
    return this.http.get(this.api+path,{headers:this.headers(),responseType:'blob'});
  }

  geoExport(id:string, format:string, params: Record<string, string | number | boolean> = {}, traffic=false) {
    return this.http.get(this.api+(id?'/geo/runs/'+id+(traffic?'/traffic':'')+'/export?format='+format:'/geo/template'), {headers:this.headers(), params, responseType:'blob'});
  }

  // Company Contexts
  listContexts(search = ''): Observable<any[]> {
    return this.request('GET', '/company-contexts', undefined, search ? { search } : undefined);
  }

  listCompanyOfferings(companyContextId: string, offeringType?: 'PRODUCT' | 'SERVICE'): Observable<any[]> {
    return this.request(
      'GET',
      `/company-contexts/${companyContextId}/offerings`,
      undefined,
      offeringType ? { offering_type: offeringType } : undefined,
    );
  }

  // Competitor Directory & Profile (Phase 3A)
  listCompetitorDirectory(query: DirectoryQuery = {}): Observable<any> {
    return this.request('GET', '/competitors/directory', undefined, query);
  }

  createCompetitor(payload: any): Observable<any> {
    return this.request('POST', '/competitors', payload);
  }

  updateCompetitor(id: string, payload: any): Observable<any> {
    return this.request('PATCH', `/competitors/${id}`, payload);
  }

  deleteCompetitor(id: string): Observable<any> {
    return this.request('DELETE', `/competitors/${id}`);
  }

  getCompetitorProfile(id: string): Observable<any> {
    return this.request('GET', `/competitors/${id}/profile`);
  }

  suggestCompetitorInstagramAccounts(id: string): Observable<any> {
    return this.request('POST', `/competitors/${id}/instagram-suggestions`, {});
  }

  addCompetitorOffering(competitorId: string, payload: any): Observable<any> {
    return this.request('POST', `/competitors/${competitorId}/offerings`, payload);
  }

  updateCompetitorOffering(competitorId: string, offeringId: string, payload: any): Observable<any> {
    return this.request('PATCH', `/competitors/${competitorId}/offerings/${offeringId}`, payload);
  }

  deleteCompetitorOffering(competitorId: string, offeringId: string): Observable<any> {
    return this.request('DELETE', `/competitors/${competitorId}/offerings/${offeringId}`);
  }

  // Competitor Discovery & Approvals (Phase 3B)
  getDiscoveryProviderStatus(): Observable<any> {
    return this.request('GET', '/competitor-discovery/providers/status');
  }

  getAvailableDiscoverySources(companyContextId?: string): Observable<any> {
    return this.request(
      'GET',
      '/competitor-discovery/available-sources',
      undefined,
      companyContextId ? { company_context_id: companyContextId } : undefined,
    );
  }

  listDiscoverySessions(): Observable<any[]> {
    return this.request('GET', '/competitor-discovery-sessions');
  }

  createDiscoverySession(payload: any): Observable<any> {
    return this.request('POST', '/competitor-discovery-sessions', payload);
  }

  getDiscoverySession(sessionId: string): Observable<any> {
    return this.request('GET', `/competitor-discovery-sessions/${sessionId}`);
  }

  runDiscoverySession(sessionId: string, payload: { tiers?: string[]; is_retry?: boolean } = {}): Observable<any> {
    return this.request('POST', `/competitor-discovery-sessions/${sessionId}/run`, payload);
  }

  decideFocusArea(sessionId: string, area: string, decision: 'APPROVED' | 'REJECTED'): Observable<any> {
    return this.request('POST', `/competitor-discovery-sessions/${sessionId}/focus-decision`, { area, decision });
  }

  decideCandidate(candidateId: string, decision: 'APPROVED' | 'REJECTED', note?: string): Observable<any> {
    return this.request('POST', `/discovery-candidates/${candidateId}/decision`, { decision, note: note || null });
  }

  previewBulkDecision(sessionId: string, decisions: Array<{ candidate_id: string; decision: 'APPROVED' | 'REJECTED'; note?: string }>): Observable<any> {
    return this.request('POST', `/competitor-discovery-sessions/${sessionId}/bulk-preview`, { decisions });
  }

  applyBulkDecision(sessionId: string, decisions: Array<{ candidate_id: string; decision: 'APPROVED' | 'REJECTED'; note?: string }>): Observable<any> {
    return this.request('POST', `/competitor-discovery-sessions/${sessionId}/bulk-decision`, { decisions });
  }

  approveSourceUrl(competitorId: string, url: string, discoveryCandidateId?: string): Observable<any> {
    return this.request('POST', '/source-url-approvals', {
      competitor_id: competitorId,
      url,
      discovery_candidate_id: discoveryCandidateId || null,
      scope: 'COMPETITOR_CRAWL',
    });
  }

  revokeSourceUrl(approvalId: string): Observable<any> {
    return this.request('POST', `/source-url-approvals/${approvalId}/revoke`, {});
  }

  // Provider-independent Chat
  getChatProviderStatus(): Observable<any> {
    return this.request('GET', '/chat/provider/status');
  }

  getChatContexts(): Observable<any[]> {
    return this.request('GET', '/chat/contexts');
  }

  listChatConversations(): Observable<any[]> {
    return this.request('GET', '/chat/conversations');
  }

  createChatConversation(payload: { title?: string; company_context_id?: string | null }): Observable<any> {
    return this.request('POST', '/chat/conversations', payload);
  }

  renameChatConversation(id: string, title: string): Observable<any> {
    return this.request('PATCH', `/chat/conversations/${id}`, { title });
  }

  getChatMessages(id: string): Observable<any[]> {
    return this.request('GET', `/chat/conversations/${id}/messages`);
  }

  cancelChatMessage(id: string): Observable<any> {
    return this.request('POST', `/chat/messages/${id}/cancel`, {});
  }

  retryChatMessage(id: string, idempotencyKey: string): Observable<any> {
    return this.request('POST', `/chat/messages/${id}/retry/stream`, { idempotency_key: idempotencyKey });
  }

  getChatCitation(id: string): Observable<any> {
    return this.request('GET', `/chat/citations/${id}`);
  }

  // LangGraph Research Center
  getResearchOptions(): Observable<any> {
    return this.request('GET', '/research/options');
  }

  listResearchAgents(): Observable<ResearchAgentStatus[]> {
    return this.request('GET', '/research/agents');
  }

  runResearchAgent(agentName: string, payload: any): Observable<ResearchJob> {
    return this.request('POST', `/research/agents/${encodeURIComponent(agentName)}/run`, payload);
  }

  analyzeInstagramPosts(jobId: string, payload: {
    iteration_id: string;
    objective: string;
    selected_posts: Record<string, string>;
  }): Observable<ResearchJob> {
    return this.request('POST', `/research/jobs/${encodeURIComponent(jobId)}/instagram/analyze`, payload);
  }

  listLinkedInAnalyses(competitorId: string): Observable<{items:any[]; retention_days:number|null}> {
    return this.request('GET', `/competitors/${encodeURIComponent(competitorId)}/linkedin-analysis?include_storage=true`);
  }

  createLinkedInAnalysis(competitorId: string, payload: any): Observable<any> {
    return this.request('POST', `/competitors/${encodeURIComponent(competitorId)}/linkedin-analysis`, payload);
  }

  getLinkedInAnalysis(analysisId: string): Observable<any> {
    return this.request('GET', `/competitors/linkedin-analyses/${encodeURIComponent(analysisId)}`);
  }

  getLinkedInAnalysisImage(analysisId: string, imageIndex: number): Observable<Blob> {
    return this.http.get(`${this.api}/competitors/linkedin-analyses/${encodeURIComponent(analysisId)}/images/${imageIndex}`, {
      headers: this.headers(),
      responseType: 'blob',
    });
  }

  listResearchJobs(): Observable<ResearchJob[]> {
    return this.request('GET', '/research/jobs');
  }

  createResearchJob(payload: any): Observable<ResearchJob> {
    return this.request('POST', '/research/jobs', payload);
  }

  redditPreview(job: string, iteration: string, post?: string): Observable<RedditPreview> {
    return this.request('POST', '/research/jobs/' + job + '/iterations/' + iteration + '/reddit', { post });
  }

  clearRedditPreview(job: string, iteration: string): Observable<void> {
    return this.request('DELETE', '/research/jobs/' + job + '/iterations/' + iteration + '/reddit');
  }

  getResearchJob(id: string): Observable<ResearchJob> {
    return this.request('GET', `/research/jobs/${id}`);
  }

  getResearchIteration(jobId: string, iterationId: string): Observable<any> {
    return this.request('GET', `/research/jobs/${jobId}/iterations/${iterationId}`);
  }

  startResearchJob(id: string): Observable<ResearchJob> {
    return this.request('POST', `/research/jobs/${id}/start`, {});
  }

  pauseResearchJob(id: string): Observable<ResearchJob> {
    return this.request('POST', `/research/jobs/${id}/pause`, {});
  }

  resumeResearchJob(id: string): Observable<ResearchJob> {
    return this.request('POST', `/research/jobs/${id}/resume`, {});
  }

  stopResearchJob(id: string): Observable<ResearchJob> {
    return this.request('POST', `/research/jobs/${id}/stop`, {});
  }

  approveResearchTask(jobId: string, taskId: string, approved: boolean, note?: string): Observable<ResearchJob> {
    return this.request('POST', `/research/jobs/${jobId}/tasks/${taskId}/approval`, {
      approved,
      note: note || null,
    });
  }

  retryResearchTask(jobId: string, taskId: string): Observable<ResearchJob> {
    return this.request('POST', `/research/jobs/${jobId}/tasks/${taskId}/retry`, {});
  }

  reanalyzeResearchJob(id: string): Observable<ResearchJob> {
    return this.request('POST', `/research/jobs/${id}/iterations`, {});
  }

  reviewResearchResult(jobId: string, resultId: string, decision: 'ACCEPTED' | 'REJECTED', note?: string): Observable<any> {
    return this.request('PATCH', `/research/jobs/${jobId}/results/${resultId}/review`, { decision, note: note || null });
  }

  reviewResearchFinding(
    jobId: string,
    findingId: string,
    decision: ResearchReviewStatus,
    note?: string,
  ): Observable<any> {
    return this.request('PATCH', `/research/jobs/${jobId}/findings/${findingId}/review`, { decision, note: note || null });
  }

  listResearchFindings(jobId: string, query: ResearchFindingQuery = {}): Observable<ResearchFindingPage> {
    return this.request('GET', `/research/jobs/${jobId}/findings`, undefined, query);
  }

  getResearchFinding(jobId: string, findingId: string): Observable<ResearchFindingDetail> {
    return this.request('GET', `/research/jobs/${jobId}/findings/${findingId}`);
  }

  listResearchConflicts(jobId: string, iterationId?: string): Observable<any[]> {
    return this.request(
      'GET',
      `/research/jobs/${jobId}/conflicts`,
      undefined,
      iterationId ? { iteration_id: iterationId } : undefined,
    );
  }

  reviewResearchConflict(
    jobId: string,
    conflictId: string,
    decision: 'RESOLVED' | 'UNRESOLVED' | 'NEEDS_RESEARCH',
    note?: string,
  ): Observable<any> {
    return this.request('PATCH', `/research/jobs/${jobId}/conflicts/${conflictId}/review`, {
      decision,
      note: note || null,
    });
  }

  previewBulkFindingReview(
    jobId: string,
    payload: { finding_ids: string[]; decision: ResearchReviewStatus; note?: string },
  ): Observable<any> {
    return this.request('POST', `/research/jobs/${jobId}/findings/bulk-review/preview`, payload);
  }

  applyBulkFindingReview(
    jobId: string,
    payload: {
      finding_ids: string[];
      decision: ResearchReviewStatus;
      note?: string;
      confirmation_token: string;
    },
  ): Observable<any> {
    return this.request('POST', `/research/jobs/${jobId}/findings/bulk-review/apply`, payload);
  }

  compareResearchIterations(jobId: string, fromIterationId: string, toIterationId: string): Observable<any> {
    return this.request('GET', `/research/jobs/${jobId}/iterations/compare`, undefined, {
      from_iteration_id: fromIterationId,
      to_iteration_id: toIterationId,
    });
  }

  getReportOptions(): Observable<any> {
    return this.request('GET', '/reports/options');
  }

  listReports(query: ReportQuery = {}): Observable<any> {
    return this.request('GET', '/reports', undefined, query);
  }

  createReport(payload: any): Observable<any> {
    return this.request('POST', '/reports', payload);
  }

  getReport(id: string): Observable<any> {
    return this.request('GET', `/reports/${id}`);
  }

  createReportVersion(id: string, payload: any): Observable<any> {
    return this.request('POST', `/reports/${id}/versions`, payload);
  }

  getReportVersionPreview(reportId: string, versionId: string): Observable<any> {
    return this.request('GET', `/reports/${reportId}/versions/${versionId}/preview`);
  }

  listFiles(query: ReportQuery & { category?: string } = {}): Observable<any> {
    return this.request('GET', '/files', undefined, query);
  }

  getFile(id: string): Observable<any> {
    return this.request('GET', `/files/${id}`);
  }

  previewFile(id: string): Observable<any> {
    return this.request('GET', `/files/${id}/preview`);
  }

  downloadFile(id: string): Observable<Blob> {
    return this.http.get(`${this.api}/files/${id}/download`, {
      headers: this.headers(),
      responseType: 'blob',
    });
  }

  getMyProfile(): Observable<any> {
    return this.request('GET', '/me/profile');
  }

  updateMyProfile(payload: any): Observable<any> {
    return this.request('PATCH', '/me/profile', payload);
  }

  uploadMyProfilePicture(file: File): Observable<any> {
    const form = new FormData();
    form.append('file', file);
    return this.request('POST', '/me/profile/picture', form);
  }

  getMyProfilePicture(): Observable<Blob> {
    return this.http.get(`${this.api}/me/profile/picture`, {
      headers: this.headers(),
      responseType: 'blob',
    });
  }

  listNotifications(params: Record<string, any> = {}): Observable<any[]> {
    return this.request('GET', '/notifications', undefined, params);
  }

  getUnreadNotificationCount(): Observable<{ unread_count: number }> {
    return this.request('GET', '/notifications/unread-count');
  }

  markNotificationRead(id: string): Observable<any> {
    return this.request('POST', `/notifications/${id}/read`, {});
  }

  markAllNotificationsRead(): Observable<{ updated: number }> {
    return this.request('POST', '/notifications/read-all', {});
  }

  async streamChatMessage(
    conversationId: string,
    content: string,
    idempotencyKey: string,
    onEvent: (event: ChatSseEvent) => void,
    signal?: AbortSignal,
  ): Promise<void> {
    const response = await fetch(`${this.api}/chat/conversations/${conversationId}/messages/stream`, {
      method: 'POST',
      headers: {
        ...(this.getToken() ? { Authorization: `Bearer ${this.getToken()}` } : {}),
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
      },
      body: JSON.stringify({ content, idempotency_key: idempotencyKey }),
      signal,
    });
    await this.consumeChatStream(response, onEvent);
  }

  async streamChatRetry(
    messageId: string,
    idempotencyKey: string,
    onEvent: (event: ChatSseEvent) => void,
    signal?: AbortSignal,
  ): Promise<void> {
    const response = await fetch(`${this.api}/chat/messages/${messageId}/retry/stream`, {
      method: 'POST',
      headers: {
        ...(this.getToken() ? { Authorization: `Bearer ${this.getToken()}` } : {}),
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
      },
      body: JSON.stringify({ idempotency_key: idempotencyKey }),
      signal,
    });
    await this.consumeChatStream(response, onEvent);
  }

  private async consumeChatStream(response: Response, onEvent: (event: ChatSseEvent) => void): Promise<void> {
    if (!response.ok) {
      let detail = `Chat request failed (${response.status})`;
      try {
        const payload = await response.json();
        detail = payload?.detail || detail;
      } catch {
        // Keep the HTTP status when the server does not return a JSON error.
      }
      throw new Error(typeof detail === 'string' ? detail : JSON.stringify(detail));
    }
    if (!response.body) {
      throw new Error('Chat streaming response did not include a readable body');
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    const dispatchFrames = (final = false) => {
      let boundary = buffer.search(/\r?\n\r?\n/);
      while (boundary >= 0) {
        const frame = buffer.slice(0, boundary);
        const ending = buffer.slice(boundary).match(/^\r?\n\r?\n/)?.[0] || '\n\n';
        buffer = buffer.slice(boundary + ending.length);
        const event = parseChatSseFrame(frame);
        if (event) onEvent(event);
        boundary = buffer.search(/\r?\n\r?\n/);
      }
      if (final && buffer.trim()) {
        const event = parseChatSseFrame(buffer);
        if (event) onEvent(event);
        buffer = '';
      }
    };

    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      dispatchFrames(done);
      if (done) break;
    }
  }
}

export function parseChatSseFrame(frame: string): ChatSseEvent | null {
  let event = 'message';
  const data: string[] = [];
  for (const line of frame.split(/\r?\n/)) {
    if (line.startsWith('event:')) event = line.slice(6).trim();
    else if (line.startsWith('data:')) data.push(line.slice(5).trimStart());
  }
  if (!data.length) return null;
  try {
    return { event, data: JSON.parse(data.join('\n')) };
  } catch (error) {
    if (!(error instanceof SyntaxError)) throw error;
    throw new Error('Chat stream contained invalid JSON data');
  }
}
