import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { ActivatedRoute, convertToParamMap, provideRouter } from '@angular/router';
import { of } from 'rxjs';

import { CompetitorDirectoryComponent } from './features/competitors/competitor-directory.component';
import { CompetitorProfileComponent } from './features/competitors/competitor-profile.component';
import { DiscoveryLandingComponent } from './features/discovery/discovery-landing.component';
import { DiscoverySessionComponent } from './features/discovery/discovery-session.component';
import { routes } from './app.routes';

describe('Phase 3 Competitor Directory, Profile, and Discovery', () => {
  beforeEach(() => {
    sessionStorage.setItem('misa_token', 'test-token');
  });

  afterEach(() => {
    sessionStorage.clear();
  });

  it('renders Competitor Directory in table view by default, supports card toggle, and shows duplicate errors', async () => {
    TestBed.configureTestingModule({
      imports: [CompetitorDirectoryComponent],
      providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter(routes)],
    });

    const fixture = TestBed.createComponent(CompetitorDirectoryComponent);
    const comp = fixture.componentInstance;
    const http = TestBed.inject(HttpTestingController);

    fixture.detectChanges();
    http.expectOne('http://localhost:8000/api/v1/company-contexts').flush([]);
    http
      .expectOne((r) => r.url === 'http://localhost:8000/api/v1/competitors/directory')
      .flush({
        items: [
          {
            id: 'comp-1',
            name: 'Northstar Rival',
            website: 'https://northstar.example',
            classification: 'DIRECT',
            geographic_tier: 'CITY',
            location: { city: 'Austin', state: 'TX', country: 'USA' },
            industry: 'SaaS',
            is_simulated: true,
            created_at: '2026-12-01T00:00:00Z',
            last_researched_at: null,
          },
        ],
        total: 1,
        page: 1,
        page_size: 10,
        total_pages: 1,
      });

    await fixture.whenStable();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(comp.viewMode).toBe('table');
    expect(el.querySelector('table')?.textContent).toContain('Northstar Rival');
    expect(el.textContent).toContain('Not yet researched');
    expect(el.textContent).toContain('SIMULATED');

    const cardsButton = Array.from(el.querySelectorAll('button')).find(
      (button) => button.textContent?.trim() === 'Cards',
    ) as HTMLButtonElement;
    cardsButton.click();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(el.querySelector('.card-grid')?.textContent).toContain('Northstar Rival');

    comp.openCreateModal();
    comp.form.name = 'Northstar Rival';
    comp.saveCompetitor();
    http
      .expectOne('http://localhost:8000/api/v1/competitors')
      .flush({ detail: 'Competitor already exists' }, { status: 409, statusText: 'Conflict' });
    fixture.detectChanges();
    expect(comp.formError).toContain('Competitor already exists');
    http.verify();
  });

  it('renders Competitor Profile with 8 tabs, honest unresearched states, and separate crawl-URL approval', async () => {
    TestBed.configureTestingModule({
      imports: [CompetitorProfileComponent],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        provideRouter(routes),
        {
          provide: ActivatedRoute,
          useValue: { paramMap: of(convertToParamMap({ id: 'comp-1' })) },
        },
      ],
    });

    const fixture = TestBed.createComponent(CompetitorProfileComponent);
    const comp = fixture.componentInstance;
    const http = TestBed.inject(HttpTestingController);

    fixture.detectChanges();
    http.expectOne('http://localhost:8000/api/v1/competitors/comp-1/profile').flush({
      competitor: {
        id: 'comp-1',
        name: 'Northstar Rival',
        website: 'https://northstar.example',
        classification: 'DIRECT',
        geographic_tier: 'CITY',
        location: { city: 'Austin', state: 'TX', country: 'USA' },
        industry: 'SaaS',
        is_simulated: false,
        created_at: '2026-12-01T00:00:00Z',
        approved_at: '2026-12-01T00:00:00Z',
        last_researched_at: null,
        profile: {},
      },
      overview: {
        researched: false,
        summary_note: 'Deep research has not been run yet for this competitor.',
        location_label: 'Austin, TX, USA',
        offerings_count: 1,
        evidence_count: 1,
        approved_crawl_urls_count: 0,
      },
      company_information: {
        description: null,
        profile: {},
        reader_suggestions: { researched: false, note: 'Automated profile extraction has not been run for this competitor.' },
      },
      products_services: [{ id: 'off-1', offering_type: 'PRODUCT', name: 'Core Suite', description: 'Analytics' }],
      website_analysis: {
        researched: false,
        status: 'NOT_RESEARCHED',
        pages: [],
        approved_crawl_urls: [],
        note: 'Website crawling has not been run yet.',
      },
      social_media: { researched: false, status: 'NOT_RESEARCHED', platforms: ['Instagram'], note: 'Not researched yet.' },
      marketing_insights: { researched: false, status: 'NOT_RESEARCHED', insights: [], note: 'Not researched yet.' },
      research_history: { researched: false, status: 'NOT_RESEARCHED', jobs: [], note: 'No deep research jobs yet.' },
      sources_evidence: {
        evidence: [
          {
            id: 'ev-1',
            title: '[MOCK] Match',
            source_reference: 'mock://discovery/city/northstar',
            excerpt: 'Simulated signal',
            provider_mode: 'MOCK',
            is_simulated: true,
            captured_at: '2026-12-01T00:00:00Z',
          },
        ],
        url_approvals: [],
      },
    });

    await fixture.whenStable();
    fixture.detectChanges();
    const el = fixture.nativeElement as HTMLElement;
    expect(comp.tabs.length).toBe(8);
    expect(el.querySelector('#mobile-profile-tab')).toBeTruthy();
    expect(el.textContent).toContain('Deep research has not been run yet');

    const sourcesTab = Array.from(el.querySelectorAll('button')).find(
      (button) => button.textContent?.trim() === 'Sources & Evidence',
    ) as HTMLButtonElement;
    sourcesTab.click();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(el.textContent).toContain('Explicit Crawl-URL Approval');
    comp.approveCrawlUrl();
    const approveReq = http.expectOne('http://localhost:8000/api/v1/source-url-approvals');
    expect(approveReq.request.body.url).toBe('https://northstar.example');
    approveReq.flush({ id: 'ua-1', url: 'https://northstar.example', status: 'APPROVED' });
    http.expectOne('http://localhost:8000/api/v1/competitors/comp-1/profile').flush({
      competitor: { id: 'comp-1', name: 'Northstar Rival', website: 'https://northstar.example', profile: {} },
      overview: { researched: false, summary_note: 'Not researched' },
      company_information: { reader_suggestions: { note: 'Not run' } },
      products_services: [],
      website_analysis: { approved_crawl_urls: [], pages: [] },
      social_media: { platforms: ['Instagram'] },
      marketing_insights: {},
      research_history: {},
      sources_evidence: { evidence: [], url_approvals: [] },
    });
    await fixture.whenStable();
    fixture.detectChanges();
    http.verify();
  });

  it('supports Discovery Landing independent configuration and Session bulk confirmation preview', () => {
    TestBed.configureTestingModule({
      imports: [DiscoveryLandingComponent],
      providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter(routes)],
    });

    const landingFixture = TestBed.createComponent(DiscoveryLandingComponent);
    const landing = landingFixture.componentInstance;
    const http = TestBed.inject(HttpTestingController);

    landingFixture.detectChanges();
    http.expectOne('http://localhost:8000/api/v1/competitor-discovery/providers/status').flush({
      active_discovery_mode: 'MOCK',
      is_simulated_default: true,
      notice: 'MOCK / SIMULATED mode active',
      providers: { exa: { status: 'NOT_CONFIGURED' }, firecrawl: { status: 'NOT_CONFIGURED' }, llm: { status: 'NOT_CONFIGURED' } },
      research_focus_options: [{ key: 'Company overview', label: 'Company overview', description: 'Identity' }],
    });
    http.expectOne('http://localhost:8000/api/v1/company-contexts').flush([]);
    http.expectOne('http://localhost:8000/api/v1/competitor-discovery-sessions').flush([]);
    http.expectOne('http://localhost:8000/api/v1/competitor-discovery/available-sources').flush({
      websites: [],
      documents: [],
      instagram_accounts: [],
      approved_competitors: [],
    });

    landingFixture.detectChanges();
    expect(landingFixture.nativeElement.textContent).toContain('MOCK / SIMULATED');
    expect(landing.entryMode).toBe('independent');

    // Session component test
    const sessFixture = TestBed.createComponent(DiscoverySessionComponent);
    const sessComp = sessFixture.componentInstance;
    sessComp.sessionId = 'sess-1';
    sessComp.loadSession();

    http.expectOne('http://localhost:8000/api/v1/competitor-discovery-sessions/sess-1').flush({
      id: 'sess-1',
      seed_company_name: 'Solstice Coffee',
      status: 'COMPLETED',
      provider_mode: 'MOCK',
      is_simulated: true,
      geographic_tiers: ['LOCAL'],
      selected_research_focus: ['Company overview'],
      suggested_research_focus: [],
      candidate_counts: { total: 1, pending: 1, approved: 0, rejected: 0 },
      tier_runs: [{ id: 'tr-1', tier: 'LOCAL', status: 'COMPLETED', provider_mode: 'MOCK', attempt_count: 1, candidate_count: 1 }],
      candidates: [
        {
          id: 'cand-1',
          name: 'Solstice Local Direct Studio (Local)',
          website: 'https://solstice-local-1.example',
          geographic_tier: 'LOCAL',
          classification: 'DIRECT',
          classification_reason: '[MOCK / SIMULATED] Local match',
          review_status: 'PENDING',
          is_simulated: true,
          duplicate_in_directory: false,
          evidence: [],
          decision_history: [],
        },
      ],
    });

    sessFixture.detectChanges();
    expect(sessFixture.nativeElement.textContent).toContain('Solstice Local Direct Studio');
    sessComp.selectAllPending();
    sessComp.openBulkPreview('APPROVED');
    http.expectOne('http://localhost:8000/api/v1/competitor-discovery-sessions/sess-1/bulk-preview').flush({
      approve_count: 1,
      reject_count: 0,
      conflicts: [],
      can_apply: true,
      note: 'Approving candidates adds them to your Competitor Directory only.',
    });
    sessFixture.detectChanges();
    expect(sessFixture.nativeElement.textContent).toContain('Bulk Approval Preview');
    http.verify();
  });
});
