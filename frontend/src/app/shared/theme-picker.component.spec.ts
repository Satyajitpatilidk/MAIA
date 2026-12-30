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

  it('lists the six choices in the required order and marks the selected one', () => {
    const { fixture, root, trigger } = setup('dark', 'classic', 'graphite');
    expect(root.querySelector('#theme-pop')).toBeNull();
    trigger.click();
    fixture.detectChanges();

    const buttons = Array.from(root.querySelectorAll<HTMLButtonElement>('#theme-pop button'));
    expect(buttons.map(btn => btn.textContent?.replace('✓', '').trim())).toEqual([
      'Lavender', 'Peach', 'Cyan', 'Midnight', 'Graphite', 'Black',
    ]);
    const pressed = buttons.map(btn => btn.getAttribute('aria-pressed'));
    expect(pressed).toEqual(['false', 'false', 'false', 'false', 'true', 'false']);
    expect(buttons[4].textContent).toContain('✓');
    expect(buttons.filter((btn, i) => i !== 4 && btn.textContent?.includes('✓'))).toEqual([]);
  });

  it('emits the picked aesthetic and closes on Escape returning focus to the trigger', () => {
    const { fixture, component, root, trigger } = setup('light', 'classic', 'midnight');
    const picked = vi.fn();
    component.pick.subscribe(picked);

    trigger.click();
    fixture.detectChanges();
    const buttons = Array.from(root.querySelectorAll<HTMLButtonElement>('#theme-pop button'));
    buttons[1].click();
    expect(picked).toHaveBeenCalledWith(expect.objectContaining({ name: 'Peach', mode: 'light', style: 'sand' }));

    buttons[1].focus();
    buttons[1].dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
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
