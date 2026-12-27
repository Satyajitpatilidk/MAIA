import { AccountStorage } from '../../core/account-storage';
import { TestBed } from '@angular/core/testing';
import { of, throwError, Subject } from 'rxjs';
import { ApiService } from '../../core/api.service';
import { GeoComponent } from './geo.component';
import { validIp, mapsUrl, sameNetwork } from './geo-tools';

describe('Geo Locator', () => {
  const row = {
    id: 'row',
    ip: '8.8.8.0/24',
    ip_prefix: '8.8.8.0/24',
    country: 'IN',
    city: 'Pune',
    region: 'Maharashtra',
    lat: 18.52,
    lon: 73.86,
    accuracy_radius: 40,
    details: { precision: 'city', timezone: 'Asia/Kolkata' },
    sources_json: { geolite: { city: 'Pune' }, dbip: { city: 'Mumbai' } },
    reason: 'Different cities',
    confidence: 'medium',
    visit_count: 2,
  };
  const run = {
    id: 'one',
    status: 'complete',
    counts: { unique: 1, private: 0, invalid: 0 },
    results: [row],
    matched: 1,
    filter_counts: { confidence: { all: 1, medium: 1 }, status: { all: 1, ok: 1 } },
  };
  async function setup() {
    const request = vi.fn((method: string, path: string, body?: any) =>
      of(
        path === '/geo/settings'
          ? { max_bytes: 100000, max_rows: 50000 }
          : path === '/geo/upload'
            ? { total: 2, public: 2, headers: ['IP'], mapping: { ipAddress: 'IP' } }
            : path.endsWith('/runs')
              ? { items: [run], offset: 0, total: 1 }
              : path.endsWith('/overrides')
                ? { items: [], offset: 0, total: 0 }
                : run,
      ),
    );
    TestBed.configureTestingModule({
      imports: [GeoComponent],
      providers: [{ provide: ApiService, useValue: { request, listContexts: () => of([]) } }],
    });
    TestBed.inject(AccountStorage).identify('qa-user');
    const fixture = TestBed.createComponent(GeoComponent);
    fixture.detectChanges();
    await fixture.whenStable();
    const el = fixture.nativeElement as HTMLElement;
    const component = fixture.componentInstance;
    const tabs = () => Array.from(el.querySelectorAll<HTMLButtonElement>('[role=tab]'));
    return { fixture, el, component, tabs, request };
  }
  it('supports keyboard tab navigation, focus and wrapping', async () => {
    const { fixture, tabs, el } = await setup();
    tabs()[0].dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight' }));
    fixture.detectChanges();
    expect(document.activeElement).toBe(tabs()[1]);
    expect(tabs()[1].getAttribute('aria-selected')).toBe('true');
    expect(el.querySelector('#geo-input textarea')).toBeTruthy();
    tabs()[1].dispatchEvent(new KeyboardEvent('keydown', { key: 'End' }));
    fixture.detectChanges();
    expect(el.textContent).toContain('Browse files');
    tabs()[2].dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight' }));
    fixture.detectChanges();
    expect(tabs()[0].getAttribute('aria-selected')).toBe('true');
  });
  it('submits single input on form submit and rejects bad addresses', async () => {
    const { component, el, request, fixture } = await setup();
    component.single = '01.02.03.04';
    await component.submit();
    expect(component.error).toContain('IPv4');
    component.single = ' 8.8.8.8 ';
    el.querySelector('form')!.dispatchEvent(new Event('submit', { cancelable: true }));
    await vi.waitFor(() => expect(component.run?.id).toBe('one'));
    fixture.detectChanges();
    expect(request).toHaveBeenCalledWith(
      'POST',
      '/geo/lookup',
      { ips: ['8.8.8.8'], company_id: null, preview: false },
      undefined,
    );
    expect(el.textContent).toContain('Pune');
  });
  it('shows full counts and returns to page one on confidence selection', async () => {
    const { component, el, request, fixture } = await setup();
    component.run = {
      ...run,
      matched: 886,
      filter_counts: { confidence: { all: 886, medium: 12 }, status: { all: 886 } },
    };
    component.pages.results.offset = 400;
    fixture.detectChanges();
    const control = el.querySelector<HTMLButtonElement>('#geo-confidence')!;
    expect(control.textContent).toContain('886');
    control.click();
    fixture.detectChanges();
    const medium = Array.from(
      el.querySelectorAll<HTMLElement>('#geo-confidence-list [role=option]'),
    ).find((o) => o.textContent?.includes('Medium'))!;
    expect(medium.textContent).toContain('12');
    medium.click();
    await vi.waitFor(() => expect(component.pages.results.offset).toBe(0));
    fixture.detectChanges();
    expect(request).toHaveBeenCalledWith(
      'GET',
      '/geo/runs/one',
      null,
      expect.objectContaining({ confidence: 'medium', offset: 0 }),
    );
    expect(el.querySelector('#geo-status .count')?.textContent).toContain('1');
  });
  it('handles keyboard submit of mixed pasted inputs', async () => {
    const { tabs, fixture, component, request, el } = await setup();
    tabs()[1].click();
    component.multiple = '8.8.8.8, bad\n1.1.1.1';
    fixture.detectChanges();
    const area = el.querySelector('textarea')!;
    area.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter' }));
    expect(request).toHaveBeenCalledTimes(1);
    area.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', ctrlKey: true }));
    await vi.waitFor(() => expect(component.run?.id).toBe('one'));
  });
  it('previews upload before committing and maps column names', async () => {
    const { component, tabs, request, fixture, el } = await setup();
    tabs()[2].click();
    component.selectFile(new File(['IP\n8.8.8.8\n1.1.1.1'], 'list.csv'));
    await vi.waitFor(() => expect(component.preview?.total).toBe(2));
    fixture.detectChanges();
    expect(component.mapping.ipAddress).toBe('IP');
    expect(el.textContent).toContain('Start analysis');
    const body = request.mock.calls.at(-1)![2];
    expect(JSON.parse(body.get('options')).preview).toBe(true);
  });
  it('renders detail evidence and only offers maps with city coordinates', async () => {
    const { component, fixture, el } = await setup();
    const panel = el.querySelector('dialog')!;
    panel.showModal = vi.fn();
    component.details(row);
    fixture.detectChanges();
    expect(panel.textContent).toContain('Mumbai');
    expect(panel.textContent).toContain('40 km');
    expect(panel.querySelector('a')?.href).toBe(
      'https://www.google.com/maps/search/?api=1&query=18.52%2C73.86',
    );
    component.details({ ...row, city: null });
    fixture.detectChanges();
    expect(panel.querySelector('a')).toBeNull();
    expect(mapsUrl({ ...row, lat: null })).toBe('');
  });
  it('shows the radius without loading a map and shares only coordinates on request', async () => {
    const { component, fixture, el } = await setup();
    const panel = el.querySelector('dialog')!;
    panel.showModal = vi.fn();
    component.details(row);
    fixture.detectChanges();
    expect(panel.textContent).toContain('Estimated radius ' + row.accuracy_radius + ' km');
    expect(panel.querySelector('iframe, script, .map')).toBeNull();
    const link = panel.querySelector('a')!;
    expect(link.target).toBe('_blank');
    expect(link.rel).toContain('noreferrer');
    expect(link.href).not.toContain(row.ip);
  });
  it('retains input when requests fail', async () => {
    const { component, request } = await setup();
    component.single = '1.1.1.1';
    request.mockReturnValueOnce(throwError(() => ({ error: { detail: 'Unavailable' } })));
    await component.submit();
    expect(component.single).toBe('1.1.1.1');
    expect(component.error).toBe('Unavailable');
  });
  it('opens historical runs and shows the selected audience', async () => {
    const { component, request, fixture, el } = await setup();
    await component.navigate(2);
    expect(component.history[0].id).toBe('one');
    await component.open(component.history[0]);
    request.mockReturnValueOnce(
      of({ total: 1, unit: 'located visits', groups: { Cities: [['Pune', 1]] } }) as any,
    );
    await component.navigate(1);
    fixture.detectChanges();
    expect(el.textContent).toContain('Pune');
    expect(el.textContent).toContain('100%');
  });
  it('ignores late pages and stale errors after filters change', async () => {
    const { component, request } = await setup();
    component.run = run;
    const slow = new Subject<any>();
    const lateError = new Subject<any>();
    request.mockReturnValueOnce(slow as any).mockReturnValueOnce(lateError as any);
    const a = component.changePage('results', { offset: 50, limit: 50 });
    const b = component.changePage('results', { offset: 100, limit: 50 });
    component.search = 'Pune';
    await component.load();
    slow.next({ ...run, matched: 886 });
    lateError.error(new Error('stale'));
    await Promise.all([a, b]);
    expect(component.run.matched).toBe(1);
    expect(component.pages.results.offset).toBe(0);
    expect(component.pageError.results).toBe('');
    expect(component.appliedSearch).toBe('Pune');
  });
  it('keeps the previous page after a failed fetch and retries the requested page', async () => {
    const { component, request } = await setup();
    component.run = { ...run, matched: 886 };
    request.mockReturnValueOnce(throwError(() => ({ error: { detail: 'Temporarily offline' } })));
    await component.changePage('results', { offset: 400, limit: 50 });
    expect(component.pages.results.offset).toBe(0);
    expect(component.exportDisabled).toBe(true);
    expect(component.pageError.results).toContain('offline');
    await component.retry.results?.();
    expect(component.pages.results.offset).toBe(400);
    expect(component.pageError.results).toBe('');
  });
  it('sends the issue offset separately and remembers only the selected size', async () => {
    const { component, request } = await setup();
    component.run = run;
    const key = 'misa.account/qa-user/misa.geo.size.issues';
    const previous = localStorage.getItem(key);
    try {
      component.pages.results.offset = 400;
      await component.changePage('issues', { offset: 100, limit: 25 });
      expect(request).toHaveBeenLastCalledWith(
        'GET',
        '/geo/runs/one',
        null,
        expect.objectContaining({ offset: 400, issue_offset: 100, issue_limit: 25 }),
      );
      expect(localStorage.getItem(key)).toBe('25');
      expect(component.pages.results.offset).toBe(400);
    } finally {
      if (previous === null) localStorage.removeItem(key);
      else localStorage.setItem(key, previous);
    }
  });
  it('checks IPv6, mapped addresses and overlapping network boundaries', () => {
    expect(validIp('2606:4700:4700::1111')).toBe(true);
    expect(validIp('::ffff:8.8.8.8')).toBe(true);
    expect(validIp('1.1.1.1:80')).toBe(false);
    expect(sameNetwork('2606:4700::/32', '2606:4700:4700::/48')).toBe(true);
    expect(sameNetwork('8.8.8.0/24', '8.8.4.0/24')).toBe(false);
  });
});
