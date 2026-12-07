import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { of } from 'rxjs';

import { ApiService } from '../../core/api.service';
import { AgentsComponent } from './agents.component';

describe('AgentsComponent', () => {
  const runResearchAgent = vi.fn().mockReturnValue(of({ id: 'job-1' }));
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
        available: true,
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
      competitors: [{ id: 'competitor-1', name: 'Northwind' }],
      research_focus: [
        { key: 'Market positioning', label: 'Market positioning' },
        { key: 'Company overview', label: 'Company overview' },
        { key: 'Products and Services', label: 'Products and Services' },
        { key: 'Social media strategy', label: 'Social media strategy' },
        { key: 'Content patterns', label: 'Content patterns' },
      ],
    }),
    runResearchAgent,
  };

  beforeEach(async () => {
    runResearchAgent.mockClear();
    await TestBed.configureTestingModule({
      imports: [AgentsComponent],
      providers: [
        provideRouter([]),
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
