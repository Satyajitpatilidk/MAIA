import { Component, inject } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { useTestDialogs } from '../shared/confirmation.testing';
import { FormsModule } from '@angular/forms';
import { Unsaved, watchEdits } from './unsaved';

@Component({ imports: [FormsModule], template: '<input [(ngModel)]="text">' })
class FormProbe {
  text = 'original';
  changed = watchEdits('the test form', () => this.text);
  registry = inject(Unsaved);
}

describe('editor lifecycle', () => {
  useTestDialogs();
  async function form() {
    const f = TestBed.createComponent(FormProbe);
    f.detectChanges();
    await f.whenStable();
    const element = f.nativeElement.querySelector('input');
    const type = (value: string) => {
      element.value = value;
      element.dispatchEvent(new Event('input', { bubbles: true }));
    };
    const warns = () => !window.dispatchEvent(new Event('beforeunload', { cancelable: true }));
    return { type, warns, f, model: f.componentInstance };
  }
  it('warns only for actual changes and removes the warning on success or destruction', async () => {
    const { type, warns, f, model } = await form();
    expect(warns()).toBe(false);
    type('draft');
    expect(warns()).toBe(true);
    type('original');
    expect(warns()).toBe(false);
    type('second');
    model.changed.saved();
    expect(warns()).toBe(false);
    type('third');
    expect(warns()).toBe(true);
    f.destroy();
    expect(warns()).toBe(false);
  });
  it('preserves edits on cancellation, rejects stale answers and expires immediately', async () => {
    const { type, warns, model } = await form();
    type('draft');
    const answer = model.registry.confirm();
    document.querySelector<HTMLButtonElement>('misa-confirmation .misa-quiet')!.click();
    expect(await answer).toBe(false);
    expect(warns()).toBe(true);
    const stale = model.registry.confirm();
    type('new draft');
    document.querySelector<HTMLButtonElement>('misa-confirmation .misa-primary')!.click();
    expect(await stale).toBeNull();
    model.registry.endSession();
    expect(warns()).toBe(false);
  });
});
