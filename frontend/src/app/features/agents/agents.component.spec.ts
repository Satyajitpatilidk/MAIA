import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, provideRouter, Router } from '@angular/router';
import { of } from 'rxjs';

import { ApiService } from '../../core/api.service';
import { AgentsComponent } from './agents.component';

describe('AgentsComponent', () => {
  const runResearchAgent = vi.fn().mockReturnValue(of({ id: 'job-1' }));
  let routeParams: Record<string, string> = {};
  let approvedCrawlUrls = [{ id: 'url-1', url: 'https://northwind.example' }];
  let instagramAvailable = true;
  let savedInstagramUsername = 'northwind_co';
  const instagramSuggestions = [{
    username: 'northwind_public',
    profile_url: 'https://www.instagram.com/northwind_public/',
    title: 'Northwind Official',
    evidence: 'Northwind company website links to this account.',
  }];
  const suggestCompetitorInstagramAccounts = vi.fn().mockReturnValue(of({ items: instagramSuggestions }));
  const updateCompetitor = vi.fn().mockImplementation((_id, payload) => of({ profile: payload.profile }));
  const api = {
    listResearchAgents: () => of([
      {
        name: 'reader',
        responsibility: 'Read selected approved research sources.',
        available: true,
        optional: false,
        dependencies: [],
        timeout_seconds: 30,
        max_retries: 1,
        independent_run_supported: true,
      },
      {
        name: 'crawler',
        responsibility: 'Fetch explicitly approved websites.',
        available: true,
        optional: false,
        dependencies: [],
        timeout_seconds: 30,
        max_retries: 1,
        independent_run_supported: true,
      },
      {
        name: 'discover',
        responsibility: 'Find potential competitors.',
        available: true,
        optional: true,
        dependencies: [],
        timeout_seconds: 30,
        max_retries: 1,
        independent_run_supported: true,
      },
      {
        name: 'instagram',
        responsibility: 'Read authorized Instagram account data.',
        available: instagramAvailable,
        reason: instagramAvailable ? null : 'Meta is not active.',
        optional: true,
        dependencies: [],
        timeout_seconds: 30,
        max_retries: 1,
        independent_run_supported: true,
      },
      {
        name: 'social_post_analyst',
        responsibility: 'Analyze Instagram posts.',
        available: true,
        optional: true,
        dependencies: ['instagram'],
        timeout_seconds: 30,
        max_retries: 1,
        independent_run_supported: true,
      },
    ]),
    getResearchOptions: () => of({
      company_contexts: [{ id: 'context-1', name: 'Acme' }],
      sources: [],
      competitors: [{ id: 'competitor-1', name: 'Northwind', company_context_id: 'context-1', instagram_username: savedInstagramUsername, approved_crawl_urls: approvedCrawlUrls }],
      research_focus: [
        { key: 'Market positioning', label: 'Market positioning' },
        { key: 'Company overview', label: 'Company overview' },
        { key: 'Products and Services', label: 'Products and Services' },
        { key: 'Social media strategy', label: 'Social media strategy' },
        { key: 'Content patterns', label: 'Content patterns' },
      ],
    }),
    suggestCompetitorInstagramAccounts,
    updateCompetitor,
    runResearchAgent,
  };

  beforeEach(async () => {
    runResearchAgent.mockClear();
    routeParams = {};
    approvedCrawlUrls = [{ id: 'url-1', url: 'https://northwind.example' }];
    instagramAvailable = true;
    savedInstagramUsername = 'northwind_co';
    suggestCompetitorInstagramAccounts.mockClear();
    updateCompetitor.mockClear();
    await TestBed.configureTestingModule({
      imports: [AgentsComponent],
      providers: [
        provideRouter([]),
        { provide: ActivatedRoute, useValue: { snapshot: { queryParamMap: { get: (key: string) => routeParams[key] || null } } } },
        { provide: ApiService, useValue: api },
      ],
    }).compileComponents();
  });

  it('shows registered agents and allows supported agents to be selected', () => {
    const fixture = TestBed.createComponent(AgentsComponent);
    fixture.detectChanges();

    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Research Agents');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Run agent independently');
  });

  it('submits the selected scope and opens the standalone run in Research Center', () => {
    const fixture = TestBed.createComponent(AgentsComponent);
    const component = fixture.componentInstance;
    fixture.detectChanges();
    component.objective = 'Review the approved competitor profile';
    component.selectedCompetitorIds.add('competitor-1');
    component.selectedFocus.add('Market positioning');
    const router = TestBed.inject(Router);
    const navigate = vi.spyOn(router, 'navigate').mockResolvedValue(true);

    component.runAgent();

    expect(runResearchAgent).toHaveBeenCalledWith('reader', expect.objectContaining({
      objective: 'Review the approved competitor profile',
      competitor_ids: ['competitor-1'],
      research_focus: ['Market positioning', 'Company overview'],
    }));
    expect(navigate).toHaveBeenCalledWith(['/research', 'job-1']);
  });

  it('prefills the requested competitor and independent agent from directory navigation', () => {
    routeParams = { agent: 'reader', competitorId: 'competitor-1' };
    const fixture = TestBed.createComponent(AgentsComponent);
    const component = fixture.componentInstance;
    fixture.detectChanges();

    expect(component.selectedAgentName).toBe('reader');
    expect(component.selectedCompetitorIds.has('competitor-1')).toBe(true);
    expect(component.companyContextId).toBe('context-1');
    expect(component.objective).toContain('Northwind');
    expect(component.canSubmit).toBe(true);
    vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    component.runAgent();
    expect(runResearchAgent).toHaveBeenCalledWith('reader', expect.objectContaining({
      company_context_id: 'context-1',
      competitor_ids: ['competitor-1'],
      source_ids: [],
    }));
  });

  it('runs Crawler independently for a competitor with an approved crawl URL', () => {
    routeParams = { agent: 'crawler', competitorId: 'competitor-1' };
    const fixture = TestBed.createComponent(AgentsComponent);
    const component = fixture.componentInstance;
    fixture.detectChanges();

    expect(component.selectedAgentName).toBe('crawler');
    expect(component.canSubmit).toBe(true);
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('https://northwind.example');
    vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    component.runAgent();
    expect(runResearchAgent).toHaveBeenCalledWith('crawler', expect.objectContaining({
      competitor_ids: ['competitor-1'],
      source_ids: [],
    }));
  });

  it('blocks competitor Crawler when no URL has been explicitly approved', () => {
    approvedCrawlUrls = [];
    routeParams = { agent: 'crawler', competitorId: 'competitor-1' };
    const fixture = TestBed.createComponent(AgentsComponent);
    const component = fixture.componentInstance;
    fixture.detectChanges();

    expect(component.canSubmit).toBe(false);
  });

  it('prefills the competitor Instagram account even when Meta is unavailable', () => {
    instagramAvailable = false;
    routeParams = { agent: 'instagram', competitorId: 'competitor-1' };
    const fixture = TestBed.createComponent(AgentsComponent);
    const component = fixture.componentInstance;
    fixture.detectChanges();

    expect(component.selectedAgentName).toBe('instagram');
    expect(component.instagramAccountMode).toBe('competitor');
    expect(component.instagramUsername).toBe('northwind_co');
    expect(component.canSubmit).toBe(false);
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Instagram collection is unavailable until Meta is active');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('@northwind_co');
    expect(suggestCompetitorInstagramAccounts).not.toHaveBeenCalled();
  });

  it('searches for account suggestions when no handle is saved and reveals manual entry after rejection', () => {
    savedInstagramUsername = '';
    routeParams = { agent: 'instagram', competitorId: 'competitor-1' };
    const fixture = TestBed.createComponent(AgentsComponent);
    const component = fixture.componentInstance;
    fixture.detectChanges();

    expect(suggestCompetitorInstagramAccounts).toHaveBeenCalledWith('competitor-1');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('@northwind_public');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('unverified');
    component.rejectInstagramSuggestion('northwind_public');
    fixture.detectChanges();

    expect(component.instagramManualEntry).toBe(true);
    expect(component.canSubmit).toBe(false);
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Enter a public account handle');
    expect(updateCompetitor).not.toHaveBeenCalled();
  });

  it('saves an approved Instagram suggestion to the selected competitor', () => {
    savedInstagramUsername = '';
    routeParams = { agent: 'instagram', competitorId: 'competitor-1' };
    const fixture = TestBed.createComponent(AgentsComponent);
    const component = fixture.componentInstance;
    fixture.detectChanges();
    component.approveInstagramSuggestion(instagramSuggestions[0]);

    expect(updateCompetitor).toHaveBeenCalledWith('competitor-1', {
      profile: { instagram_username: 'northwind_public' },
    });
    expect(component.instagramUsername).toBe('northwind_public');
    expect(component.instagramSuggestions).toEqual([]);
  });

  it('saves a manually entered Instagram handle after suggestion search is rejected', () => {
    savedInstagramUsername = '';
    routeParams = { agent: 'instagram', competitorId: 'competitor-1' };
    const fixture = TestBed.createComponent(AgentsComponent);
    const component = fixture.componentInstance;
    fixture.detectChanges();
    component.instagramUsername = '@northwind_manual';
    component.saveManualInstagramUsername();

    expect(updateCompetitor).toHaveBeenCalledWith('competitor-1', {
      profile: { instagram_username: 'northwind_manual' },
    });
    expect(component.instagramUsername).toBe('northwind_manual');
    expect(component.instagramAccountNotice).toContain('saved');
    expect(component.canSubmit).toBe(true);
  });

  it('lets Discover run with inline company details and India location without a saved context', () => {
    const fixture = TestBed.createComponent(AgentsComponent);
    const component = fixture.componentInstance;
    fixture.detectChanges();
    component.selectAgent('discover');
    component.companyName = 'Acme Systems';
    component.companyWebsite = 'https://acme.example';
    component.companyProductsText = 'Inventory ERP\nFactory analytics';
    component.state = 'Maharashtra';
    component.city = 'Kolhapur';

    expect(component.canSubmit).toBe(true);

    const router = TestBed.inject(Router);
    const navigate = vi.spyOn(router, 'navigate').mockResolvedValue(true);
    component.runAgent();

    expect(runResearchAgent).toHaveBeenCalledWith('discover', expect.objectContaining({
      company_context_id: null,
      company_snapshot: {
        name: 'Acme Systems',
        website: 'https://acme.example',
        products: ['Inventory ERP', 'Factory analytics'],
      },
      geographic_scope: {
        tier: 'CITY',
        country: 'India',
        state: 'Maharashtra',
        city: 'Kolhapur',
      },
    }));
    expect(navigate).toHaveBeenCalledWith(['/research', 'job-1']);
  });

  it('accepts a bare company domain and submits it with HTTPS', () => {
    const fixture = TestBed.createComponent(AgentsComponent);
    const component = fixture.componentInstance;
    fixture.detectChanges();
    component.selectAgent('discover');
    component.companyName = 'Acme Systems';
    component.companyWebsite = 'compservtech.com';
    component.companyProductsText = 'Inventory ERP';
    const router = TestBed.inject(Router);
    const navigate = vi.spyOn(router, 'navigate').mockResolvedValue(true);

    expect(component.canSubmit).toBe(true);

    component.runAgent();

    expect(runResearchAgent).toHaveBeenCalledWith('discover', expect.objectContaining({
      company_snapshot: {
        name: 'Acme Systems',
        website: 'https://compservtech.com',
        products: ['Inventory ERP'],
      },
    }));
    expect(navigate).toHaveBeenCalledWith(['/research', 'job-1']);
  });

  it('submits a normalized Instagram competitor username', () => {
    const fixture = TestBed.createComponent(AgentsComponent);
    const component = fixture.componentInstance;
    fixture.detectChanges();
    component.selectAgent('instagram');
    component.companyContextId = 'context-1';
    component.instagramAccountMode = 'competitor';
    component.instagramUsername = '@Competitor_Brand';

    expect(component.canSubmit).toBe(true);
    const router = TestBed.inject(Router);
    vi.spyOn(router, 'navigate').mockResolvedValue(true);
    component.runAgent();

    expect(runResearchAgent).toHaveBeenCalledWith('instagram', expect.objectContaining({
      company_context_id: 'context-1',
      instagram_username: 'Competitor_Brand',
    }));
  });

  it('starts company account collection from Post Analyst before asking for an objective', () => {
    const fixture = TestBed.createComponent(AgentsComponent);
    const component = fixture.componentInstance;
    fixture.detectChanges();
    component.selectAgent('social_post_analyst');
    component.companyContextId = 'context-1';
    component.instagramUsername = '@competitor_brand';
    component.selectedSourceIds.add('stale-other-source');
    vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);

    expect(component.canSubmit).toBe(true);
    component.runAgent();
    expect(runResearchAgent).toHaveBeenCalledWith('instagram', expect.objectContaining({
      instagram_username: undefined,
      source_ids: [],
      research_focus: ['Social media strategy', 'Content patterns'],
    }));
  });

  it('clears the selected city when the Discover state changes', () => {
    const fixture = TestBed.createComponent(AgentsComponent);
    const component = fixture.componentInstance;
    component.state = 'Maharashtra';
    component.city = 'Kolhapur';

    component.changeState('Gujarat');

    expect(component.city).toBe('');
    expect(component.availableCities).toContain('Ahmedabad');
    expect(component.availableCities).not.toContain('Kolhapur');
  });
});
