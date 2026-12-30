import { TestBed } from '@angular/core/testing';
import { describe, expect, it, vi } from 'vitest';
import { ThemePickerComponent } from './theme-picker.component';

describe('ThemePickerComponent', () => {
  function setup(theme = 'light', lightStyle = 'classic', darkStyle = 'midnight') {
    const fixture = TestBed.createComponent(ThemePickerComponent);
    const component = fixture.componentInstance;
    component.theme = theme;
    component.lightStyle = lightStyle;
    component.darkStyle = darkStyle;
    fixture.detectChanges();
    const root: HTMLElement = fixture.nativeElement;
    const trigger = root.querySelector<HTMLButtonElement>('button.trigger')!;
    return { fixture, component, root, trigger };
  }

  it('renders a horizontal slider with six labelled stops in order and marks the current one', () => {
    const { fixture, root, trigger } = setup('dark', 'classic', 'graphite');
    expect(root.querySelector('#theme-pop')).toBeNull();
    trigger.click();
    fixture.detectChanges();

    const slider = root.querySelector<HTMLInputElement>('#theme-pop input[type="range"]')!;
    expect(slider).toBeTruthy();
    expect(slider.min).toBe('0');
    expect(slider.max).toBe('5');
    expect(slider.step).toBe('1');
    expect(slider.value).toBe('4');
    // Screen readers must hear the theme name, not a number.
    expect(slider.getAttribute('aria-valuetext')).toBe('Graphite');

    const stops = Array.from(root.querySelectorAll<HTMLButtonElement>('#theme-pop .stop-label'));
    expect(stops.map(btn => btn.querySelector('span')?.textContent?.trim())).toEqual([
      'Lavender', 'Peach', 'Cyan', 'Midnight', 'Graphite', 'Black',
    ]);
    expect(stops[4].querySelector('.stop-swatch')?.textContent?.trim()).toBe('✓');
    expect(stops.filter((_, i) => i !== 4).every(btn => btn.querySelector('.stop-swatch')?.textContent?.trim() === '')).toBe(true);
    expect(stops.map(btn => btn.getAttribute('aria-pressed'))).toEqual([
      'false', 'false', 'false', 'false', 'true', 'false',
    ]);
    // Each stop visibly shows its color swatch.
    expect(stops.every(btn => !!btn.querySelector('.stop-swatch'))).toBe(true);
    // The old six-box grid must be replaced.
    expect(root.querySelectorAll('#theme-pop .pop-grid').length).toBe(0);
  });

  it('changes theme immediately when sliding and when clicking a stop label', () => {
    const { fixture, component, root, trigger } = setup('light', 'classic', 'midnight');
    const picked = vi.fn();
    component.pick.subscribe(picked);

    trigger.click();
    fixture.detectChanges();
    const slider = root.querySelector<HTMLInputElement>('#theme-pop input[type="range"]')!;
    const stops = Array.from(root.querySelectorAll<HTMLButtonElement>('#theme-pop .stop-label'));

    slider.value = '2';
    slider.dispatchEvent(new Event('input', { bubbles: true }));
    expect(picked).toHaveBeenLastCalledWith(expect.objectContaining({ name: 'Cyan', mode: 'light', style: 'mint' }));

    stops[5].click();
    expect(picked).toHaveBeenLastCalledWith(expect.objectContaining({ name: 'Black', mode: 'dark', style: 'black' }));
  });

  it('supports keyboard Arrow, Home, End and Escape returning focus to the trigger', () => {
    const { fixture, component, root, trigger } = setup('light', 'sand', 'midnight');
    const picked = vi.fn();
    component.pick.subscribe(picked);

    trigger.click();
    fixture.detectChanges();
    const slider = root.querySelector<HTMLInputElement>('#theme-pop input[type="range"]')!;

    slider.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }));
    expect(picked).toHaveBeenLastCalledWith(expect.objectContaining({ name: 'Cyan', mode: 'light', style: 'mint' }));
    component.theme = 'light';
    component.lightStyle = 'mint';
    fixture.detectChanges();
    expect(slider.getAttribute('aria-valuetext')).toBe('Cyan');

    slider.dispatchEvent(new KeyboardEvent('keydown', { key: 'End', bubbles: true }));
    expect(picked).toHaveBeenLastCalledWith(expect.objectContaining({ name: 'Black', mode: 'dark', style: 'black' }));
    component.theme = 'dark';
    component.darkStyle = 'black';
    fixture.detectChanges();
    expect(slider.getAttribute('aria-valuetext')).toBe('Black');

    slider.dispatchEvent(new KeyboardEvent('keydown', { key: 'Home', bubbles: true }));
    expect(picked).toHaveBeenLastCalledWith(expect.objectContaining({ name: 'Lavender', mode: 'light', style: 'classic' }));
    component.theme = 'light';
    component.lightStyle = 'classic';
    fixture.detectChanges();
    expect(slider.getAttribute('aria-valuetext')).toBe('Lavender');

    slider.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', bubbles: true }));
    expect(picked).toHaveBeenLastCalledWith(expect.objectContaining({ name: 'Lavender', mode: 'light', style: 'classic' }));

    slider.focus();
    slider.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    fixture.detectChanges();
    expect(root.querySelector('#theme-pop')).toBeNull();
    expect(document.activeElement).toBe(trigger);
  });

  it('closes when clicking outside the picker', () => {
    const { fixture, root, trigger } = setup();
    trigger.click();
    fixture.detectChanges();
    expect(root.querySelector('#theme-pop')).not.toBeNull();

    document.body.click();
    fixture.detectChanges();
    expect(root.querySelector('#theme-pop')).toBeNull();
  });
});
