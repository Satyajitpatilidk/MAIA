import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { useTestDialogs, confirmation } from './shared/confirmation.testing';
import { Router } from '@angular/router';
import { App } from './app';

describe('App', () => {
  useTestDialogs();
  it('waits for permissions and suppresses inaccessible Admin dependencies and shortcuts', () => {
    const fixture = TestBed.createComponent(App);
    const app = fixture.componentInstance;
    const http = TestBed.inject(HttpTestingController);
    app.token = 'test-session';
    app.loadAccountShell();
    fixture.detectChanges();
    const root: HTMLElement = fixture.nativeElement;
    expect(root.querySelector('#workspace-nav')).toBeNull();
    http.expectNone(app.api + '/company-contexts');
    http.expectNone(app.api + '/notifications/unread-count');
    http.expectOne(app.api + '/me/profile').flush({
      user_id: 'admin', user_role: 'ADMIN', capabilities: ['chat:read', 'geo:read', 'research:read', 'admin.audit:read'],
      preferences: { default_landing_page: '/research' },
    });
    fixture.detectChanges();
    const visible = Array.from(root.querySelectorAll('.sidebar a:not(.misa-permission-hidden)'),
      link => link.getAttribute('href'));
    expect(visible).toEqual(['/chat', '/admin', '/profile']);
    expect(TestBed.inject(Router).navigateByUrl).toHaveBeenCalledWith('/admin', { replaceUrl: true });
    expect(root.querySelector('.notification-menu')).toBeNull();
    http.verify();
  });

  it('preserves an allowed direct URL while the page is still loading', () => {
    const app = TestBed.createComponent(App).componentInstance;
    const router = TestBed.inject(Router);
    vi.spyOn(router, 'currentNavigation').mockReturnValue({
      extractedUrl: router.parseUrl('/chat/thread'),
    } as NonNullable<ReturnType<Router['currentNavigation']>>);
    app.token = 'test-session';
    app.loadAccountShell();
    const http = TestBed.inject(HttpTestingController);
    http.expectOne(app.api + '/me/profile').flush({
      user_id: 'admin', user_role: 'ADMIN', capabilities: ['chat:read', 'admin.audit:read'],
      preferences: { default_landing_page: '/research' },
    });
    expect(router.navigateByUrl).not.toHaveBeenCalled();
    http.verify();
  });

  it('offers a clear empty workspace and sign out when no workspace pages are permitted', () => {
    const fixture = TestBed.createComponent(App);
    const app = fixture.componentInstance;
    app.token = 'test-session';
    app.loadAccountShell();
    const http = TestBed.inject(HttpTestingController);
    http.expectOne(app.api + '/me/profile').flush({ user_id: 'u', user_role: 'USER', capabilities: [] });
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('No workspace pages');
    expect(fixture.nativeElement.textContent).toContain('Sign out');
    http.verify();
  });
  it('treats clearing a newly typed optional field as a reversion', () => {
    const app = TestBed.createComponent(App).componentInstance;
    app.openForm('context');
    const warns = () => !window.dispatchEvent(new Event('beforeunload', { cancelable: true }));
    expect(warns()).toBe(false);
    app.formData.name = 'Temporary name';
    expect(warns()).toBe(true);
    app.formData.name = '';
    expect(warns()).toBe(false);
    app.dismissForm();
    expect(app.formKind).toBe('');
  });

  it('clears company drafts, review selections and editor state on sign out', () => {
    const app = TestBed.createComponent(App).componentInstance;
    app.token = 'dummy';
    app.selected = { id: 'c' };
    app.edit = { name: 'unsaved' };
    app.growthDraft = { ideal_customer: 'unsaved' };
    app.editing = app.growthEditing = true;
    app.openForm('market', { name: 'unsaved' });
    app.bulkOpen = true;
    app.bulkItems = [{ id: 'r' }];
    app.reviewItem = { id: 'r' };
    app.logout();
    expect(app.selected).toBeNull();
    expect(app.edit).toEqual({});
    expect(app.growthDraft).toEqual({});
    expect(app.formData).toEqual({});
    expect(app.formKind).toBe('');
    expect(app.bulkItems).toEqual([]);
    expect(app.reviewItem).toBeNull();
    expect(app.editing || app.growthEditing || app.bulkOpen).toBe(false);
  });

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [App],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    })
      .compileComponents();
    vi.spyOn(TestBed.inject(Router), 'navigateByUrl').mockResolvedValue(true);
  });

  it('shows Apply decisions immediately when the reader preview returns', async () => {
    const fixture = TestBed.createComponent(App);
    const app = fixture.componentInstance;
    app.token = 'test-session';
    app.selected = { id: 'demo', version: 3, name: 'Example' };
    app.tab = 'Reader Insights';
    app.suggestions = [{ id: 'suggestion', status: 'PENDING', field_path: 'profile.mission' }];
    app.bulkReview();
    fixture.detectChanges();
    await fixture.whenStable();
    const button = (label: string) => Array.from(
      fixture.nativeElement.querySelectorAll('.bulk-row ~ .dialog-actions button') as NodeListOf<HTMLButtonElement>,
    ).find(item => item.textContent.trim() === label);
    button('Preview decisions')!.click();
    await fixture.whenStable();
    const http = TestBed.inject(HttpTestingController);
    const preview = http.expectOne(app.api + '/company-contexts/demo/reader-suggestions/bulk-preview');
    expect(preview.request.body.decisions).toEqual([
      { suggestion_id: 'suggestion', decision: 'ACCEPT', replace_existing: false },
    ]);
    preview.flush({ conflicts: [], duplicate_targets: [] });
    await fixture.whenStable();
    expect(button('Apply decisions')?.disabled).toBe(false);
    expect(button('Preview decisions')).toBeUndefined();
    http.verify();
  });

  it('ignores a late reader preview if the user changed a decision', () => {
    const app = TestBed.createComponent(App).componentInstance;
    app.selected = { id: 'demo', version: 3 };
    app.suggestions = [{ id: 'suggestion', status: 'PENDING' }];
    app.bulkReview();
    app.previewBulk();
    app.bulkItems[0].decision = 'REJECT';
    const http = TestBed.inject(HttpTestingController);
    http.expectOne(app.api + '/company-contexts/demo/reader-suggestions/bulk-preview')
      .flush({ conflicts: [], duplicate_targets: [] });
    expect(app.bulkPreview).toBeNull();
    http.verify();
  });

  it('labels visible groups and preserves restricted navigation and the account actions', () => {
    const fixture = TestBed.createComponent(App);
    const app = fixture.componentInstance;
    app.token = 'test-session';
    fixture.detectChanges();
    let sidebar: HTMLElement = fixture.nativeElement.querySelector('#workspace-nav');
    const headings = () => [...sidebar.querySelectorAll('nav h2')].map(h => h.textContent);
    expect(headings()).toEqual(['WORKSPACE', 'MARKET INTELLIGENCE', 'GROWTH & CONTENT', 'LIBRARY']);
    expect(sidebar.textContent).not.toContain('Opportunity Intelligence');
    expect(sidebar.querySelector('[aria-current="page"]')?.textContent).toContain('Company Contexts');
    expect(sidebar.querySelector('.account-nav button:last-child')?.textContent).toContain('Sign out');
    const http = TestBed.inject(HttpTestingController);
    app.loadAccountShell();
    http.expectOne(app.api + '/me/profile').flush({
      user_id: 'admin', user_role: 'ADMIN',
      capabilities: ['company_context:read','opportunities:read','notifications:read','admin.users:read'],
    });
    http.expectOne(app.api + '/opportunities/access').flush({ read: true });
    http.expectOne(app.api + '/notifications/unread-count').flush({ unread_count: 0 });
    http.expectOne(app.api + '/company-contexts').flush([]);
    http.expectOne(app.api + '/me/preferences').flush({});
    sidebar = fixture.nativeElement.querySelector('#workspace-nav');
    expect(headings().at(-1)).toBe('MANAGEMENT');
    expect(sidebar.textContent).toContain('Opportunity Intelligence');
    for (const nav of sidebar.querySelectorAll('nav')) {
      expect(nav.getAttribute('aria-label') || nav.getAttribute('aria-labelledby')).toBeTruthy();
      expect(nav.querySelector('.nav-item')).toBeTruthy();
    }
  });

  it('recovers role navigation after one temporary database failure', async () => {
    vi.useFakeTimers();
    try {
      const fixture = TestBed.createComponent(App);
      const app = fixture.componentInstance;
      const http = TestBed.inject(HttpTestingController);
      app.token = 'test-session';
      fixture.detectChanges();
      app.loadAccountShell();
      http.expectNone(app.api + '/opportunities/access');
      http.expectNone(app.api + '/notifications/unread-count');
      const profile = app.api + '/me/profile';
      http.expectOne(profile).flush({}, {status: 503, statusText: 'Unavailable'});
      expect(app.currentRole).toBe('');
      await vi.advanceTimersByTimeAsync(750);
      http.expectOne(profile).flush({user_id:'root', user_role: 'SUPER_ADMIN', capabilities:['admin.users:read']});
      expect(fixture.nativeElement.querySelector('#workspace-nav').textContent).toContain('Administration');
      expect(app.error).toBe('');
      http.verify();
    } finally {
      vi.useRealTimers();
    }
  });

  it('discards old role responses and cancels delayed reads when the login changes', async () => {
    vi.useFakeTimers();
    try {
      const app = TestBed.createComponent(App).componentInstance;
      const http = TestBed.inject(HttpTestingController);
      app.token = 'old-session';
      app.loadAccountShell();
      const profile = http.expectOne(app.api + '/me/profile');
      profile.flush({user_id:'old', user_role: 'USER', capabilities:['company_context:read','opportunities:read']});
      http.expectOne(app.api + '/opportunities/access').flush({}, {status: 503, statusText: 'Unavailable'});
      app.token = 'new-session';
      await vi.advanceTimersByTimeAsync(1500);
      expect(app.workspaceAccess.ready).toBe(false);
      expect(app.opportunitiesVisible).toBe(false);
      http.verify();
    } finally {
      vi.useRealTimers();
    }
  });

  it('moves focus into the drawer and returns it to the toggle on Escape', () => {
    const fixture = TestBed.createComponent(App);
    fixture.componentInstance.token = 'test-session';
    fixture.detectChanges();
    const toggle = fixture.nativeElement.querySelector('.mobile-menu-btn');
    expect(toggle.getAttribute('aria-expanded')).toBe('false');
    toggle.click();
    const close = fixture.nativeElement.querySelector('.close-drawer');
    expect(document.activeElement).toBe(close);
    close.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}));
    expect(document.activeElement).toBe(toggle);
    expect(toggle.getAttribute('aria-expanded')).toBe('false');
  });

  it('should create the app', () => {
    const fixture = TestBed.createComponent(App);
    const app = fixture.componentInstance;
    expect(app).toBeTruthy();
  });

  it('should render the provisioned-account sign-in form', async () => {
    const fixture = TestBed.createComponent(App);
    await fixture.whenStable();
    const compiled = fixture.nativeElement as HTMLElement;
    expect(compiled.querySelector('h1')?.textContent).toContain('Welcome back');
    expect(compiled.querySelector('input[name="loginId"]')).toBeTruthy();
  });

  it('opens the simple Company Context form with only a required name', async () => {
    const fixture = TestBed.createComponent(App);
    fixture.componentInstance.token = 'test-session';
    fixture.componentInstance.createContext();
    fixture.detectChanges();
    const compiled = fixture.nativeElement as HTMLElement;
    expect(compiled.textContent).toContain('New Company Context');
    expect(compiled.querySelector('input[name="name"]')?.hasAttribute('required')).toBe(true);
    expect(compiled.querySelector('input[name="website"]')).toBeNull();
  });

  it('clears the loading state and shows an error after invalid login', () => {
    const fixture = TestBed.createComponent(App);
    const app = fixture.componentInstance;
    const http = TestBed.inject(HttpTestingController);
    app.loginId = 'bad-user';
    app.password = 'bad-password';
    app.login();
    expect(app.busy).toBe(true);
    http.expectOne('http://localhost:8000/api/v1/auth/login').flush(
      { detail: 'Invalid login ID or password' },
      { status: 401, statusText: 'Unauthorized' },
    );
    fixture.detectChanges();
    expect(app.busy).toBe(false);
    expect(fixture.nativeElement.textContent).toContain('Invalid login ID or password');
    http.verify();
  });

  it('uses the API revision field for restore confirmation and request', () => {
    const fixture = TestBed.createComponent(App);
    const app = fixture.componentInstance;
    const http = TestBed.inject(HttpTestingController);
    app.selected = { id: 'ctx-1', version: 9 };
    const revision = { id: 'rev-1', revision: 1 };
    app.restore(revision);
    expect(app.confirmMessage).toContain('Restore revision 1');
    app.performRestore(revision);
    const req = http.expectOne('http://localhost:8000/api/v1/company-contexts/ctx-1/restore');
    expect(req.request.body).toEqual({ source_revision: 1, expected_context_version: 9 });
    req.flush({ restored_from_revision: 1, new_revision: 10, context: { id: 'ctx-1' } });
    http.expectOne('http://localhost:8000/api/v1/company-contexts/ctx-1').flush({ id: 'ctx-1', version: 10 });
    http.match((r) => r.url.includes('/overview') || r.url.includes('/offerings') || r.url.includes('/audience-segments') || r.url.includes('/locations') || r.url.includes('/markets') || r.url.includes('/documents') || r.url.includes('/sources') || r.url.includes('/reader-suggestions') || r.url.includes('/revisions')).forEach((r) => r.flush([]));
    http.verify();
  });

  it('keeps filtered results visible when another company is active', () => {
    const fixture = TestBed.createComponent(App);
    const app = fixture.componentInstance;
    const http = TestBed.inject(HttpTestingController);
    app.token = 'test-session';
    app.search = 'missing';
    app.refresh();
    http.expectOne(app.api + '/company-contexts?search=missing').flush([]);
    http.expectOne(app.api + '/me/preferences').flush({active_company_context_id:'other'});
    expect(fixture.nativeElement.textContent).toContain('No companies match');
    expect(app.activeId).toBe('other');
    http.expectNone(app.api + '/company-contexts/other');
  });

  it('renders a late checklist and keeps the last company opened', () => {
    const fixture = TestBed.createComponent(App);
    const app = fixture.componentInstance;
    const http = TestBed.inject(HttpTestingController);
    app.token = 'test-session';
    fixture.detectChanges();
    app.open('a');
    app.open('b');
    const base = app.api + '/company-contexts/';
    http.expectOne(base + 'b').flush({ id: 'b', name: 'Beta' });
    http.expectOne(base + 'a').flush({ id: 'a', name: 'Alpha' });
    expect(app.selected.name).toBe('Beta');
    for (const request of http.match(req => req.url.startsWith(base + 'b/') && !req.url.endsWith('/overview'))) {
      request.flush([]);
    }
    http.expectOne(base + 'b/overview').flush({
      checklist: [{ key: 'basics', label: 'Company basics', complete: false }],
      profile_completeness: 0, completed_steps: 0, total_steps: 1
    });
    expect(fixture.nativeElement.textContent).toContain('Company basics');
    http.verify();
  });

  it('ignores stale results after a newer search completes', () => {
    const app = TestBed.createComponent(App).componentInstance;
    const http = TestBed.inject(HttpTestingController);
    app.search = 'a';
    app.refresh();
    app.search = 'ab';
    app.refresh();
    http.expectOne(app.api + '/company-contexts?search=ab').flush([{name:'Ab'}]);
    http.expectOne(app.api + '/company-contexts?search=a').flush([{name:'A'}]);
    http.expectOne(app.api + '/me/preferences').flush({});
    expect(app.contexts).toEqual([{name:'Ab'}]);
  });

  describe('Growth Profile', () => {
    function setup() {
      const fixture = TestBed.createComponent(App);
      const app = fixture.componentInstance;
      const http = TestBed.inject(HttpTestingController);
      app.token = 'test-session';
      app.selected = { id: 'ctx-1', name: 'Acme ERP', version: 3, profile: {} };
      app.edit = { name: 'Acme ERP', profile: {} };
      app.growthDraft = app.growthToDraft(undefined);
      return { fixture, app, http };
    }

    it('turns the saved profile into form fields and back without losing data', () => {
      const { app } = setup();
      const saved = {
        ideal_customer: 'Manufacturers', buyer_roles: ['Owner', 'IT head'], offers: ['Free demo'],
        proof: [{ kind: 'case_study', title: 'Pump maker', permission_granted: true, url: 'https://example.com/c' }],
        social_accounts: [{ platform: 'linkedin', url: 'https://www.linkedin.com/company/acme' }],
        current_results: { close_rate_percent: 0, sales_cycle_days: 90, channels: [{ channel: 'linkedin', leads_per_month: 10 }] },
      };
      app.growthDraft = app.growthToDraft(saved);
      expect(app.growthDraft.buyer_roles).toBe('Owner\nIT head');
      const payload = app.growthPayload();
      expect(payload['buyer_roles']).toEqual(['Owner', 'IT head']);
      expect(payload['proof'][0].title).toBe('Pump maker');
      expect(payload['proof'][0].permission_granted).toBe(true);
      expect(payload['current_results'].close_rate_percent).toBe(0); // zero is real data, not "empty"
      expect(payload['current_results'].channels[0].leads_per_month).toBe(10);
      expect(payload['current_results'].channels[0].qualified_leads_per_month).toBeNull();
    });

    it('drops blank lines, blank proof rows and an untouched results section', () => {
      const { app } = setup();
      app.growthDraft.buyer_roles = '  Owner \n\n   \nFinance head ';
      app.addProof();
      app.addAccount();
      const payload = app.growthPayload();
      expect(payload['buyer_roles']).toEqual(['Owner', 'Finance head']);
      expect(payload['proof']).toEqual([]);
      expect(payload['social_accounts']).toEqual([]);
      expect(payload['current_results']).toBeNull();
      expect(payload['ideal_customer']).toBeNull();
    });

    it('protects a changed company until discard and lets a reverted edit leave', async () => {
      const { app } = setup();
      app.tab = 'Information';
      app.editing = true;
      app.edit.name = 'Not saved';
      app.changeSection('Overview');
      confirmation().cancel.click();
      await Promise.resolve();
      expect(app.tab).toBe('Information');
      expect(app.edit.name).toBe('Not saved');
      app.edit.name = app.selected.name;
      app.changeSection('Overview');
      expect(app.tab).toBe('Overview');
      app.growthEditing = true;
      app.growthDraft.ideal_customer = 'Unsaved';
      app.allCompanies();
      confirmation().confirm.click();
      await Promise.resolve();
      expect(app.selected).toBeNull();
      expect(app.growthEditing).toBe(false);
    });

    it('saves only the growth block with the current version', () => {
      const { app, http } = setup();
      app.growthDraft.ideal_customer = 'Manufacturers';
      app.saveGrowth();
      const request = http.expectOne('http://localhost:8000/api/v1/company-contexts/ctx-1');
      expect(request.request.method).toBe('PATCH');
      expect(request.request.body.version).toBe(3);
      expect(Object.keys(request.request.body.profile)).toEqual(['growth']);
      expect(request.request.body.profile.growth.ideal_customer).toBe('Manufacturers');
      request.flush({ id: 'ctx-1', name: 'Acme ERP', version: 4, profile: { growth: { ideal_customer: 'Manufacturers' } } });
      expect(app.selected?.['version']).toBe(4);
      expect(app.growthEditing).toBe(false);
      http.match(() => true); // follow-up reloads are not under test here
    });

    it('shows the server error when validation fails and keeps the draft', () => {
      const { app, http } = setup();
      app.growthEditing = true;
      app.growthDraft.ideal_customer = 'Keep me';
      app.saveGrowth();
      http.expectOne('http://localhost:8000/api/v1/company-contexts/ctx-1')
        .flush({ detail: 'Invalid growth profile' }, { status: 422, statusText: 'Unprocessable Entity' });
      expect(app.error).toBe('Invalid growth profile');
      expect(app.growthEditing).toBe(true);
      expect(app.growthDraft.ideal_customer).toBe('Keep me');
    });

    it('does not send server-controlled or growth fields from the Information tab', () => {
      const { app, http } = setup();
      app.edit = { name: 'Acme ERP', profile: { mission: 'Help', _provenance: { mission: 'MANUAL' }, growth: { offers: ['x'] } } };
      app.saveInfo();
      const request = http.expectOne('http://localhost:8000/api/v1/company-contexts/ctx-1');
      expect(request.request.body.profile.mission).toBe('Help');
      expect('_provenance' in request.request.body.profile).toBe(false);
      expect('growth' in request.request.body.profile).toBe(false);
      request.flush({ id: 'ctx-1', name: 'Acme ERP', version: 4, profile: {} });
      http.match(() => true);
    });

    it('opens the matching growth section from the setup checklist', () => {
      const { fixture, app } = setup();
      app.overview = {profile_completeness:0, completed_steps:0, total_steps:1, checklist:[{key:'growth_proof',label:'Customer proof',complete:false}]};
      fixture.detectChanges();
      fixture.nativeElement.querySelector('.check-row button').click();
      expect(app.tab).toBe('Growth Profile');
      expect(app.growthEditing).toBe(true);
      expect(fixture.nativeElement.querySelector('#setup-growth_proof').parentElement.open).toBe(true);
    });

    it('cancels company information edits locally', () => {
      const { app, http } = setup();
      app.editing = true;
      app.edit.name = 'Unsaved';
      app.cancelInformation();
      expect(app.edit.name).toBe('Acme ERP');
      expect(app.editing).toBe(false);
      http.verify();
    });

    it('renders the readiness gaps and the Growth tab', async () => {
      const { fixture, app } = setup();
      app.contexts = [];
      app.tab = 'Growth Profile';
      app.overview = { growth_readiness: { ready: false, target: { complete: false, missing: ['buyer roles'] },
        message: { complete: true, missing: [] }, gaps: [{ key: 'proof', severity: 'high', message: 'No customer proof yet.' }] } };
      fixture.detectChanges();
      const text = (fixture.nativeElement as HTMLElement).textContent || '';
      expect(text).toContain('Growth Profile');
      expect(text).toContain('Not ready yet');
      expect(text).toContain('buyer roles');
      expect(text).toContain('No customer proof yet.');
      expect(text).toContain('Fix first');
    });
  });

  describe('Theme and collapsible sidebar', () => {
    beforeEach(() => {
      localStorage.clear();
      sessionStorage.clear();
      document.documentElement.removeAttribute('data-theme');
      delete document.documentElement.dataset['light'];
      delete document.documentElement.dataset['dark'];
    });

    afterEach(() => {
      localStorage.clear();
      sessionStorage.clear();
    });

    it('keeps the selected theme after reload and removes the old account dropdowns', () => {
      const fixture1 = TestBed.createComponent(App);
      const app1 = fixture1.componentInstance;
      const http1 = TestBed.inject(HttpTestingController);
      app1.token = 'test-session';
      app1.loadAccountShell();
      http1.expectOne(app1.api + '/me/profile').flush({
        user_id: 'u-theme', user_role: 'USER', capabilities: ['company_context:read'],
        preferences: { theme: 'light' },
      });
      http1.expectOne(app1.api + '/company-contexts').flush([]);
      http1.expectOne(app1.api + '/me/preferences').flush({});
      fixture1.detectChanges();

      const root1: HTMLElement = fixture1.nativeElement;
      expect(root1.querySelectorAll('#account-options select.theme-select').length).toBe(0);

      const themeTrigger = root1.querySelector<HTMLButtonElement>('misa-theme-picker button.trigger')!;
      themeTrigger.click();
      fixture1.detectChanges();
      const slider = root1.querySelector<HTMLInputElement>('#theme-pop input[type="range"]')!;
      const options = Array.from(root1.querySelectorAll<HTMLButtonElement>('#theme-pop .stop-label'));
      expect(options.map(btn => btn.querySelector('span')?.textContent?.trim())).toEqual([
        'Lavender', 'Peach', 'Cyan', 'Midnight', 'Graphite', 'Black',
      ]);
      // Choose Graphite (dark/graphite) via the slider
      slider.value = '4';
      slider.dispatchEvent(new Event('input', { bubbles: true }));
      fixture1.detectChanges();
      expect(slider.getAttribute('aria-valuetext')).toBe('Graphite');
      expect(document.documentElement.getAttribute('data-theme')).toBe('dark');
      expect(document.documentElement.dataset['dark']).toBe('graphite');
      fixture1.destroy();

      // Simulate a full page reload (fresh component + uninitialized workspaceAccess)
      // where the server still returns the stale profile theme 'light'.
      app1.workspaceAccess.update();
      const fixture2 = TestBed.createComponent(App);
      const app2 = fixture2.componentInstance;
      const http2 = TestBed.inject(HttpTestingController);
      app2.token = 'test-session';
      app2.loadAccountShell();
      http2.expectOne(app2.api + '/me/profile').flush({
        user_id: 'u-theme', user_role: 'USER', capabilities: ['company_context:read'],
        preferences: { theme: 'light' },
      });
      http2.expectOne(app2.api + '/company-contexts').flush([]);
      http2.expectOne(app2.api + '/me/preferences').flush({});
      fixture2.detectChanges();

      expect(app2.theme).toBe('dark');
      expect(app2.darkStyle).toBe('graphite');
      expect(document.documentElement.getAttribute('data-theme')).toBe('dark');
      expect(document.documentElement.dataset['dark']).toBe('graphite');
      http2.verify();
    });

    it('keeps sidebar collapsed state after reload', () => {
      const fixture1 = TestBed.createComponent(App);
      const app1 = fixture1.componentInstance;
      app1.token = 'test-session';
      fixture1.detectChanges();
      const root1: HTMLElement = fixture1.nativeElement;
      const collapseBtn = root1.querySelector<HTMLButtonElement>('.collapse-btn')!;
      expect(collapseBtn.getAttribute('aria-pressed')).toBe('false');
      expect(root1.querySelector('.app-shell')?.classList.contains('nav-collapsed')).toBe(false);

      collapseBtn.click();
      fixture1.detectChanges();
      expect(app1.navCollapsed).toBe(true);
      expect(localStorage.getItem('misa.device.nav')).toBe('1');
      expect(collapseBtn.getAttribute('aria-pressed')).toBe('true');
      expect(collapseBtn.getAttribute('aria-label')).toBe('Expand sidebar');
      expect(root1.querySelector('.app-shell')?.classList.contains('nav-collapsed')).toBe(true);
      fixture1.destroy();

      const fixture2 = TestBed.createComponent(App);
      const app2 = fixture2.componentInstance;
      app2.token = 'test-session';
      fixture2.detectChanges();
      const root2: HTMLElement = fixture2.nativeElement;
      expect(app2.navCollapsed).toBe(true);
      expect(root2.querySelector('.app-shell')?.classList.contains('nav-collapsed')).toBe(true);
      expect(root2.querySelector('.collapse-btn')?.getAttribute('aria-pressed')).toBe('true');
    });

    it('opens search from Jump to button and Ctrl+K and keeps hidden pages hidden', async () => {
      const fixture = TestBed.createComponent(App);
      const app = fixture.componentInstance;
      const http = TestBed.inject(HttpTestingController);
      app.token = 'test-session';
      app.loadAccountShell();
      http.expectOne(app.api + '/me/profile').flush({
        user_id: 'limited', user_role: 'ADMIN', capabilities: ['chat:read', 'admin.audit:read'],
      });
      fixture.detectChanges();

      const root: HTMLElement = fixture.nativeElement;
      const jumpBtn = root.querySelector<HTMLButtonElement>('.rail-tools .rail-btn')!;
      jumpBtn.click();
      fixture.detectChanges();
      await fixture.whenStable();
      fixture.detectChanges();

      expect(app.paletteOpen).toBe(true);
      const paletteItems = () => Array.from(root.querySelectorAll<HTMLButtonElement>('misa-command li button'))
        .map(btn => btn.textContent?.trim());
      expect(paletteItems()).toEqual(['AI Chat', 'Administration', 'My Profile']);
      expect(paletteItems()).not.toContain('Company Contexts');
      expect(paletteItems()).not.toContain('Reports & Analysis');
      expect(paletteItems()).not.toContain('Notifications');

      const dialog = root.querySelector<HTMLDialogElement>('misa-command dialog')!;
      dialog.close();
      dialog.dispatchEvent(new Event('close'));
      fixture.detectChanges();
      expect(app.paletteOpen).toBe(false);
      expect(document.querySelector('dialog[open]')).toBeNull();

      document.dispatchEvent(new KeyboardEvent('keydown', { key: 'k', ctrlKey: true, bubbles: true, cancelable: true }));
      fixture.detectChanges();
      await fixture.whenStable();
      fixture.detectChanges();
      expect(app.paletteOpen).toBe(true);
      expect(paletteItems()).toEqual(['AI Chat', 'Administration', 'My Profile']);
      http.verify();
    });

    it('suppresses Jump to button and Ctrl+K while permissions load or after profile failure', () => {
      const fixture = TestBed.createComponent(App);
      const app = fixture.componentInstance;
      const http = TestBed.inject(HttpTestingController);
      app.token = 'test-session';
      app.loadAccountShell();
      fixture.detectChanges();

      const root: HTMLElement = fixture.nativeElement;
      expect(root.querySelector('.rail-tools')).toBeNull();
      expect(root.querySelector('.jump-open')).toBeNull();
      document.dispatchEvent(new KeyboardEvent('keydown', { key: 'k', ctrlKey: true, bubbles: true }));
      expect(app.paletteOpen).toBe(false);

      http.expectOne(app.api + '/me/profile').flush({ detail: 'Server error' }, { status: 500, statusText: 'Error' });
      fixture.detectChanges();
      expect(app.profileFailed).toBe(true);
      expect(root.querySelector('.rail-tools')).toBeNull();
      expect(root.querySelector('.jump-open')).toBeNull();
      document.dispatchEvent(new KeyboardEvent('keydown', { key: 'k', ctrlKey: true, bubbles: true }));
      expect(app.paletteOpen).toBe(false);
      http.verify();
    });

    it('shows a floating Jump to Ctrl+K chip only while collapsed and opens search on click', async () => {
      const fixture = TestBed.createComponent(App);
      const app = fixture.componentInstance;
      app.token = 'test-session';
      fixture.detectChanges();
      const root: HTMLElement = fixture.nativeElement;

      expect(root.querySelector('.rail-jump-chip')).toBeNull();

      root.querySelector<HTMLButtonElement>('.collapse-btn')!.click();
      fixture.detectChanges();
      const chip = root.querySelector<HTMLButtonElement>('.rail-jump-chip')!;
      expect(chip).toBeTruthy();
      expect(chip.textContent?.replace(/\s+/g, ' ').trim()).toBe('Jump to Ctrl+K');

      chip.click();
      fixture.detectChanges();
      await fixture.whenStable();
      fixture.detectChanges();
      expect(app.paletteOpen).toBe(true);
      expect(root.querySelector('misa-command dialog[open]')).toBeTruthy();

      const dialog = root.querySelector<HTMLDialogElement>('misa-command dialog')!;
      dialog.close();
      dialog.dispatchEvent(new Event('close'));
      fixture.detectChanges();

      root.querySelector<HTMLButtonElement>('.collapse-btn')!.click();
      fixture.detectChanges();
      expect(root.querySelector('.rail-jump-chip')).toBeNull();
    });

    it('hides sidebar group headings when no links under them are allowed', () => {
      const fixture = TestBed.createComponent(App);
      const app = fixture.componentInstance;
      const http = TestBed.inject(HttpTestingController);
      app.token = 'test-session';
      app.loadAccountShell();
      http.expectOne(app.api + '/me/profile').flush({
        user_id: 'limited', user_role: 'ADMIN', capabilities: ['chat:read', 'admin.audit:read'],
      });
      fixture.detectChanges();

      const root: HTMLElement = fixture.nativeElement;
      const visibleHeadings = Array.from(root.querySelectorAll('#workspace-nav nav'))
        .filter(nav => !nav.classList.contains('misa-permission-hidden'))
        .map(nav => nav.querySelector('h2')?.textContent?.trim())
        .filter(Boolean);
      expect(visibleHeadings).toEqual(['WORKSPACE', 'MANAGEMENT']);
      expect(root.querySelector('nav[aria-labelledby="nav-market"]')?.classList.contains('misa-permission-hidden')).toBe(true);
      expect(root.querySelector('nav[aria-labelledby="nav-growth"]')?.classList.contains('misa-permission-hidden')).toBe(true);
      expect(root.querySelector('nav[aria-labelledby="nav-library"]')?.classList.contains('misa-permission-hidden')).toBe(true);
      http.verify();
    });
  });
});
