import { editor, watchEdits } from '../../core/unsaved';
import { injectConfirmation } from '../../shared/confirmation.component';
import { RequestStateComponent } from '../../shared/request-state.component';
import { requestMessage } from '../../core/request-message';
import { inject as injectAccess } from '@angular/core';
import { WorkspaceAccess } from '../../core/workspace-access';
import { ChangeDetectorRef, Component, OnDestroy, OnInit, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';
import { forkJoin, Observable, Subscription, timer } from 'rxjs';

import {
  ApiService,
  ResearchFindingDetail,
  ResearchFindingPage,
  ResearchFindingType,
  ResearchJob,
  ResearchReviewStatus,
} from '../../core/api.service';
import { RedditPreviewComponent } from './reddit-preview.component';
import { InstagramReviewComponent, InstagramReviewSnapshot } from './instagram-review.component';
import { PostAnalysisReport, PostAnalysisReportComponent } from './post-analysis-report.component';

@Component({
  selector: 'app-research',
  standalone: true,
  imports: [RequestStateComponent, CommonModule, FormsModule, RedditPreviewComponent, InstagramReviewComponent, PostAnalysisReportComponent],
  templateUrl: './research.component.html',
  styleUrls: ['./research.component.scss', './research-workflow.scss'],
})
export class ResearchComponent implements OnInit, OnDestroy {
  private readonly brief = watchEdits('the research brief', () => [
    this.objective,this.instagramUsername,this.companyContextId,this.selectedCompetitorIds,
    this.selectedFocus,this.geographicTier,this.country,this.state,this.city,this.constraintsText,this.requireApproval,
  ]);
  private submittedBrief = false;
  private readonly scopeEdits = editor('company sources and Reddit research', () =>
    !this.submittedBrief && (this.redditProvider || this.redditQuery || this.subreddit || this.redditOnly || this.selectedSourceIds.size)
      ? [this.companyContextId,this.redditProvider,this.redditQuery,this.subreddit,this.redditOnly,this.selectedSourceIds] : false);
  private readonly reviews = editor('finding reviews', () =>
    (this.bulkNote || this.conflictNote || this.selectedFindingIds.size) &&
      [this.selectedIterationId,this.bulkNote,this.conflictNote,this.selectedFindingIds]);

  switchCompany(next: string, control: HTMLSelectElement) {
    if (this.companyContextId === next) return;
    control.value = this.companyContextId;
    const change = () => {
      this.companyContextId = next;
      control.value = next;
      this.selectedSourceIds.clear();
      this.resetReddit();
      this.cdr.markForCheck();
    };
    if (!this.scopeEdits.intercept(change)) change();
  }
  private readonly requestConfirmation = injectConfirmation();
  readonly workspaceAccess = injectAccess(WorkspaceAccess);
  private readonly api = inject(ApiService);
  private readonly cdr = inject(ChangeDetectorRef);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private routeSubscription?: Subscription;
  private pollSubscription?: Subscription;
  private pollVersion = 0;
  private findingsRequestId = 0;
  private conflictsRequestId = 0;
  private lastAnnouncedStatus = '';
  private lastOpenedFindingId = '';
  statusAnnouncement = '';
  pollFailure: 'stopped' | 'retrying' | null = null;
  staleFindings = false;
  staleConflicts = false;

  retryResults(): void {
    if (this.staleFindings) this.loadFindings(true);
    if (this.staleConflicts) this.loadConflicts(true);
  }

  loading = true;
  submitting = false;
  busy = false;
  loadFailed = false;
  error = '';
  options: any = {
    company_contexts: [],
    sources: [],
    competitors: [],
    research_focus: [],
    finding_categories: [],
    agents: [],
  };
  jobs: ResearchJob[] = [];
  job: ResearchJob | null = null;
  iterationDetail: any = null;
  selectedIterationId = '';
  findingPage: ResearchFindingPage | null = null;
  findingDetail: ResearchFindingDetail | null = null;
  findingCategories: Array<{ key: string; label: string }> = [];
  findingSearch = '';
  findingCategory = '';
  findingType: ResearchFindingType | '' = '';
  findingConfidence: 'HIGH' | 'MEDIUM' | 'LOW' | 'UNKNOWN' | '' = '';
  findingReviewStatus: ResearchReviewStatus | '' = '';
  findingSortBy: 'created_at' | 'title' | 'category' | 'confidence_level' | 'review_status' = 'created_at';
  findingSortOrder: 'asc' | 'desc' = 'desc';
  findingLimit = 10;
  findingOffset = 0;
  findingLoading = false;
  findingError = '';
  selectedFindingIds = new Set<string>();
  bulkDecision: ResearchReviewStatus = 'ACCEPTED';
  bulkNote = '';
  bulkPreview: any = null;
  bulkApplying = false;
  conflicts: any[] = [];
  conflictNote = '';
  compareFromIterationId = '';
  compareToIterationId = '';
  comparison: any = null;
  comparisonLoading = false;
  comparisonError = '';

  readonly templates = [
    {
      label: 'Competitor comparison',
      objective: 'Compare the selected competitors’ products, positioning and strengths. Identify gaps in the evidence.',
      focus: ['Products and Services', 'Market positioning', 'Strengths and weaknesses'],
    },
    {
      label: 'Buyer research',
      objective: 'Identify likely buyers, the problems they face and which offerings address them. Separate evidence from assumptions.',
      focus: ['Target audience', 'Products and Services', 'Business model'],
    },
    {
      label: 'Pricing review',
      objective: 'Compare published prices, packages and offers. Flag missing prices and differences in billing periods.',
      focus: ['Pricing and Offers', 'Products and Services', 'Business model'],
    },
    {
      label: 'Content strategy',
      objective: 'Identify recurring content themes, audiences and channels. Suggest three topics to test using the available evidence.',
      focus: ['Content patterns', 'Marketing strategy', 'Target audience'],
    },
  ];
  historySearch = '';
  historyStatus = '';
  historyGroup = 0;
  readonly historyGroups = [
    { label: 'All jobs', statuses: [] },
    { label: 'In progress', statuses: ['QUEUED', 'RUNNING'] },
    { label: 'Needs action', statuses: ['PLANNED', 'WAITING_APPROVAL', 'PAUSED', 'FAILED', 'PARTIAL'] },
    { label: 'Completed', statuses: ['COMPLETED'] },
  ];

  get filteredJobs(): ResearchJob[] {
    const term = this.historySearch.trim().toLowerCase();
    const group = this.historyGroups[this.historyGroup].statuses;
    return this.jobs.filter(item =>
      (!group.length || group.includes(item.status)) &&
      (!this.historyStatus || item.status === this.historyStatus) &&
      [item.objective, item.current_agent, item.provider_name].some(value => value?.toLowerCase().includes(term))
    );
  }

  get jobStatuses(): string[] {
    return [...new Set(this.jobs.map(item => item.status))].sort();
  }

  countJobs(statuses: string[]): number {
    return statuses.length ? this.jobs.filter(job => statuses.includes(job.status)).length : this.jobs.length;
  }

  get sourceCount(): number {
    return this.selectedCompetitorIds.size + this.selectedSourceIds.size;
  }

  applyTemplate(template: (typeof this.templates)[number]): void {
    const allowed = new Set(this.options.research_focus.map((item: {key: string}) => item.key));
    const focus = template.focus.filter(key => allowed.has(key));
    if (!focus.length) {
      this.error = 'This template requires focus areas that are unavailable. Choose another template.';
      return;
    }
    this.error = '';
    this.brief.begin();
    this.objective = template.objective;
    this.selectedFocus = new Set(focus);
  }

  objective = '';
  instagramUsername = '';
  redditProvider = '';
  redditQuery = '';
  subreddit = '';
  redditOnly = false;

  resetReddit(): void {
    this.redditProvider = '';
    this.redditQuery = '';
    this.subreddit = '';
    this.redditOnly = false;
  }

  get redditChoices(): Array<{key: string; label: string; reason: string; available: boolean}> {
    return this.options.reddit_providers || [];
  }
  companyContextId = '';
  selectedCompetitorIds = new Set<string>();
  selectedSourceIds = new Set<string>();
  selectedFocus = new Set<string>(['Company overview', 'Market positioning']);
  geographicTier: 'LOCAL' | 'CITY' | 'STATE' | 'NATIONAL' | 'GLOBAL' = 'NATIONAL';
  country = '';
  state = '';
  city = '';
  constraintsText = '';
  requireApproval = false;

  ngOnInit(): void {
    this.routeSubscription = this.route.paramMap.subscribe((params) => {
      const jobId = params.get('id');
      if (jobId) {
        this.loadJob(jobId);
      } else {
        this.job = null;
        this.iterationDetail = null;
        this.findingPage = null;
        this.findingDetail = null;
        this.conflicts = [];
        this.comparison = null;
        this.stopPolling();
        this.loadCenter();
      }
    });
  }

  onFindingFiltersChanged(): void {
    this.findingOffset = 0;
    this.selectedFindingIds.clear();
    this.bulkPreview = null;
    this.loadFindings();
  }

  loadFindings(silent = false): void {
    if (!this.job || !this.selectedIterationId) return;
    const jobId = this.job.id;
    const iterId = this.selectedIterationId;
    const reqId = ++this.findingsRequestId;
    if (!silent) {
      this.findingLoading = true;
      this.findingError = '';
    }
    this.api
      .listResearchFindings(jobId, {
        iteration_id: iterId,
        search: this.findingSearch.trim() || undefined,
        category: this.findingCategory || undefined,
        finding_type: this.findingType || undefined,
        confidence_level: this.findingConfidence || undefined,
        review_status: this.findingReviewStatus || undefined,
        sort_by: this.findingSortBy,
        sort_order: this.findingSortOrder,
        limit: this.findingLimit,
        offset: this.findingOffset,
      })
      .subscribe({
        next: (page) => {
          if (reqId !== this.findingsRequestId || this.job?.id !== jobId || this.selectedIterationId !== iterId) return;
          this.findingPage = page;
          this.staleFindings = false;
          this.findingCategories = page.categories || this.findingCategories;
          this.findingLoading = false;
          this.cdr.detectChanges();
        },
        error: (error) => {
          if (reqId !== this.findingsRequestId || this.job?.id !== jobId || this.selectedIterationId !== iterId) return;
          this.findingLoading = false;
          if (silent && !this.isLiveJob) this.staleFindings = true;
          if (!silent) this.findingError = this.readError(error);
          this.cdr.detectChanges();
        },
      });
  }

  openFinding(findingId: string): void {
    if (!this.job) return;
    const jobId = this.job.id;
    this.lastOpenedFindingId = findingId;
    this.findingError = '';
    this.api.getResearchFinding(jobId, findingId).subscribe({
      next: (detail) => {
        if (this.job?.id !== jobId) return;
        this.findingDetail = detail;
        this.cdr.detectChanges();
      },
      error: (error) => {
        if (this.job?.id !== jobId) return;
        this.findingError = this.readError(error);
        this.cdr.detectChanges();
      },
    });
  }

  closeFindingDetail(): void {
    const returnId = this.findingDetail?.id || this.lastOpenedFindingId;
    this.findingDetail = null;
    this.cdr.detectChanges();
    if (returnId) {
      const target = document.querySelector<HTMLButtonElement>(`[data-finding-btn="${returnId}"]`);
      target?.focus();
    }
  }

  toggleFindingSelection(findingId: string): void {
    if (this.selectedFindingIds.has(findingId)) this.selectedFindingIds.delete(findingId);
    else this.selectedFindingIds.add(findingId);
    this.bulkPreview = null;
  }

  togglePageFindings(checked: boolean): void {
    for (const finding of this.findingPage?.items || []) {
      if (checked) this.selectedFindingIds.add(finding.id);
      else this.selectedFindingIds.delete(finding.id);
    }
    this.bulkPreview = null;
  }

  previousFindingPage(): void {
    if (this.findingOffset === 0) return;
    this.findingOffset = Math.max(0, this.findingOffset - this.findingLimit);
    this.loadFindings();
  }

  nextFindingPage(): void {
    if (!this.findingPage || this.findingOffset + this.findingLimit >= this.findingPage.total) return;
    this.findingOffset += this.findingLimit;
    this.loadFindings();
  }

  previewBulkReview(): void {
    if (!this.job || this.selectedFindingIds.size === 0) {
      this.findingError = 'Select one or more findings before previewing a bulk review.';
      return;
    }
    this.findingError = '';
    this.api.previewBulkFindingReview(this.job.id, {
      finding_ids: Array.from(this.selectedFindingIds),
      decision: this.bulkDecision,
      note: this.bulkNote.trim() || undefined,
    }).subscribe({
      next: (preview) => {
        this.bulkPreview = preview;
        this.cdr.detectChanges();
      },
      error: (error) => {
        this.findingError = this.readError(error);
        this.cdr.detectChanges();
      },
    });
  }

  async applyBulkReview() {
    if (!this.job || !this.bulkPreview || this.bulkApplying) return;
    if (!await this.requestConfirmation(`Confirm ${this.bulkPreview.decision} for ${this.bulkPreview.count} findings?`, () => [
      this.job?.id, this.selectedIterationId, this.bulkApplying, this.bulkDecision, this.bulkNote,
      this.bulkPreview, JSON.stringify(this.bulkPreview), ...this.selectedFindingIds,
    ])) return;
    this.bulkApplying = true;
    this.api.applyBulkFindingReview(this.job.id, {
      finding_ids: this.bulkPreview.finding_ids,
      decision: this.bulkPreview.decision,
      note: this.bulkNote.trim() || undefined,
      confirmation_token: this.bulkPreview.confirmation_token,
    }).subscribe({
      next: () => {
        this.bulkApplying = false;
        this.bulkPreview = null;
        this.bulkNote = '';
        this.selectedFindingIds.clear();
        this.loadFindings();
        if (this.findingDetail) this.openFinding(this.findingDetail.id);
        this.cdr.detectChanges();
      },
      error: (error) => {
        this.bulkApplying = false;
        this.findingError = this.readError(error);
        this.bulkPreview = null;
        this.cdr.detectChanges();
      },
    });
  }

  reviewConflict(conflictId: string, decision: 'RESOLVED' | 'UNRESOLVED' | 'NEEDS_RESEARCH'): void {
    if (!this.job) return;
    this.api.reviewResearchConflict(this.job.id, conflictId, decision, this.conflictNote.trim() || undefined).subscribe({
      next: () => {
        this.conflictNote = '';
        this.loadConflicts();
        if (this.findingDetail) this.openFinding(this.findingDetail.id);
        this.cdr.detectChanges();
      },
      error: (error) => {
        this.findingError = this.readError(error);
        this.cdr.detectChanges();
      },
    });
  }

  compareIterations(): void {
    if (!this.job || !this.compareFromIterationId || !this.compareToIterationId) return;
    this.comparisonLoading = true;
    this.comparisonError = '';
    this.api.compareResearchIterations(
      this.job.id,
      this.compareFromIterationId,
      this.compareToIterationId,
    ).subscribe({
      next: (result) => {
        this.comparison = result;
        this.comparisonLoading = false;
        this.cdr.detectChanges();
      },
      error: (error) => {
        this.comparisonLoading = false;
        this.comparisonError = this.readError(error);
        this.cdr.detectChanges();
      },
    });
  }

  get findingPageNumber(): number {
    return Math.floor(this.findingOffset / this.findingLimit) + 1;
  }

  get findingPageCount(): number {
    return Math.max(1, Math.ceil((this.findingPage?.total || 0) / this.findingLimit));
  }

  get allPageFindingsSelected(): boolean {
    const items = this.findingPage?.items || [];
    return items.length > 0 && items.every((item) => this.selectedFindingIds.has(item.id));
  }

  categoryLabel(key: string): string {
    return this.findingCategories.find((item) => item.key === key)?.label || key;
  }

  private refreshFindingData(silent = false): void {
    this.loadFindings(silent);
    this.loadConflicts(silent);
    if (!silent || (!this.compareFromIterationId && !this.compareToIterationId)) {
      this.setComparisonDefaults();
    }
  }

  private loadConflicts(silent = false): void {
    if (!this.job || !this.selectedIterationId) return;
    const jobId = this.job.id;
    const iterId = this.selectedIterationId;
    const reqId = ++this.conflictsRequestId;
    this.api.listResearchConflicts(jobId, iterId).subscribe({
      next: (items) => {
        if (reqId !== this.conflictsRequestId || this.job?.id !== jobId || this.selectedIterationId !== iterId) return;
        this.conflicts = items || [];
        this.staleConflicts = false;
        this.cdr.detectChanges();
      },
      error: (error) => {
        if (reqId !== this.conflictsRequestId || this.job?.id !== jobId || this.selectedIterationId !== iterId) return;
        if (silent && !this.isLiveJob) this.staleConflicts = true;
        if (!silent) this.findingError = this.readError(error);
        this.cdr.detectChanges();
      },
    });
  }

  private setComparisonDefaults(): void {
    const iterations = [...(this.job?.iterations || [])].sort(
      (left, right) => left.iteration_number - right.iteration_number,
    );
    if (iterations.length < 2) {
      this.compareFromIterationId = '';
      this.compareToIterationId = '';
      this.comparison = null;
      return;
    }
    const current = iterations.find((item) => item.id === this.selectedIterationId) || iterations[iterations.length - 1];
    const currentIndex = iterations.indexOf(current);
    const previous = iterations[Math.max(0, currentIndex - 1)];
    this.compareFromIterationId = previous.id;
    this.compareToIterationId = current.id;
  }

  ngOnDestroy(): void {
    this.routeSubscription?.unsubscribe();
    this.stopPolling();
  }

  get visibleSources(): any[] {
    return (this.options.sources || []).filter(
      (source: any) => source.company_context_id === this.companyContextId,
    );
  }

  get currentIteration(): any {
    return this.iterationDetail || this.job?.current_iteration_detail || null;
  }

  get instagramReview(): InstagramReviewSnapshot | null {
    if (this.job?.model_name !== 'instagram') return null;
    return this.currentIteration?.tasks?.find((task: any) =>
      task.agent === 'instagram' && task.status === 'COMPLETED' && task.result?.instagram_snapshot,
    )?.result.instagram_snapshot ?? null;
  }

  get postAnalysisReport(): PostAnalysisReport | null {
    return this.currentIteration?.tasks?.find((task: any) =>
      task.agent === 'social_post_analyst' && task.status === 'COMPLETED' && task.result?.post_analysis_report,
    )?.result.post_analysis_report ?? null;
  }

  openInstagramCollection(jobId: string): void {
    void this.router.navigate(['/research', jobId]);
  }

  get isSimulated(): boolean {
    return this.job?.provider_mode === 'DETERMINISTIC_FAKE'
      || this.currentIteration?.provider_mode === 'DETERMINISTIC_FAKE'
      || !!this.currentIteration?.result?.is_simulated
      || (this.currentIteration?.tasks || []).some((task: any) => task.result?.is_simulated)
      || (this.currentIteration?.findings || []).some((finding: any) => finding.is_simulated);
  }

  get canPause(): boolean {
    return this.job?.status === 'RUNNING';
  }

  get canResume(): boolean {
    return this.job?.status === 'PAUSED';
  }

  get canStop(): boolean {
    return !!this.job && ['PLANNED', 'QUEUED', 'RUNNING', 'PAUSED', 'WAITING_APPROVAL'].includes(this.job.status);
  }

  retryLoad(): void {
    const id = this.route.snapshot.paramMap.get('id');
    if (id) this.loadJob(id);
    else this.loadCenter();
  }

  loadCenter(): void {
    this.loadFailed = false;
    this.loading = true;
    this.error = '';
    forkJoin({
      options: this.api.getResearchOptions(),
      jobs: this.api.listResearchJobs(),
    }).subscribe({
      next: ({ options, jobs }) => {
        this.options = options || this.options;
        this.findingCategories = options?.finding_categories || this.findingCategories;
        this.jobs = jobs || [];
        if (!this.jobStatuses.includes(this.historyStatus)) this.historyStatus = '';
        const focusKeys = new Set(this.options.research_focus.map((item: {key: string}) => item.key));
        this.selectedFocus = new Set([...this.selectedFocus].filter(key => focusKeys.has(key)));
        this.loading = false;
        this.cdr.detectChanges();
      },
      error: (error) => {
        this.loading = false;
        this.loadFailed = true;
        this.error = this.readError(error);
        this.cdr.detectChanges();
      },
    });
  }

  loadJob(jobId: string): void {
    this.staleFindings = this.staleConflicts = false;
    this.loadFailed = false;
    this.loading = true;
    this.error = '';
    this.stopPolling();
    const reqVersion = this.pollVersion;
    this.api.getResearchJob(jobId).subscribe({
      next: (job) => {
        if (reqVersion !== this.pollVersion) return;
        this.job = job;
        this.lastAnnouncedStatus = job.status;
        this.statusAnnouncement = '';
        this.jobs = [job, ...this.jobs.filter((item) => item.id !== job.id)];
        this.selectedIterationId = job.current_iteration_detail?.id || '';
        this.iterationDetail = job.current_iteration_detail || null;
        this.setComparisonDefaults();
        this.refreshFindingData();
        this.loading = false;
        this.syncPolling();
        this.cdr.detectChanges();
      },
      error: (error) => {
        if (reqVersion !== this.pollVersion) return;
        this.loading = false;
        this.loadFailed = true;
        this.error = this.readError(error);
        this.stopPolling();
        this.cdr.detectChanges();
      },
    });
  }

  createPlan(): void {
    this.error = '';
    const objective = this.objective.trim();
    if (objective.length < 8) {
      this.error = 'Describe the research objective in at least 8 characters.';
      return;
    }
    const competitorIds = Array.from(this.selectedCompetitorIds);
    const sourceIds = Array.from(this.selectedSourceIds);
    if (!this.companyContextId && !competitorIds.length) {
      this.error = 'Select a Company Context or at least one approved competitor.';
      return;
    }
    if (this.sourceCount > 8) {
      this.error = 'Choose up to eight competitors and website sources in total.';
      return;
    }
    const constraints = this.constraintsText.split(/\r?\n/).map(line => line.trim()).filter(Boolean);
    if (constraints.length > 20 || constraints.some(line => line.length > 500)) {
      this.error = 'Use up to 20 constraints, each with 500 characters or fewer.';
      return;
    }
    if (this.selectedFocus.size === 0) {
      this.error = 'Select at least one approved research focus.';
      return;
    }
    const username = this.instagramUsername.trim().replace(/^@/, '');
    if (username && !/^[a-zA-Z0-9._]{1,30}$/.test(username)) {
      this.error = 'Enter an Instagram username such as @brand_name.';
      return;
    }
    const query = this.redditQuery.trim();
    const subreddit = this.subreddit.trim().replace(/^r\//i, '');
    if (this.redditProvider) {
      if (!this.companyContextId || !this.redditChoices.some(p => p.available && p.key === this.redditProvider)) {
        this.error = 'Select a Company Context and an available Reddit provider.';
        return;
      }
      if ((!query && !subreddit) || (subreddit && !/^[a-z0-9_]{2,21}$/i.test(subreddit)) || query.length > 512) {
        this.error = 'Enter a phrase or valid subreddit name (2 to 21 letters, digits or underscores).';
        return;
      }
      if (this.redditOnly && (username || competitorIds.length || sourceIds.length)) {
        this.error = 'Clear other source selections or turn off Reddit-only mode.';
        return;
      }
    }
    const payload = {
      ...(this.redditProvider ? { reddit: {provider: this.redditProvider, query, subreddit, only: this.redditOnly} } : {}),
      objective,
      instagram_username: username || undefined,
      company_context_id: this.companyContextId || null,
      competitor_ids: competitorIds,
      source_ids: sourceIds,
      geographic_scope: {
        tier: this.geographicTier,
        country: this.country.trim() || null,
        state: this.state.trim() || null,
        city: this.city.trim() || null,
      },
      research_focus: Array.from(this.selectedFocus),
      user_constraints: constraints,
      require_approval: this.requireApproval,
    };
    this.submitting = true;
    this.api.createResearchJob(payload).subscribe({
      next: (job) => {
        this.submitting = false;
        this.brief.saved();
        this.submittedBrief = true;
        this.resetReddit();
        this.job = job;
        this.jobs = [job, ...this.jobs.filter((item) => item.id !== job.id)];
        this.selectedIterationId = job.current_iteration_detail?.id || '';
        this.iterationDetail = job.current_iteration_detail || null;
        this.router.navigate(['/research', job.id]);
        this.cdr.detectChanges();
      },
      error: (error) => {
        this.submitting = false;
        this.error = this.readError(error);
        this.cdr.detectChanges();
      },
    });
  }

  confirmPlan(): void {
    if (!this.job) return;
    this.performAction(() => this.api.startResearchJob(this.job!.id));
  }

  pause(): void {
    if (!this.job) return;
    this.performAction(() => this.api.pauseResearchJob(this.job!.id));
  }

  resume(): void {
    if (!this.job) return;
    this.performAction(() => this.api.resumeResearchJob(this.job!.id));
  }

  stop(): void {
    if (!this.job) return;
    this.performAction(() => this.api.stopResearchJob(this.job!.id));
  }

  reanalyze(): void {
    if (!this.job) return;
    this.performAction(() => this.api.reanalyzeResearchJob(this.job!.id));
  }

  approveTask(taskId: string, approved: boolean): void {
    if (!this.job) return;
    this.performAction(() => this.api.approveResearchTask(this.job!.id, taskId, approved));
  }

  retryTask(taskId: string): void {
    if (!this.job) return;
    this.performAction(() => this.api.retryResearchTask(this.job!.id, taskId));
  }

  reviewResult(resultId: string, decision: 'ACCEPTED' | 'REJECTED'): void {
    if (!this.job) return;
    this.performAction(() => this.api.reviewResearchResult(this.job!.id, resultId, decision));
  }

  reviewFinding(findingId: string, decision: 'ACCEPTED' | 'REJECTED'): void {
    this.applyFindingReview(findingId, decision);
  }

  async applyFindingReview(findingId: string, decision: ResearchReviewStatus) {
    if (!this.job) return;
    const finding = this.findingPage?.items.find((item) => item.id === findingId);
    if (
      finding?.review_status === 'ACCEPTED' &&
      decision !== 'ACCEPTED' &&
      !await this.requestConfirmation('This finding was previously accepted. Record the new review decision and preserve its review history?', () => [
        this.job?.id, this.selectedIterationId, this.findingDetail?.id,
        JSON.stringify(this.findingPage?.items.find(item => item.id === findingId)),
        ...this.selectedFindingIds,
      ])
    ) {
      return;
    }
    this.performAction(() => this.api.reviewResearchFinding(this.job!.id, findingId, decision));
  }

  selectIteration(iterationId: string): void {
    if (!this.job || !iterationId || iterationId === this.selectedIterationId) return;
    if (!this.reviews.within(() => this.changeIteration(iterationId))) this.changeIteration(iterationId);
  }
  private changeIteration(iterationId: string) {
    this.staleFindings = this.staleConflicts = false;
    this.bulkNote = this.conflictNote = '';
    this.selectedFindingIds.clear();
    this.selectedIterationId = iterationId;
    this.api.getResearchIteration(this.job.id, iterationId).subscribe({
      next: (detail) => {
        this.iterationDetail = detail;
        this.findingOffset = 0;
        this.refreshFindingData();
        this.cdr.detectChanges();
      },
      error: (error) => {
        this.error = this.readError(error);
        this.cdr.detectChanges();
      },
    });
  }

  openJob(jobId: string): void {
    this.router.navigate(['/research', jobId]);
  }

  backToCenter(): void {
    this.router.navigate(['/research']);
  }

  toggleSelection(target: Set<string>, id: string): void {
    if (target.has(id)) target.delete(id);
    else target.add(id);
  }

  private performAction(action: () => Observable<ResearchJob>): void {
    if (this.busy) return;
    this.busy = true;
    this.error = '';
    action().subscribe({
      next: () => {
        this.busy = false;
        if (this.job) this.loadJob(this.job.id);
        this.cdr.detectChanges();
      },
      error: (error) => {
        this.busy = false;
        this.error = this.readError(error);
        if (this.job) this.loadJob(this.job.id);
        this.cdr.detectChanges();
      },
    });
  }

  private get isLiveJob(): boolean {
    return !!this.job && ['QUEUED', 'RUNNING'].includes(this.job.status);
  }

  private syncPolling(): void {
    if (this.isLiveJob) {
      if (this.pollSubscription) return;
      this.pollSubscription = timer(2500, 2500).subscribe(() => {
        if (this.job) this.refreshJob(this.job.id);
      });
    } else {
      this.stopPolling();
    }
  }

  retryLiveUpdates(): void {
    if (!this.job || this.pollFailure !== 'stopped') return;
    this.pollFailure = 'retrying';
    this.refreshJob(this.job.id);
  }

  private refreshJob(jobId: string): void {
    const version = this.pollVersion;
    this.api.getResearchJob(jobId).subscribe({
      next: (job) => {
        if (version !== this.pollVersion || this.job?.id !== jobId) return;
        if (this.lastAnnouncedStatus && this.lastAnnouncedStatus !== job.status) {
          this.statusAnnouncement = `Research job status changed to ${job.status.replaceAll('_', ' ').toLowerCase()}.`;
        }
        this.lastAnnouncedStatus = job.status;
        this.pollFailure = null;
        this.job = job;
        this.jobs = [job, ...this.jobs.filter((item) => item.id !== job.id)];
        const selected = this.selectedIterationId;
        if (selected && selected !== job.current_iteration_detail?.id) {
          // Findings and conflicts only need the selected ID, even if the detail read fails.
          this.refreshFindingData(true);
          this.api.getResearchIteration(job.id, selected).subscribe({
            next: (detail) => {
              if (version !== this.pollVersion || this.job?.id !== jobId) return;
              if (this.selectedIterationId === selected) this.iterationDetail = detail;
              this.syncPolling();
              this.cdr.detectChanges();
            },
            error: () => {
              if (version !== this.pollVersion || this.job?.id !== jobId) return;
              this.syncPolling();
              this.cdr.detectChanges();
            },
          });
        } else {
          this.selectedIterationId = job.current_iteration_detail?.id || '';
          this.iterationDetail = job.current_iteration_detail || null;
          this.refreshFindingData(true);
          this.syncPolling();
          this.cdr.detectChanges();
        }
      },
      error: () => {
        if (version !== this.pollVersion || this.job?.id !== jobId) return;
        this.stopPolling();
        this.pollFailure = 'stopped';
        this.cdr.detectChanges();
      },
    });
  }

  private stopPolling(): void {
    this.pollFailure = null;
    this.pollVersion++;
    this.pollSubscription?.unsubscribe();
    this.pollSubscription = undefined;
  }

  private readError(error: any): string {
    return requestMessage(error, 'Research request failed.');
  }
}
