import { TestBed } from '@angular/core/testing';
import { Subject, of, throwError } from 'rxjs';
import { TrafficComponent } from './traffic.component';
import { ApiService } from '../../core/api.service';

describe('Traffic intelligence', () => {
  const data = {
    items: [] as never[],
    total: 100,
    trend: [{ date: '2026-01-01', counts: { human: 18, unknown: 82 }, total: 100 }],
    counts: {
      host: { all: 100, 'example.org': 100 },
      kind: { all: 100, human: 18 },
      verification: { all: 100 },
    },
    groups: [] as never[],
  };
  async function setup() {
    const request = vi.fn().mockReturnValue(of(data));
    TestBed.configureTestingModule({
      imports: [TrafficComponent],
      providers: [{ provide: ApiService, useValue: { request } }],
    });
    const fixture = TestBed.createComponent(TrafficComponent);
    fixture.componentRef.setInput('runId', 'example');
    fixture.componentRef.setInput('summary', { feeds: {}, requests: 100, indicators: 4 });
    fixture.detectChanges();
    await fixture.whenStable();
    return { request, fixture, component: fixture.componentInstance };
  }
  it('resets filters and sends a page one request after a type change', async () => {
    const { request, component } = await setup();
    component.page = { limit: 25, offset: 50 };
    await component.filterChanged('kind', 'human');
    expect(request).toHaveBeenLastCalledWith(
      'GET',
      '/geo/runs/example/traffic',
      null,
      expect.objectContaining({ kind: 'human', offset: 0, limit: 25 }),
    );
    await component.reset();
    expect(component.kind).toBe('');
  });
  it('rejects stale results after switching units', async () => {
    const { request, component } = await setup();
    const pending = new Subject();
    request.mockReturnValueOnce(pending);
    const old = component.load();
    component.unit = 'sessions';
    await component.load();
    pending.next({ ...data, total: 5 });
    await old;
    expect(component.report?.total).toBe(100);
    expect(component.loading).toBe(false);
  });
  it('hides old counts on error and supports retry', async () => {
    const { request, component, fixture } = await setup();
    request.mockReturnValueOnce(throwError(() => new Error()));
    await component.load();
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('[role=alert]')).toBeTruthy();
    expect(component.report).toBeUndefined();
    await component.load();
    expect(component.error).toBe('');
  });
});
