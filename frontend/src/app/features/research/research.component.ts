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
import { InstagramReviewComponent, InstagramReviewSnapshot } from './instagram-review.component';
import { PostAnalysisReport, PostAnalysisReportComponent } from './post-analysis-report.component';

@Component({
  selector: 'app-research',
  standalone: true,
  imports: [CommonModule, FormsModule, InstagramReviewComponent, PostAnalysisReportComponent],
  templateUrl: './research.component.html',
  styleUrl: './research.component.scss',
})
export class ResearchComponent implements OnInit, OnDestroy {
  private readonly api = inject(ApiService);
  private readonly cdr = inject(ChangeDetectorRef);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private routeSubscription?: Subscription;
  private pollSubscription?: Subscription;

  loading = true;
  submitting = false;
  busy = false;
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

  objective = '';
  instagramUsername = '';
  companyContextId = '';
  selectedCompetitorIds = new Set<string>();
  selectedSourceIds = new Set<string>();
  selectedFocus = new Set<string>(['Company overview', 'Market positioning']);
  geographicTier: 'LOCAL' | 'CITY' | 'STATE' | 'NATIONAL' = 'NATIONAL';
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

  loadFindings(): void {
    if (!this.job || !this.selectedIterationId) return;
    this.findingLoading = true;
    this.findingError = '';
    this.api
      .listResearchFindings(this.job.id, {
        iteration_id: this.selectedIterationId,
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
          this.findingPage = page;
          this.findingCategories = page.categories || this.findingCategories;
          this.findingLoading = false;
          this.cdr.detectChanges();
        },
        error: (error) => {
          this.findingLoading = false;
          this.findingError = this.readError(error);
          this.cdr.detectChanges();
        },
      });
  }

  openFinding(findingId: string): void {
    if (!this.job) return;
    this.findingError = '';
    this.api.getResearchFinding(this.job.id, findingId).subscribe({
      next: (detail) => {
        this.findingDetail = detail;
        this.cdr.detectChanges();
      },
      error: (error) => {
        this.findingError = this.readError(error);
        this.cdr.detectChanges();
      },
    });
  }

  closeFindingDetail(): void {
    this.findingDetail = null;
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

  applyBulkReview(): void {
    if (!this.job || !this.bulkPreview || this.bulkApplying) return;
    if (!window.confirm(`Confirm ${this.bulkPreview.decision} for ${this.bulkPreview.count} findings?`)) return;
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

  private refreshFindingData(): void {
    this.loadFindings();
    this.loadConflicts();
    this.setComparisonDefaults();
  }

  private loadConflicts(): void {
    if (!this.job || !this.selectedIterationId) return;
    this.api.listResearchConflicts(this.job.id, this.selectedIterationId).subscribe({
      next: (items) => {
        this.conflicts = items || [];
        this.cdr.detectChanges();
      },
      error: (error) => {
        this.findingError = this.readError(error);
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

  loadCenter(): void {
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
        this.loading = false;
        this.cdr.detectChanges();
      },
      error: (error) => {
        this.loading = false;
        this.error = this.readError(error);
        this.cdr.detectChanges();
      },
    });
  }

  loadJob(jobId: string): void {
    this.loading = true;
    this.error = '';
    this.api.getResearchJob(jobId).subscribe({
      next: (job) => {
        this.job = job;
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
        this.loading = false;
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
    if (this.selectedFocus.size === 0) {
      this.error = 'Select at least one approved research focus.';
      return;
    }
    const username = this.instagramUsername.trim().replace(/^@/, '');
    if (username && !/^[a-zA-Z0-9._]{1,30}$/.test(username)) {
      this.error = 'Enter an Instagram username such as @brand_name.';
      return;
    }
    const payload = {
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
      user_constraints: this.constraintsText
        .split(/\r?\n/)
        .map((item) => item.trim())
        .filter(Boolean),
      require_approval: this.requireApproval,
    };
    this.submitting = true;
    this.api.createResearchJob(payload).subscribe({
      next: (job) => {
        this.submitting = false;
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

  applyFindingReview(findingId: string, decision: ResearchReviewStatus): void {
    if (!this.job) return;
    const finding = this.findingPage?.items.find((item) => item.id === findingId);
    if (
      finding?.review_status === 'ACCEPTED' &&
      decision !== 'ACCEPTED' &&
      !window.confirm('This finding was previously accepted. Record the new review decision and preserve its review history?')
    ) {
      return;
    }
    this.performAction(() => this.api.reviewResearchFinding(this.job!.id, findingId, decision));
  }

  selectIteration(iterationId: string): void {
    if (!this.job || !iterationId || iterationId === this.selectedIterationId) return;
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

  private syncPolling(): void {
    if (this.job && ['QUEUED', 'RUNNING'].includes(this.job.status)) {
      if (this.pollSubscription) return;
      this.pollSubscription = timer(2500, 2500).subscribe(() => {
        if (this.job) this.refreshJob(this.job.id);
      });
    } else {
      this.stopPolling();
    }
  }

  private refreshJob(jobId: string): void {
    this.api.getResearchJob(jobId).subscribe({
      next: (job) => {
        this.job = job;
        this.jobs = [job, ...this.jobs.filter((item) => item.id !== job.id)];
        const selected = this.selectedIterationId;
        if (selected && selected !== job.current_iteration_detail?.id) {
          this.api.getResearchIteration(job.id, selected).subscribe({
            next: (detail) => {
              this.iterationDetail = detail;
              this.refreshFindingData();
              this.syncPolling();
              this.cdr.detectChanges();
            },
            error: (error) => {
              this.error = this.readError(error);
              this.cdr.detectChanges();
            },
          });
        } else {
          this.selectedIterationId = job.current_iteration_detail?.id || '';
          this.iterationDetail = job.current_iteration_detail || null;
          this.refreshFindingData();
          this.syncPolling();
          this.cdr.detectChanges();
        }
      },
      error: (error) => {
        this.error = this.readError(error);
        this.stopPolling();
        this.cdr.detectChanges();
      },
    });
  }

  private stopPolling(): void {
    this.pollSubscription?.unsubscribe();
    this.pollSubscription = undefined;
  }

  private readError(error: any): string {
    const detail = error?.error?.detail;
    if (typeof detail === 'string') return detail;
    if (detail?.message) return detail.message;
    return error?.message || 'Research request failed.';
  }
}
