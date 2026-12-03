import { TestBed } from '@angular/core/testing';
import { provideRouter, Routes } from '@angular/router';
import { of } from 'rxjs';

import { ApiService } from '../../core/api.service';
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
      company_contexts: [{ id: 'context-1', name: 'Acme' }],
      sources: [],
      competitors: [{ id: 'competitor-1', name: 'Northwind' }],
      research_focus: [{ key: 'Market positioning', label: 'Market positioning', description: 'Positioning' }],
      finding_categories: [{ key: 'pricing_offers', label: 'Pricing and Offers' }],
      agents: [],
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

  it('loads the Research Center and labels deterministic mode', async () => {
    const fixture = TestBed.createComponent(ResearchComponent);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();

    const element = fixture.nativeElement as HTMLElement;
    expect(element.textContent).toContain('Research Center');
    expect(element.textContent).toContain('Generate research plan');
    expect(element.textContent).toContain('Deterministic mock research mode');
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
});
