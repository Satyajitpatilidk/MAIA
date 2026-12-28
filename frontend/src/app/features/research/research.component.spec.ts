import { TestBed } from '@angular/core/testing';
import { provideRouter, Routes } from '@angular/router';
import { of, throwError } from 'rxjs';

import { ApiService } from '../../core/api.service';
import { RedditPreviewComponent } from './reddit-preview.component';
import { ResearchComponent } from './research.component';

describe('ResearchComponent', () => {
  const routes: Routes = [
    { path: 'research', component: ResearchComponent },
    { path: 'research/:id', component: ResearchComponent },
  ];
  let submittedPayload: any;
  const plannedJob: any = {
    id: 'job-1',
    objective: 'Review approved competitor profiles',
    status: 'PLANNED',
    progress_percent: 0,
    current_iteration: 1,
    provider_mode: 'DETERMINISTIC_FAKE',
    provider_name: 'deterministic_fake',
    model_name: 'deterministic-v1',
    iterations: [{ id: 'iteration-1', iteration_number: 1, status: 'PLANNED' }],
    current_iteration_detail: {
      id: 'iteration-1',
      iteration_number: 1,
      status: 'PLANNED',
      plan_explanation: 'Reader precedes synthesis.',
      limitations: [],
      tasks: [{
        id: 'task-1',
        task_id: 'reader-competitor-1',
        agent: 'reader',
        objective: 'Read selected competitor',
        explanation: 'Read the selected profile.',
        status: 'PENDING',
        dependencies: [],
        parallelizable: true,
        approval_required: false,
      }],
      events: [],
      agent_runs: [],
      findings: [],
      result: null,
    },
  };
  const emptyFindingPage: any = {
    items: [],
    total: 0,
    limit: 10,
    offset: 0,
    iteration_id: 'iteration-1',
    summary: {
      total: 0,
      by_category: {},
      by_finding_type: {},
      by_confidence: {},
      by_review_status: {},
      with_evidence: 0,
      without_evidence: 0,
      with_conflicts: 0,
    },
    categories: [{ key: 'pricing_offers', label: 'Pricing and Offers' }],
  };
  const listResearchFindings = vi.fn().mockReturnValue(of(emptyFindingPage));
  const getResearchFinding = vi.fn().mockReturnValue(of({
    id: 'finding-1',
    title: 'Monthly price',
    statement: 'The monthly plan costs $10.',
    explanation: 'Source excerpt available.',
    category: 'pricing_offers',
    finding_type: 'OBSERVED_FACT',
    confidence_level: 'LOW',
    confidence_explanation: 'Source reliability unknown.',
    evidence_strength: 'LOW',
    independent_source_count: 0,
    review_status: 'PENDING',
    first_observed_at: '2025-01-01T00:00:00Z',
    last_observed_at: '2025-01-01T00:00:00Z',
    created_at: '2025-01-01T00:00:00Z',
    evidence_count: 1,
    conflict_count: 0,
    source_refs: ['competitor:competitor-1'],
    evidence_records: [{
      id: 'evidence-1',
      source_ref: 'competitor:competitor-1',
      source_type: 'competitor_profile',
      source_label: 'Northwind',
      relevant_excerpt: 'Monthly price: $10',
      collected_at: '2025-01-01T00:00:00Z',
      access_status: 'AVAILABLE',
      agent_name: 'reader',
      is_simulated: false,
    }],
    review_history: [],
    related_findings: [],
    conflicts: [],
    legacy_evidence: [],
  }));
  const previewBulkFindingReview = vi.fn().mockReturnValue(of({
    count: 1,
    decision: 'REJECTED',
    finding_ids: ['finding-1'],
    confirmation_token: 'snapshot-token',
  }));
  const reviewResearchConflict = vi.fn().mockReturnValue(of({}));
  const api = {
    getResearchOptions: () => of({
      discovery_provider: { active_discovery_mode: 'MOCK', is_simulated_default: true, notice: 'Simulated discovery is selected.' },
      company_contexts: [{ id: 'context-1', name: 'Acme' }],
      sources: [],
      competitors: [{ id: 'competitor-1', name: 'Northwind' }],
      research_focus: [{ key: 'Market positioning', label: 'Market positioning', description: 'Positioning' }],
      finding_categories: [{ key: 'pricing_offers', label: 'Pricing and Offers' }],
      agents: [],
      reddit_providers: [
        {key: 'native', label: 'Reddit Data API', available: true},
        {key: 'exa', label: 'Exa indexed', available: false, reason: 'Awaiting authorization'},
      ],
    }),
    listResearchJobs: () => of([]),
    createResearchJob: (payload: any) => {
      submittedPayload = payload;
      return of(plannedJob);
    },
    getResearchJob: () => of(plannedJob),
    getResearchIteration: () => of(plannedJob.current_iteration_detail),
    startResearchJob: () => of(plannedJob),
    pauseResearchJob: () => of(plannedJob),
    resumeResearchJob: () => of(plannedJob),
    stopResearchJob: () => of(plannedJob),
    approveResearchTask: () => of(plannedJob),
    retryResearchTask: () => of(plannedJob),
    reanalyzeResearchJob: () => of(plannedJob),
    reviewResearchResult: () => of({}),
    reviewResearchFinding: () => of({}),
    listResearchFindings,
    getResearchFinding,
    listResearchConflicts: () => of([]),
    reviewResearchConflict,
    previewBulkFindingReview,
    applyBulkFindingReview: () => of({}),
    compareResearchIterations: () => of({}),
  };

  beforeEach(async () => {
    submittedPayload = null;
    listResearchFindings.mockClear();
    getResearchFinding.mockClear();
    previewBulkFindingReview.mockClear();
    reviewResearchConflict.mockClear();
    await TestBed.configureTestingModule({
      imports: [ResearchComponent],
      providers: [
        provideRouter(routes),
        { provide: ApiService, useValue: api },
      ],
    }).compileComponents();
  });

  it.each(['only', 'mixed', 'off'])('keeps Reddit optional in %s plans', mode => {
    const fixture = TestBed.createComponent(ResearchComponent);
    fixture.detectChanges();
    const view = fixture.componentInstance;
    const root = fixture.nativeElement as HTMLElement;
    const company = root.querySelector('option[value="context-1"]')!.parentElement as HTMLSelectElement;
    company.value = 'context-1';
    company.dispatchEvent(new Event('change'));
    view.objective = 'Compare products and pricing';
    fixture.detectChanges();
    expect(root.textContent).toContain('Approved website sources');
    expect(root.textContent).toContain('Instagram username');
    expect(root.textContent).toContain('Awaiting authorization');
    const select = root.querySelector('option[value="native"]')!.parentElement as HTMLSelectElement;
    expect(select.querySelector('option[value="exa"]')).toBeNull();
    expect(view.redditProvider).toBe('');
    select.value = 'native';
    select.dispatchEvent(new Event('change'));
    view.redditQuery = 'ERP';
    view.subreddit = 'r/manufacturing';
    view.redditOnly = mode === 'only';
    if (mode === 'mixed') view.selectedCompetitorIds.add('competitor-1');
    if (mode === 'off') {
      select.value = '';
      select.dispatchEvent(new Event('change'));
    }
    view.createPlan();
    expect(submittedPayload.reddit).toEqual(mode === 'off' ? undefined :
      {provider: 'native', query: 'ERP', subreddit: 'manufacturing', only: mode === 'only'});
    expect(submittedPayload.competitor_ids).toEqual(mode === 'mixed' ? ['competitor-1'] : []);
  });

  it('renders a temporary discussion link and clears the sample and replies', () => {
    const clear = vi.fn(() => of(undefined));
    const item = {ref: 't3_a', title: 'Product discussion', url: 'https://www.reddit.com/comments/a/'};
    Object.assign(api, {
      redditPreview: (_job: string, _iteration: string, post?: string) => of({
        expires: Date.now() / 1000 + 60, provider: 'native', coverage: 'Partial sample',
        items: post ? [{...item, ref: 't1_b', parent: post, body: 'Reply text'}] : [item],
      }),
      clearRedditPreview: clear,
    });
    const fixture = TestBed.createComponent(RedditPreviewComponent);
    fixture.componentRef.setInput('job', 'job');
    fixture.componentRef.setInput('iteration', 'iteration');
    fixture.detectChanges();
    const root = fixture.nativeElement as HTMLElement;
    expect(root.querySelector('a')?.href).toBe(item.url);
    fixture.componentInstance.load(item.ref);
    fixture.detectChanges();
    expect(root.textContent).toContain('Reply text');
    fixture.componentInstance.clear();
    fixture.detectChanges();
    expect(clear).toHaveBeenCalledWith('job', 'iteration');
    expect(root.textContent).not.toContain('Reply text');
    expect(root.querySelector('a')).toBeNull();
  });

  it('loads the Research Center and labels deterministic mode', async () => {
    const fixture = TestBed.createComponent(ResearchComponent);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();

    const element = fixture.nativeElement as HTMLElement;
    expect(element.textContent).toContain('Research Center');
    expect(element.textContent).toContain('Generate research plan');
    expect(element.textContent).toContain('Simulated discovery is selected.');
  });

  it('uses only approved focus keys and preserves the selected company when applying a template', () => {
    const fixture = TestBed.createComponent(ResearchComponent);
    fixture.detectChanges();
    const component = fixture.componentInstance;
    component.companyContextId = 'context-1';
    component.applyTemplate(component.templates[0]);
    expect([...component.selectedFocus]).toEqual(['Market positioning']);
    expect(component.objective).toContain('competitors');
    expect(component.companyContextId).toBe('context-1');
    expect(submittedPayload).toBeNull();
  });

  it('combines history filters and blocks oversized scopes', () => {
    const fixture = TestBed.createComponent(ResearchComponent);
    fixture.detectChanges();
    const component = fixture.componentInstance;
    component.jobs = [plannedJob, {...plannedJob, id: 'job-2', status: 'RUNNING'}];
    component.historyGroup = 2;
    component.historySearch = 'COMPETITOR';
    expect(component.filteredJobs).toEqual([plannedJob]);
    component.historyGroup = 0;
    component.historyStatus = 'RUNNING';
    expect(component.filteredJobs[0].id).toBe('job-2');
    component.objective = plannedJob.objective;
    component.selectedCompetitorIds = new Set(Array.from({length: 9}, (_, i) => String(i)));
    component.createPlan();
    expect(component.error).toContain('eight');
    expect(submittedPayload).toBeNull();
  });

  it('labels simulated standalone agent output even when it bypasses the planner', () => {
    const component = TestBed.createComponent(ResearchComponent).componentInstance;
    component.job = { ...plannedJob, provider_mode: 'DIRECT_AGENT' };
    component.iterationDetail = {
      ...plannedJob.current_iteration_detail,
      provider_mode: 'DIRECT_AGENT',
      tasks: [{ result: { is_simulated: true } }],
    };

    expect(component.isSimulated).toBe(true);
  });

  it('submits the selected scope and displays the generated plan', async () => {
    const fixture = TestBed.createComponent(ResearchComponent);
    fixture.detectChanges();
    await fixture.whenStable();
    const component = fixture.componentInstance;
    component.objective = 'Review approved competitor profiles';
    component.selectedCompetitorIds.add('competitor-1');
    component.selectedFocus.add('Market positioning');
    component.createPlan();
    await fixture.whenStable();
    fixture.detectChanges();

    expect(submittedPayload.competitor_ids).toEqual(['competitor-1']);
    expect(submittedPayload.research_focus).toContain('Market positioning');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Confirm plan & start');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Reader precedes synthesis.');
  });

  it('applies structured finding filters through the API', async () => {
    const fixture = TestBed.createComponent(ResearchComponent);
    const component = fixture.componentInstance;
    component.job = plannedJob;
    component.selectedIterationId = 'iteration-1';
    component.findingSearch = 'monthly price';
    component.findingCategory = 'pricing_offers';
    component.findingType = 'OBSERVED_FACT';
    component.findingConfidence = 'LOW';
    component.findingReviewStatus = 'PENDING';
    component.findingOffset = 20;

    component.onFindingFiltersChanged();
    await fixture.whenStable();

    expect(component.findingOffset).toBe(0);
    expect(listResearchFindings).toHaveBeenCalledWith('job-1', expect.objectContaining({
      iteration_id: 'iteration-1',
      search: 'monthly price',
      category: 'pricing_offers',
      finding_type: 'OBSERVED_FACT',
      confidence_level: 'LOW',
      review_status: 'PENDING',
      offset: 0,
    }));
  });

  it('opens the provenance and evidence detail panel', async () => {
    const fixture = TestBed.createComponent(ResearchComponent);
    fixture.detectChanges();
    await fixture.whenStable();
    const component = fixture.componentInstance;
    component.job = plannedJob;
    component.loading = false;
    component.iterationDetail = plannedJob.current_iteration_detail;
    component.openFinding('finding-1');
    await fixture.whenStable();
    fixture.detectChanges();

    expect(getResearchFinding).toHaveBeenCalledWith('job-1', 'finding-1');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Monthly price: $10');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Northwind');
  });

  it('previews bulk review before applying the selected decision', () => {
    const component = TestBed.createComponent(ResearchComponent).componentInstance;
    component.job = plannedJob;
    component.selectedFindingIds.add('finding-1');
    component.bulkDecision = 'REJECTED';
    component.bulkNote = 'Evidence does not support the claim';
    component.previewBulkReview();

    expect(previewBulkFindingReview).toHaveBeenCalledWith('job-1', {
      finding_ids: ['finding-1'],
      decision: 'REJECTED',
      note: 'Evidence does not support the claim',
    });
  });

  it('sends explicit conflict review decisions', () => {
    const component = TestBed.createComponent(ResearchComponent).componentInstance;
    component.job = plannedJob;
    component.conflictNote = 'Check both saved claims';
    component.reviewConflict('conflict-1', 'NEEDS_RESEARCH');

    expect(reviewResearchConflict).toHaveBeenCalledWith(
      'job-1',
      'conflict-1',
      'NEEDS_RESEARCH',
      'Check both saved claims',
    );
  });

  it('keeps draft notes, filters, comparison choices and findingLoading untouched during silent polling', () => {
    vi.useFakeTimers();
    const origGet = api.getResearchJob;
    try {
      const running = {
        ...plannedJob,
        status: 'RUNNING',
        progress_percent: 30,
        iterations: [
          { id: 'iter-0', iteration_number: 1, status: 'COMPLETED' },
          { id: 'iteration-1', iteration_number: 2, status: 'RUNNING' },
        ],
      };
      let pollCount = 0;
      api.getResearchJob = vi.fn().mockImplementation(() => {
        pollCount++;
        if (pollCount === 1) return of(running);
        if (pollCount === 2) return of({ ...running, progress_percent: 65 });
        return of({ ...running, status: 'COMPLETED', progress_percent: 100 });
      });
      const fixture = TestBed.createComponent(ResearchComponent);
      fixture.detectChanges();
      const component = fixture.componentInstance;
      component.loadJob('job-1');
      component.bulkNote = 'Keep this note';
      component.conflictNote = 'Keep conflict note';
      component.findingSearch = 'pricing';
      component.selectedFindingIds.add('finding-1');
      component.compareFromIterationId = 'iter-0';
      component.compareToIterationId = 'iter-1';
      expect(component.statusAnnouncement).toBe('');

      vi.advanceTimersByTime(2500);
      expect(component.job?.progress_percent).toBe(65);
      expect(component.findingLoading).toBe(false);
      expect(component.statusAnnouncement).toBe('');
      expect(component.bulkNote).toBe('Keep this note');
      expect(component.conflictNote).toBe('Keep conflict note');
      expect(component.findingSearch).toBe('pricing');
      expect(component.selectedFindingIds.has('finding-1')).toBe(true);
      expect(component.compareFromIterationId).toBe('iter-0');
      expect(component.compareToIterationId).toBe('iter-1');

      vi.advanceTimersByTime(2500);
      expect(component.job?.status).toBe('COMPLETED');
      expect(component.statusAnnouncement).toBe('Research job status changed to completed.');
      fixture.destroy();
    } finally {
      api.getResearchJob = origGet;
      vi.useRealTimers();
    }
  });

  it('restores focus to the finding trigger button when closing finding detail', async () => {
    const fixture = TestBed.createComponent(ResearchComponent);
    document.body.appendChild(fixture.nativeElement);
    try {
      fixture.detectChanges();
      await fixture.whenStable();
      const component = fixture.componentInstance;
      component.job = plannedJob;
      component.loading = false;
      component.iterationDetail = plannedJob.current_iteration_detail;
      component.findingPage = {
        ...emptyFindingPage,
        total: 1,
        items: [{
          id: 'finding-1',
          title: 'Monthly price',
          statement: 'The monthly plan costs $10.',
          category: 'pricing_offers',
          finding_type: 'OBSERVED_FACT',
          confidence_level: 'LOW',
          confidence_explanation: 'Source reliability unknown.',
          review_status: 'PENDING',
          evidence_count: 1,
          conflict_count: 0,
          first_observed_at: '2025-01-01T00:00:00Z',
          is_simulated: false,
        }],
      };
      fixture.detectChanges();
      component.openFinding('finding-1');
      await fixture.whenStable();
      fixture.detectChanges();
      const trigger = fixture.nativeElement.querySelector('[data-finding-btn="finding-1"]') as HTMLButtonElement;
      expect(trigger).not.toBeNull();
      expect(trigger.getAttribute('aria-current')).toBe('true');
      component.closeFindingDetail();
      expect(component.findingDetail).toBeNull();
      expect(document.activeElement).toBe(trigger);
    } finally {
      fixture.nativeElement.remove();
      fixture.destroy();
    }
  });

  it('ignores silent findings refresh errors without wiping findings or clearing unrelated errors', () => {
    const fixture = TestBed.createComponent(ResearchComponent);
    fixture.detectChanges();
    const component = fixture.componentInstance;
    const existingPage = {
      ...emptyFindingPage,
      total: 1,
      items: [{
        id: 'finding-1',
        title: 'Kept finding',
        statement: 'Still visible.',
        category: 'pricing_offers',
        finding_type: 'OBSERVED_FACT',
        confidence_level: 'LOW',
        confidence_explanation: 'Fixture.',
        review_status: 'PENDING',
        evidence_count: 1,
        conflict_count: 0,
        first_observed_at: '2025-01-01T00:00:00Z',
        is_simulated: false,
      }],
    };
    component.job = plannedJob;
    component.selectedIterationId = 'iteration-1';
    component.findingPage = existingPage;

    listResearchFindings
      .mockReturnValueOnce(throwError(() => ({ status: 503 })))
      .mockReturnValueOnce(of(existingPage));

    component.loadFindings(true);
    expect(component.findingError).toBe('');
    expect(component.findingPage).toBe(existingPage);
    expect(component.findingLoading).toBe(false);

    component.loadFindings(true);
    expect(component.findingError).toBe('');
    expect(component.findingPage).toBe(existingPage);

    // A later successful silent refresh must not clear an unrelated error (e.g. failed bulk review).
    component.findingError = 'Bulk review failed.';
    listResearchFindings.mockReturnValueOnce(of(existingPage));
    component.loadFindings(true);
    expect(component.findingError).toBe('Bulk review failed.');
    listResearchFindings.mockReturnValueOnce(throwError(() => ({ status: 503 })));
    component.loadFindings();
    expect(component.findingError).toBe('Research request failed.');
    fixture.destroy();
  });

  it('keeps the selected detail on an iteration error and retries on the next poll', () => {
    vi.useFakeTimers();
    const fixture = TestBed.createComponent(ResearchComponent);
    try {
      fixture.detectChanges();
      const component = fixture.componentInstance;
      const running = { ...plannedJob, status: 'RUNNING' };
      const nextIteration = { ...plannedJob.current_iteration_detail, id: 'iteration-2' };
      const unavailable = throwError(() => ({ status: 503 }));
      vi.spyOn(api, 'getResearchJob')
        .mockReturnValueOnce(of(running))
        .mockReturnValueOnce(of({ ...running, current_iteration_detail: nextIteration }))
        .mockReturnValueOnce(of({ ...running, current_iteration_detail: nextIteration }));
      const recovered = { ...running.current_iteration_detail, status: 'COMPLETED' };
      const iteration = vi.spyOn(api, 'getResearchIteration')
        .mockReturnValueOnce(unavailable)
        .mockReturnValueOnce(of(recovered));
      component.loadJob(running.id);
      const detail = component.iterationDetail;
      const page = component.findingPage;

      vi.advanceTimersByTime(2500);
      expect(iteration).toHaveBeenCalledWith(running.id, 'iteration-1');
      expect(fixture.nativeElement.textContent).not.toContain('Live updates stopped');
      expect(component.error).toBe('');
      expect(component.iterationDetail).toBe(detail);
      expect(component.findingPage).toBe(page);

      component.error = 'Action failed.';
      vi.advanceTimersByTime(2500);
      expect(component.error).toBe('Action failed.');
      expect(component.iterationDetail).toBe(recovered);
      expect(iteration).toHaveBeenCalledTimes(2);
    } finally {
      fixture.destroy();
      vi.restoreAllMocks();
      vi.useRealTimers();
    }
  });

  it.each(['current', 'previous'])('loads final findings for the %s iteration on Retry after completion while disconnected', (selection) => {
    vi.useFakeTimers();
    const fixture = TestBed.createComponent(ResearchComponent);
    try {
      fixture.detectChanges();
      const component = fixture.componentInstance;
      const running = { ...plannedJob, status: 'RUNNING' };
      const finalDetail = { ...running.current_iteration_detail, status: 'COMPLETED' };
      const current = selection === 'current' ? finalDetail : { ...finalDetail, id: 'iteration-2' };
      const iteration = vi.spyOn(api, 'getResearchIteration').mockReturnValue(of(finalDetail));
      const read = vi.spyOn(api, 'getResearchJob')
        .mockReturnValueOnce(of(running))
        .mockReturnValueOnce(throwError(() => ({ status: 503 })))
        .mockReturnValueOnce(of({ ...running, status: 'COMPLETED', current_iteration_detail: current }));
      const conflicts = vi.spyOn(api, 'listResearchConflicts');
      component.loadJob(running.id);
      component.findingSearch = 'pricing';
      component.findingCategory = 'pricing_offers';
      component.selectedFindingIds.add('finding-1');
      component.bulkNote = 'Keep this draft';
      component.findingError = 'Bulk review failed.';
      component.error = 'Action failed.';
      vi.advanceTimersByTime(2500);
      expect(component.pollFailure).toBe('stopped');

      const finalPage = {
        ...emptyFindingPage,
        total: 1,
        items: [{
          id: 'finding-1', title: 'Final pricing', statement: 'Price confirmed.',
          category: 'pricing_offers', finding_type: 'OBSERVED_FACT', confidence_level: 'HIGH',
          review_status: 'PENDING', evidence_count: 1, conflict_count: 0,
          first_observed_at: '2025-01-01T00:00:00Z',
        }],
      };
      listResearchFindings.mockReturnValueOnce(of(finalPage));
      component.retryLiveUpdates();
      expect(component.job?.status).toBe('COMPLETED');
      expect(component.findingPage).toBe(finalPage);
      expect(fixture.nativeElement.textContent).toContain('Final pricing');
      expect(component.iterationDetail).toBe(finalDetail);
      expect(iteration).toHaveBeenCalledTimes(selection === 'current' ? 0 : 1);
      expect(component.selectedIterationId).toBe('iteration-1');
      expect(conflicts).toHaveBeenCalledTimes(2);
      expect(listResearchFindings).toHaveBeenLastCalledWith(running.id, expect.objectContaining({
        iteration_id: 'iteration-1', search: 'pricing', category: 'pricing_offers',
      }));
      expect(component.selectedFindingIds.has('finding-1')).toBe(true);
      expect(component.bulkNote).toBe('Keep this draft');
      expect(component.error).toBe('Action failed.');
      expect(component.findingError).toBe('Bulk review failed.');
      expect(component.pollFailure).toBeNull();
      vi.advanceTimersByTime(7500);
      expect(read).toHaveBeenCalledTimes(3);
    } finally {
      fixture.destroy();
      vi.restoreAllMocks();
      vi.useRealTimers();
    }
  });

  it.each(['findings', 'conflicts', 'both'])('offers a read-only Retry when final %s fail', (failed) => {
    vi.useFakeTimers();
    const fixture = TestBed.createComponent(ResearchComponent);
    try {
      fixture.detectChanges();
      const component = fixture.componentInstance;
      const jobs = vi.spyOn(api, 'getResearchJob')
        .mockReturnValueOnce(of({ ...plannedJob, status: 'RUNNING' }))
        .mockReturnValueOnce(of({ ...plannedJob, status: 'COMPLETED' }));
      const conflicts = vi.spyOn(api, 'listResearchConflicts');
      component.loadJob(plannedJob.id);
      component.bulkNote = 'Draft';
      component.findingError = 'Bulk review failed.';
      const unavailable = throwError(() => ({ status: 503 }));
      if (failed !== 'conflicts') listResearchFindings.mockReturnValueOnce(unavailable);
      if (failed !== 'findings') conflicts.mockReturnValueOnce(unavailable);
      vi.advanceTimersByTime(2500);
      const root: HTMLElement = fixture.nativeElement;
      expect(root.textContent).toContain('Results may be out of date');
      root.querySelector<HTMLButtonElement>('[role="alert"] button')!.click();
      expect(root.textContent).not.toContain('Results may be out of date');
      expect(component.bulkNote).toBe('Draft');
      expect(component.findingError).toBe('Bulk review failed.');
      expect(listResearchFindings).toHaveBeenCalledTimes(failed === 'conflicts' ? 2 : 3);
      expect(conflicts).toHaveBeenCalledTimes(failed === 'findings' ? 2 : 3);
      vi.advanceTimersByTime(5000);
      expect(jobs).toHaveBeenCalledTimes(2);
    } finally {
      fixture.destroy();
      vi.restoreAllMocks();
      vi.useRealTimers();
    }
  });

  it('shows stopped live updates and refreshes findings and conflicts before resuming polling', () => {
    vi.useFakeTimers();
    const fixture = TestBed.createComponent(ResearchComponent);
    try {
      fixture.detectChanges();
      const component = fixture.componentInstance;
      const running = { ...plannedJob, status: 'RUNNING' };
      const unavailable = throwError(() => ({ status: 503 }));
      const read = vi.spyOn(api, 'getResearchJob')
        .mockReturnValueOnce(of(running))
        .mockReturnValueOnce(unavailable)
        .mockReturnValueOnce(unavailable)
        .mockReturnValueOnce(of({ ...running, progress_percent: 60 }))
        .mockReturnValueOnce(of({ ...running, progress_percent: 75 }));
      const conflicts = vi.spyOn(api, 'listResearchConflicts');
      const iteration = vi.spyOn(api, 'getResearchIteration');
      component.loadJob(running.id);
      const page = component.findingPage;
      component.error = 'Action failed.';
      component.findingError = 'Bulk review failed.';
      component.bulkNote = 'Keep this draft';
      component.findingSearch = 'pricing';
      const root: HTMLElement = fixture.nativeElement;
      const retry = () => root.querySelector<HTMLButtonElement>('[role="alert"] button');

      vi.advanceTimersByTime(7500);
      expect(read).toHaveBeenCalledTimes(2);
      expect(root.textContent).toContain('Live updates stopped');
      expect(retry()?.textContent?.trim()).toBe('Retry');
      retry()!.click();
      expect(read).toHaveBeenCalledTimes(3);
      expect(root.textContent).toContain('Live updates stopped');
      expect(listResearchFindings).toHaveBeenCalledTimes(1);
      expect(conflicts).toHaveBeenCalledTimes(1);
      retry()!.click();
      expect(read).toHaveBeenCalledTimes(4);
      expect(read).toHaveBeenLastCalledWith(running.id);
      expect(root.textContent).not.toContain('Live updates stopped');
      expect(component.job?.progress_percent).toBe(60);
      expect(iteration).not.toHaveBeenCalled();
      expect(listResearchFindings).toHaveBeenCalledTimes(2);
      expect(conflicts).toHaveBeenCalledTimes(2);
      expect(component.findingPage).toBe(page);
      expect(component.error).toBe('Action failed.');
      expect(component.findingError).toBe('Bulk review failed.');
      expect(component.bulkNote).toBe('Keep this draft');
      expect(component.findingSearch).toBe('pricing');

      vi.advanceTimersByTime(2500);
      expect(read).toHaveBeenCalledTimes(5);
      expect(component.job?.progress_percent).toBe(75);
      expect(component.findingError).toBe('Bulk review failed.');
    } finally {
      fixture.destroy();
      vi.restoreAllMocks();
      vi.useRealTimers();
    }
  });
});
