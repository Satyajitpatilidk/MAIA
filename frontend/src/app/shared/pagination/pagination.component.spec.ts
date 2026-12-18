import { TestBed } from '@angular/core/testing';
import { PaginationComponent, pageNumbers } from './pagination.component';

describe('Pagination', () => {
  function setup(total = 886, offset = 0, limit = 50) {
    const fixture = TestBed.createComponent(PaginationComponent);
    const el: HTMLElement = fixture.nativeElement;
    for (const [key, value] of Object.entries({ total, offset, limit }))
      fixture.componentRef.setInput(key, value);
    fixture.detectChanges();
    const emit = vi.spyOn(fixture.componentInstance.requested, 'emit');
    return { el, fixture, emit, p: fixture.componentInstance };
  }
  for (const [total, pages] of [
    [0, 0],
    [1, 1],
    [49, 1],
    [50, 1],
    [51, 2],
    [100, 2],
    [886, 18],
    [50000, 1000],
  ]) {
    it('shows correct controls for ' + total + ' records', () => {
      const { el, p } = setup(total);
      expect(p.pages).toBe(pages);
      expect(el.querySelector('nav') !== null).toBe(total > 0);
      expect(el.querySelector('input') !== null).toBe(pages > 1);
      expect(el.querySelectorAll('button').length).toBeLessThanOrEqual(12);
    });
  }
  it('shows a bounded window with first and last pages', () => {
    expect(pageNumbers(1, 18)).toEqual([1, 2, 3, 4, 5, 0, 18]);
    expect(pageNumbers(9, 18)).toEqual([1, 0, 7, 8, 9, 10, 11, 0, 18]);
    expect(pageNumbers(18, 18)).toEqual([1, 0, 14, 15, 16, 17, 18]);
  });
  it('shows the last partial range and disables forward navigation', () => {
    const { el } = setup(886, 850);
    expect(el.textContent).toContain('851–886');
    expect(el.querySelector<HTMLButtonElement>('[aria-label="Next page"]')?.disabled).toBe(true);
    expect(el.querySelector('[aria-current="page"]')?.textContent?.trim()).toBe('18');
  });
  it('retains the original first record when resizing', () => {
    const { p, emit } = setup(886, 450);
    p.resize(200);
    expect(emit).toHaveBeenCalledWith({ offset: 400, limit: 200 });
  });
  it('honors boundary shortcuts and blocks invalid or repeated jumps', () => {
    const { p, emit, el } = setup(886, 400);
    const current = el.querySelector('[aria-current]')!;
    for (const key of ['Home', 'ArrowLeft', 'ArrowRight', 'End'])
      current.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true }));
    expect(emit.mock.calls.map(([v]) => v.offset)).toEqual([0, 350, 450, 850]);
    emit.mockClear();
    for (const bad of ['', ' ', '0', '-1', '2.5', 'abc', '19', '1e1']) {
      p.jump = bad;
      p.submit();
      expect(p.error).toContain('1 to 18');
    }
    p.jump = '9';
    p.submit();
    expect(emit).not.toHaveBeenCalled();
    p.jump = '18';
    p.submit();
    expect(emit).toHaveBeenCalledWith({ offset: 850, limit: 50 });
    p.loading = true;
    p.go(3);
    p.resize(25);
    expect(emit).toHaveBeenCalledTimes(1);
  });
});
