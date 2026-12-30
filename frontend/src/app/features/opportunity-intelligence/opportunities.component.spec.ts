import { AccountStorage } from '../../core/account-storage';
import { Unsaved } from '../../core/unsaved';
import { TestBed } from '@angular/core/testing';
import { of, throwError } from 'rxjs';
import { ApiService } from '../../core/api.service';
import { discussionWindow, googleDateTerms } from './discussion-window';
import { SecurityContext } from '@angular/core';
import { GOOGLE_COOLDOWN_MS, GoogleCooldown } from './google-search';
import { DomSanitizer } from '@angular/platform-browser';
import {
  OpportunitiesComponent,
  googleRedditSearch,
  redditSearch,
  timeWindow,
} from './opportunities.component';

describe('Opportunity Intelligence', () => {
  beforeEach(() => sessionStorage.removeItem('misa.account/qa-user/maia.google.nextLaunch'));
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    sessionStorage.removeItem('misa.account/qa-user/maia.google.nextLaunch');
  });

  it('restores only the deadline after remount and stops timers on teardown', () => {
    vi.useFakeTimers();
    TestBed.configureTestingModule({ providers: [GoogleCooldown] });
    TestBed.inject(AccountStorage).identify('qa-user');
    const create = () => TestBed.runInInjectionContext(() => new GoogleCooldown());
    const first = create();
    expect(first.begin()).toBe(true);
    expect(first.seconds()).toBe(15);
    expect(first.begin()).toBe(false);
    vi.advanceTimersByTime(5000);
    first.ngOnDestroy();
    expect(vi.getTimerCount()).toBe(0);
    const next = create();
    expect(next.seconds()).toBe(10);
    vi.advanceTimersByTime(9999);
    expect(next.begin()).toBe(false);
    vi.advanceTimersByTime(1);
    expect(next.seconds()).toBe(0);
    expect(sessionStorage.getItem('misa.account/qa-user/maia.google.nextLaunch')).toBeNull();
    expect(next.begin()).toBe(true);
    next.ngOnDestroy();
  });

  it('keeps the guard in memory if storage fails and resyncs after the tab sleeps', () => {
    vi.useFakeTimers();
    TestBed.configureTestingModule({
      providers: [GoogleCooldown, { provide: GOOGLE_COOLDOWN_MS, useValue: 2500 }],
    });
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    const guard = TestBed.inject(GoogleCooldown);
    expect(guard.begin()).toBe(true);
    expect(guard.seconds()).toBe(3);
    expect(guard.begin()).toBe(false);
    vi.setSystemTime(Date.now() + 3000);
    guard.sync();
    expect(guard.seconds()).toBe(0);
    expect(vi.getTimerCount()).toBe(0);
  });

  it('preserves one frame through edits, saves and verification, with explicit refresh only', async () => {
    const request = vi
      .fn()
      .mockReturnValueOnce(
        of({
          browser_only: true,
          google_cx: 'demo-engine',
          permissions: ['review', 'discover'],
          providers: {},
          offerings: [],
          bookmarks: [],
          leads: [],
          config: { revision: 0, sources: [], queries: [], offerings: [] },
        }),
      )
      .mockReturnValueOnce(
        of({ bookmarks: ['https://www.reddit.com/comments/xyz/'], revision: 1 }),
      );
    TestBed.configureTestingModule({
      imports: [OpportunitiesComponent],
      providers: [
        {
          provide: ApiService,
          useValue: { listContexts: () => of([{ id: 'c1', name: 'Company' }]), request },
        },
      ],
    });
    const fixture = TestBed.createComponent(OpportunitiesComponent);
    const page = fixture.componentInstance;
    const root = fixture.nativeElement;
    const render = () => {
      fixture.changeDetectorRef.markForCheck();
      fixture.detectChanges();
    };
    render();
    await vi.waitFor(() => expect(page.data).toBeDefined());
    await fixture.whenStable();
    const launch = root.querySelector('.google-launch');
    expect(launch.disabled).toBe(true);
    page.showGoogle();
    expect(page.cooldown.seconds()).toBe(0);
    const text = root.querySelector('.search-grid input');
    function edit(value: string) {
      text.value = value;
      text.dispatchEvent(new Event('input'));
      render();
    }
    edit('ERP "small business"');
    launch.click();
    render();
    const frame = root.querySelector('iframe');
    const url = frame.src;
    expect(root.querySelector('.google-refresh').disabled).toBe(true);
    expect(root.querySelector('.verification-help a').href).toBe(page.googleUrl);
    for (let n = 0; n < 5; n++) launch.click();
    render();
    expect(document.activeElement).toBe(root.querySelector('.google-results h2'));
    expect(root.querySelectorAll('iframe')).toHaveLength(1);
    expect(frame.src).toBe(url);
    edit('changed');
    expect(root.querySelector('.google-results').hidden).toBe(true);
    expect(launch.disabled).toBe(true);
    page.showGoogle();
    expect(frame.src).toBe(url);
    edit('  ERP "small business"  ');
    page.redditSort = 'relevance';
    page.contentType = 'comments';
    render();
    expect(root.querySelector('.google-results').hidden).toBe(false);
    expect(root.querySelector('iframe')).toBe(frame);
    page.bookmark('save', 'https://www.reddit.com/comments/xyz/');
    await vi.waitFor(() => expect(page.busy).toBe(''));
    await fixture.whenStable();
    render();
    expect(root.querySelector('iframe')).toBe(frame);
    expect(frame.src).toBe(url);
    vi.useFakeTimers();
    vi.setSystemTime(Date.now() + 16000);
    page.updateCooldown();
    render();
    expect(root.querySelector('.google-refresh').disabled).toBe(false);
    launch.click();
    render();
    expect(frame.src).toBe(url);
    root.querySelector('.google-refresh').click();
    render();
    expect(root.querySelector('iframe').src).not.toBe(url);
    expect(page.cooldown.seconds()).toBe(15);
    page.data.permissions = [];
    window.dispatchEvent(new Event('focus'));
    render();
    expect(root.querySelector('iframe')).toBeNull();
    expect(page.googleSearch).toBeNull();
    expect(request).toHaveBeenCalledTimes(2);
    fixture.destroy();
  });
  it('separates company results, handles midnight and never relaunches on expiry', async () => {
    const workspace = {
      browser_only: true,
      google_cx: 'demo-engine',
      permissions: ['discover'],
      providers: {},
      offerings: [],
      bookmarks: [],
      leads: [],
      config: { revision: 0, sources: [], queries: [], offerings: [] },
    } as const;
    const request = vi.fn().mockReturnValue(of(workspace));
    TestBed.configureTestingModule({
      imports: [OpportunitiesComponent],
      providers: [
        {
          provide: ApiService,
          useValue: {
            listContexts: () =>
              of([
                { id: 'c1', name: 'First' },
                { id: 'c2', name: 'Second' },
              ]),
            request,
          },
        },
      ],
    });
    const fixture = TestBed.createComponent(OpportunitiesComponent);
    const page = fixture.componentInstance;
    fixture.detectChanges();
    await vi.waitFor(() => expect(page.data).toBeDefined());
    await fixture.whenStable();
    vi.useFakeTimers();
    vi.setSystemTime(new Date(2026, 11, 15, 23, 59, 55));
    page.phrase = 'Payroll';
    page.community = 'r/Business';
    page.showGoogle();
    const original = page.googleFrame;
    expect(original).toBeTruthy();
    page.community = 'business';
    expect(page.sameGoogleSearch).toBe(true);
    page.redditTime = 'custom';
    page.rangeFrom = '2026-12-09';
    page.rangeTo = '2026-12-15';
    expect(page.sameGoogleSearch).toBe(true);
    page.redditTime = 'week';
    vi.advanceTimersByTime(6000);
    expect(page.sameGoogleSearch).toBe(false);
    expect(page.googleFrame).toBe(original);
    await page.load('c2');
    expect(page.googleSearch).toBeNull();
    page.phrase = 'Payroll';
    page.showGoogle();
    expect(page.googleFrame).toBeNull();
    vi.advanceTimersByTime(9000);
    expect(page.cooldown.seconds()).toBe(0);
    expect(page.googleFrame).toBeNull();
    page.showGoogle();
    expect(page.googleSearch?.company).toBe('c2');
    page.show('Saved Leads');
    expect(page.googleSearch).toBeNull();
    expect(request).toHaveBeenCalledTimes(2);
    fixture.destroy();
  });
  it('resolves calendar windows at local midnight and clamps short months', () => {
    const now = new Date(2026, 11, 15, 0, 1);
    const week = discussionWindow('week', now);
    expect(week.label).toBe('2026-12-09 – 2026-12-15');
    expect(googleDateTerms(week)).toBe(' after:2026-12-08 before:2026-12-16');
    expect(discussionWindow('thisMonth', now).start).toBe('2026-12-01');
    expect(discussionWindow('month', new Date(2024, 2, 31)).start).toBe('2024-03-01');
    expect(discussionWindow('year', new Date(2024, 1, 29)).start).toBe('2023-03-01');
    expect(discussionWindow('week', new Date(2026, 2, 10)).start).toBe('2026-03-04');
    expect(discussionWindow('week', new Date(2026, 0, 1)).start).toBe('2025-12-26');
    expect(googleDateTerms(discussionWindow('all', now))).toBe('');
  });
  it('rejects impossible, incomplete, future and reversed dates without broadening the search', () => {
    const now = new Date(2026, 11, 15);
    for (const [a, b] of [
      ['', ''],
      ['2026-02-29', '2026-03-01'],
      ['2026-12-16', '2026-12-16'],
      ['2026-02-02', '2026-02-01'],
    ]) {
      const range = discussionWindow('custom', now, a, b);
      expect(range.error).toBeTruthy();
      expect(googleRedditSearch('', 'ERP', 'custom', range)).toBe('');
    }
    const single = discussionWindow('custom', now, '2024-02-29', '2024-02-29');
    expect(single.error).toBe('');
    expect(
      new URL(googleRedditSearch('ERP', 'help', 'custom', single)).searchParams.get('q'),
    ).toContain('after:2024-02-28 before:2024-03-01');
    expect(redditSearch('ERP', 'help', 'posts', 'custom', 'new')).toBe('');
    for (const key of ['hour', '6h', '12h', 'day']) {
      expect(discussionWindow(key, now).inline).toBe(false);
      expect(!!googleRedditSearch('ERP', 'help', key)).toBe(['hour', 'day'].includes(key));
    }
  });
  it('builds Google searches with subreddit scope, encoded text and optional recency', () => {
    const url = new URL(googleRedditSearch('r/ERP', 'a & b', 'week'));
    expect(url.hostname).toBe('www.google.com');
    expect(url.searchParams.get('q')).toBe('site:reddit.com/r/ERP/comments/ a & b');
    expect(url.searchParams.get('tbs')).toBe('qdr:w');
    expect(googleRedditSearch('', 'ERP software recommendations', 'all')).not.toContain('tbs=');
    expect(googleRedditSearch('bad/url', 'ERP', 'day')).toBe('');
    expect(googleRedditSearch('', '', 'day')).toBe('');
  });
  it('encodes phrases and restricts communities to Reddit', () => {
    const url = new URL(redditSearch('r/ERP', 'a&b #1', 'comments', 'week', 'new'));
    expect(url.pathname).toBe('/r/ERP/search/');
    expect(url.searchParams.get('q')).toBe('a&b #1');
    expect(url.searchParams.get('restrict_sr')).toBe('1');
    expect(url.searchParams.get('type')).toBe('comments');
    expect(redditSearch('https://evil.test', 'help', 'posts', 'day', 'new')).toBe('');
    expect(redditSearch('ERP', '', 'posts', 'day', 'new')).toBe(
      'https://www.reddit.com/r/ERP/new/',
    );
    expect(redditSearch('', 'help', 'posts', 'day', 'new')).not.toContain('restrict_sr');
  });

  it('opens browser search with X paused and saves just a discussion link', async () => {
    const url = 'https://www.reddit.com/comments/abc/';
    const request = vi
      .fn()
      .mockReturnValueOnce(
        of({
          browser_only: true,
          bookmarks: [],
          permissions: ['review', 'discover'],
          leads: [],
          providers: {},
          offerings: [{ id: 'a', name: 'Payroll' }],
          config: { revision: 0, sources: [], queries: [], offerings: [] },
        }),
      )
      .mockReturnValueOnce(of({ bookmarks: [url], revision: 1 }));
    TestBed.configureTestingModule({
      imports: [OpportunitiesComponent],
      providers: [
        {
          provide: ApiService,
          useValue: { listContexts: () => of([{ id: 'c1', name: 'Example' }]), request },
        },
      ],
    });
    const fixture = TestBed.createComponent(OpportunitiesComponent);
    fixture.detectChanges();
    const page = fixture.componentInstance;
    await vi.waitFor(() => expect(page.data).toBeDefined());
    await fixture.whenStable();
    const root = fixture.nativeElement;
    const choices = root.querySelector('select[aria-label="Company queries"]');
    choices.selectedIndex = 1;
    choices.dispatchEvent(new Event('change'));
    await fixture.whenStable();
    expect(page.phrase).toBe('looking for Payroll');
    expect(root.querySelector('.platform:disabled').textContent).toContain('Paused');
    expect(root.querySelector('a.launch').href).toContain('looking+for+Payroll');
    expect(root.querySelector('a.google-search').href).toContain(
      'www.google.com/search?q=site%3Areddit.com%2Fr%2F+looking+for+Payroll',
    );
    expect(page.googleFrame).toBeNull();
    page.data.google_cx = 'demo-engine';
    page.showGoogle();
    expect(page.googleFrame).toBeTruthy();
    const params = () =>
      new URL(
        TestBed.inject(DomSanitizer).sanitize(SecurityContext.RESOURCE_URL, page.googleFrame)!,
        'https://example.org',
      ).searchParams;
    expect(params().get('q')).toContain(' after:');
    expect(params().get('start')).toBe(page.dates.start);
    page.clearPreviews();
    page.redditTime = 'day';
    page.showGoogle();
    expect(page.googleFrame).toBeNull();
    page.redditTime = 'all';
    page.showGoogle();
    expect(page.googleFrame).toBeNull();
    const clock = vi.spyOn(Date, 'now').mockReturnValue(Date.now() + 16000);
    page.showGoogle();
    clock.mockRestore();
    expect(params().has('start')).toBe(false);
    expect(params().get('q')).not.toContain('after:');
    page.clearPreviews();
    expect(page.googleFrame).toBeNull();
    expect(request).toHaveBeenCalledTimes(1);
    page.bookmark('save', url);
    await vi.waitFor(() => expect(page.data.bookmarks).toEqual([url]));
    expect(request).toHaveBeenLastCalledWith('POST', '/opportunities/c1/bookmarks', {
      action: 'save',
      url,
      revision: 0,
    });
    expect(page.config.revision).toBe(1);
  });
  it('shows temporary cards, saves only the URL and clears stale search results', async () => {
    const url = 'https://www.reddit.com/r/shop/comments/ab/';
    const cards = [
      {
        url,
        title: 'Shop software',
        snippet: 'Looking for stock tools',
        community: 'r/shop',
        kind: 'Post',
      },
      {
        url: url.replace('/ab/', '/cd/'),
        title: 'Other tools',
        snippet: '',
        community: 'r/shop',
        kind: 'Post',
      },
    ];
    const request = vi
      .fn()
      .mockReturnValueOnce(
        of({
          browser_only: true,
          bookmarks: [],
          permissions: ['discover', 'review'],
          leads: [],
          providers: {},
          offerings: [],
          config: { revision: 0, sources: [], queries: [], offerings: [] },
        }),
      )
      .mockReturnValueOnce(of({ results: cards }))
      .mockReturnValueOnce(of({ bookmarks: [url], revision: 1 }))
      .mockReturnValueOnce(throwError(() => ({ error: { detail: 'Quota reached' } })))
      .mockReturnValueOnce(of({ results: [] }));
    TestBed.configureTestingModule({
      imports: [OpportunitiesComponent],
      providers: [
        {
          provide: ApiService,
          useValue: { listContexts: () => of([{ id: 'c1', name: 'Store' }]), request },
        },
      ],
    });
    const fixture = TestBed.createComponent(OpportunitiesComponent);
    fixture.detectChanges();
    await vi.waitFor(() => expect(fixture.componentInstance.data).toBeDefined());
    await fixture.whenStable();
    const root = fixture.nativeElement;
    const input = root.querySelector('.search-grid input');
    input.value = 'stock tools';
    input.dispatchEvent(new Event('input'));
    await fixture.whenStable();
    const search = root.querySelector('button.search-discussions');
    expect(request).toHaveBeenCalledTimes(1);
    search.click();
    await vi.waitFor(() => expect(root.querySelectorAll('.discussion').length).toBe(2));
    expect(request).toHaveBeenLastCalledWith('POST', '/opportunities/c1/reddit-search', {
      phrase: 'stock tools',
      community: '',
      period: 'week',
      order: 'new',
      kind: 'posts',
    });
    expect(root.querySelector('.discussion h3 a').href).toBe(url);
    expect(root.querySelector('.discussion h3 a').target).toBe('_blank');
    expect(root.textContent).toContain('Looking for stock tools');
    expect(root.textContent).toContain('No excerpt available');
    root.querySelector('.discussion button').click();
    await vi.waitFor(() =>
      expect(root.querySelector('.discussion button').textContent).toContain('Saved'),
    );
    expect(request).toHaveBeenLastCalledWith('POST', '/opportunities/c1/bookmarks', {
      action: 'save',
      url,
      revision: 0,
    });
    input.value = 'new question';
    input.dispatchEvent(new Event('input'));
    await fixture.whenStable();
    expect(root.querySelector('.discussion')).toBeNull();
    search.click();
    await vi.waitFor(() => expect(root.textContent).toContain('Quota reached'));
    expect(root.querySelector('a.launch')).toBeTruthy();
    search.click();
    await vi.waitFor(() => expect(root.textContent).toContain('No indexed discussions'));
  });

  it('uses elapsed hours and local calendar boundaries', () => {
    const now = new Date(2026, 11, 15, 14, 30);
    expect(Date.parse(timeWindow('12h', now, '', '').start)).toBe(now.getTime() - 12 * 3600000);
    expect(timeWindow('This month', now, '', '').start).toBe(new Date(2026, 11, 1).toISOString());
    expect(() => timeWindow('Custom', now, '', '')).toThrow();
  });
  it('loads company-scoped settings and keeps manual sources when suggestions overlap', async () => {
    const request = vi.fn().mockReturnValue(
      of({
        providers: {},
        offerings: [],
        leads: [],
        config: {
          sources: [],
          queries: [],
          offerings: [],
          kinds: [],
          mode: 'Hybrid',
          method: 'Both',
        },
      }),
    );
    TestBed.configureTestingModule({
      imports: [OpportunitiesComponent],
      providers: [
        {
          provide: ApiService,
          useValue: { listContexts: () => of([{ id: 'c1', name: 'Example' }]), request },
        },
      ],
    });
    const fixture = TestBed.createComponent(OpportunitiesComponent);
    fixture.detectChanges();
    await vi.waitFor(() => expect(fixture.componentInstance.data).toBeDefined());
    await fixture.whenStable();
    fixture.detectChanges();
    const page = fixture.componentInstance;
    expect(request).toHaveBeenCalledWith('GET', '/opportunities/c1');
    page.add(page.config.sources, 'r/logistics');
    page.add(page.config.sources, 'r/Logistics', 'AI');
    expect(page.config.sources.map((s) => s.origin)).toEqual(['Manual']);
    expect(fixture.nativeElement.textContent).toContain('Configure discovery');
  });

  async function reviewFixture(overrides: Record<string, unknown> = {}) {
    const lead = {
      id: 'l1',
      sources: ['r/shop'],
      score: 90,
      published: new Date().toISOString(),
      status: 'New',
      author: 'u/example',
      text: 'Need inventory management',
      terms: ['inventory'],
      queries: ['need'],
      methods: ['Both'],
      workflow: { draft: { message: 'Draft response', sender: 'Manual', state: 'Draft' } },
      factors: { intent: 20 },
    };
    const dashboard: Record<string, unknown> = {
      providers: {},
      leads: [lead],
      permissions: ['analytics', 'export'],
      senders: {},
      offerings: [{ name: 'Inventory', id: 'o1' }],
      competitors: [],
      campaigns: [],
      runs: [],
      websites: [],
      config: {
        sources: [{ value: 'r/shop', enabled: true }],
        queries: [],
        offerings: [],
        kinds: [],
        mode: 'Hybrid',
        competitors: [],
        method: 'Both',
        platform: 'All',
        limit: 30,
      } as Record<string, unknown>,
    };
    const request = vi
      .fn()
      .mockImplementation((_method: string, url: string) =>
        of(
          url.endsWith('analytics')
            ? { counts: { hot: 1 }, dimensions: [], topics: [] }
          : { ...dashboard, ...overrides },
        ),
      );
    TestBed.configureTestingModule({
      imports: [OpportunitiesComponent],
      providers: [
        {
          provide: ApiService,
          useValue: { listContexts: () => of([{ id: 'c1', name: 'Warehouse' }]), request },
        },
      ],
    });
    const fixture = TestBed.createComponent(OpportunitiesComponent);
    fixture.detectChanges();
    const page = fixture.componentInstance;
    await vi.waitFor(() => expect(page.data).toBeDefined());
    await fixture.whenStable();
    fixture.detectChanges();
    return { fixture, page, request };
  }

  it('explains browser-only account verification and leaves disconnect available', async () => {
    const { fixture, page, request } = await reviewFixture({
      browser_only: true,
      permissions: ['connect'],
      senders: { '@paused': false, '@linked': true },
    });
    page.show('Outreach');
    fixture.detectChanges();
    const root = fixture.nativeElement as HTMLElement;
    const button = (label: string) => Array.from(root.querySelectorAll('button')).find(
      item => item.textContent?.trim() === label,
    )!;
    const connect = button('Verify & connect') as HTMLButtonElement;
    const disconnect = button('Disconnect') as HTMLButtonElement;

    expect(connect.disabled).toBe(true);
    expect(root.textContent).toContain('Account verification is paused in browser-only mode.');
    connect.click();
    await fixture.whenStable();
    expect(request).not.toHaveBeenCalledWith(
      'POST', '/opportunities/c1/accounts', expect.objectContaining({ connected: true }),
    );

    expect(disconnect.disabled).toBe(false);
    disconnect.click();
    await fixture.whenStable();
    expect(request).toHaveBeenCalledWith(
      'POST', '/opportunities/c1/accounts', { sender: '@linked', connected: false },
    );
    expect(root.textContent).not.toContain('The current data has changed.');
  });

  it('keeps account verification enabled when browser-only mode is off', async () => {
    const { fixture, page, request } = await reviewFixture({
      browser_only: false,
      permissions: ['connect'],
      senders: { '@official': false },
    });
    page.show('Outreach');
    fixture.detectChanges();
    const root = fixture.nativeElement as HTMLElement;
    const connect = Array.from(root.querySelectorAll('button')).find(
      item => item.textContent?.trim() === 'Verify & connect',
    ) as HTMLButtonElement;

    expect(connect.disabled).toBe(false);
    expect(root.textContent).not.toContain('Account verification is paused in browser-only mode.');
    connect.click();
    await fixture.whenStable();
    expect(request).toHaveBeenCalledWith(
      'POST', '/opportunities/c1/accounts', { sender: '@official', connected: true },
    );
  });

  it('never posts a stale note or draft when switching leads, even with identical saved text', async () => {
    const { fixture, page, request } = await reviewFixture();
    const first = page.active;
    const second = { ...structuredClone(first), id: 'l2', author: 'u/second', version_id: 2 };
    page.data.leads.push(second);
    const root: HTMLElement = fixture.nativeElement;
    const field = (label: string) => root.querySelector<HTMLTextAreaElement>(`textarea[aria-label="${label}"]`)!;
    const edit = (label: string, text: string) => {
      const control = field(label);
      control.value = text;
      control.dispatchEvent(new Event('input', { bubbles: true }));
    };
    const button = (text: string) => Array.from(root.querySelectorAll('button'))
      .find(item => item.textContent.trim() === text)!;
    const dirty = () => !window.dispatchEvent(new Event('beforeunload', { cancelable: true }));
    request.mockClear();
    edit('Internal notes', 'A private note');
    edit('Reply', 'A draft');
    page.results({
      id: 'r1', name: 'Background run', created_at: first.published, status: 'Completed',
      ids: ['l2'], leads: [second], retrieved: 1, duplicates: 0, warnings: [],
      sources: ['r/shop'], checkpoints: {}, reserved: 0,
    }, false);
    fixture.detectChanges();
    expect(page.active).toBe(first);
    expect(field('Internal notes').value).toBe('A private note');
    expect(field('Reply').value).toBe('A draft');
    // jsdom lacks showModal. Only substitute the user's answer to the guard.
    const confirm = vi.spyOn(TestBed.inject(Unsaved), 'confirm').mockResolvedValueOnce(true);
    page.selectLead(second.id);
    await Promise.resolve();
    expect(confirm).toHaveBeenCalledOnce();
    confirm.mockRestore();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(page.active.id).toBe('l2');
    expect(field('Internal notes').value).toBe('');
    expect(field('Reply').value).toBe('Draft response');
    page.review(first, 'Saved', 'stale');
    page.draft(first, 'edit', 'Manual', 'Professional', 'stale');
    expect(request).not.toHaveBeenCalled();

    edit('Internal notes', 'B note');
    edit('Reply', 'B draft');
    request.mockReturnValueOnce(throwError(() => ({ status: 422 })));
    button('Save notes & review').click();
    await fixture.whenStable();
    expect(dirty()).toBe(true);
    expect(field('Internal notes').value).toBe('B note');
    request.mockReturnValueOnce(of({ notes: 'B note' }));
    const save = button('Save notes & review');
    save.click();
    save.click();
    await fixture.whenStable();
    expect(request).toHaveBeenCalledTimes(2);
    expect(request).toHaveBeenLastCalledWith('PATCH', '/opportunities/c1/leads/l2',
      expect.objectContaining({ notes: 'B note', version_id: 2 }));
    expect(dirty()).toBe(true);
    request.mockReturnValueOnce(of({}));
    button('Save reply draft').click();
    await fixture.whenStable();
    expect(request).toHaveBeenCalledTimes(3);
    expect(request).toHaveBeenLastCalledWith('POST', '/opportunities/c1/leads/l2/outreach',
      expect.objectContaining({ action: 'edit', message: 'B draft' }));
    expect(dirty()).toBe(false);
    expect(first.notes).toBeUndefined();
    expect(first.workflow.draft.message).toBe('Draft response');
  });

  it('reviews leads and renders campaign, outreach and reporting views', async () => {
    const { fixture, page } = await reviewFixture();
    expect(fixture.nativeElement.textContent).toContain('Lead review');
    for (const [tab, expected] of [
      ['Source Watchlist', 'Add source'],
      ['Query Studio', 'Add query'],
      ['Automation', 'Run history'],
      ['Outreach', 'Review queue'],
      ['Analytics', 'Performance by segment'],
      ['Market Intelligence', 'Customer language'],
    ]) {
      const buttons: HTMLButtonElement[] = Array.from(
        fixture.nativeElement.querySelectorAll('nav button'),
      );
      buttons.find((button) => button.textContent.trim() === tab).click();
      await vi.waitFor(() => expect(page.busy).toBe(''));
      await fixture.whenStable();
      fixture.detectChanges();
      expect(fixture.nativeElement.textContent).toContain(expected);
    }
    page.openLead(page.data.leads[0]);
    expect(page.tab).toBe('Lead Inbox');
    expect(page.active.id).toBe('l1');
    fixture.detectChanges();
    const notes: HTMLTextAreaElement = fixture.nativeElement.querySelector('[aria-label="Internal notes"]');
    const original = notes.value;
    expect(original).toBe('');
    const warns = () => !window.dispatchEvent(new Event('beforeunload', { cancelable: true }));
    notes.value = 'Keep while sorting';
    notes.dispatchEvent(new Event('input', { bubbles: true }));
    const sort = fixture.nativeElement.querySelector('[aria-label="Sort leads"]');
    page.setLeadOrder('sort', 'Newest', sort);
    fixture.detectChanges();
    expect(page.sort).toBe('Newest');
    expect(notes.value).toBe('Keep while sorting');
    expect(warns()).toBe(true);
    notes.value = original;
    notes.dispatchEvent(new Event('input', { bubbles: true }));
    expect(warns()).toBe(false);
  });
});
