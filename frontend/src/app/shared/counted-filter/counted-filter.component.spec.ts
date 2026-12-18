import { TestBed } from '@angular/core/testing';
import { CountedFilterComponent } from './counted-filter.component';

describe('Counted filter', () => {
  function setup() {
    const f = TestBed.createComponent(CountedFilterComponent);
    const options = ['All levels', 'Verified by team', 'High', 'Medium', 'Low', 'Unknown'].map(
      (label, i) => ({ value: i ? label.toLowerCase().split(' ')[0] : '', label }),
    );
    for (const [k, v] of Object.entries({
      controlId: 'test',
      label: 'Confidence',
      options,
      counts: { all: 50000, high: 49988, medium: 12, unknown: 0, low: 0, verified: 0 },
      value: 'medium',
    }))
      f.componentRef.setInput(k, v);
    f.detectChanges();
    const element = f.nativeElement as HTMLElement;
    const trigger = element.querySelector('button')!;
    const emit = vi.spyOn(f.componentInstance.valueChange, 'emit');
    const press = (key: string) => {
      trigger.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }));
      f.detectChanges();
    };
    return { f, element, trigger, emit, press };
  }
  it('displays formatted counts, selected value and zero counts', () => {
    const { element, trigger, f } = setup();
    expect(trigger.textContent).toContain('Medium');
    expect(trigger.textContent).toContain('12');
    trigger.click();
    f.detectChanges();
    expect(trigger.getAttribute('aria-expanded')).toBe('true');
    expect(element.querySelector('[aria-selected=true]')?.textContent).toContain('Medium');
    expect(element.querySelector('[role=option]')?.textContent).toContain('50,000');
    expect(element.querySelectorAll('.empty').length).toBe(3);
  });
  it('does not fabricate zero counts while awaiting data', () => {
    const { f, trigger } = setup();
    f.componentRef.setInput('counts', undefined);
    f.detectChanges();
    expect(trigger.textContent).toContain('—');
  });
  it('cancels with Escape or Tab and commits only with explicit selection', () => {
    const { press, trigger, emit } = setup();
    press('Enter');
    press('ArrowDown');
    expect(trigger.getAttribute('aria-activedescendant')).toBe('test-option-4');
    press('Escape');
    press(' ');
    press('End');
    press('Tab');
    expect(emit).not.toHaveBeenCalled();
    expect(trigger.getAttribute('aria-expanded')).toBe('false');
    press('Home');
    press('ArrowDown');
    press('Enter');
    expect(emit).toHaveBeenCalledWith('verified');
    press('End');
    press('ArrowUp');
    press(' ');
    expect(emit).toHaveBeenLastCalledWith('low');
  });
  it('supports typeahead, outside dismissal and mouse selection', () => {
    const { press, element, trigger, emit, f } = setup();
    press('h');
    press('Enter');
    expect(emit).toHaveBeenCalledWith('high');
    press('v');
    document.body.dispatchEvent(new Event('pointerdown', { bubbles: true }));
    f.detectChanges();
    expect(trigger.getAttribute('aria-expanded')).toBe('false');
    trigger.click();
    f.detectChanges();
    element.querySelectorAll<HTMLElement>('[role=option]')[5].click();
    expect(emit).toHaveBeenLastCalledWith('unknown');
    expect(document.activeElement).toBe(trigger);
  });
});
