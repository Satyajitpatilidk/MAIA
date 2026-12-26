import { Component } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { describe, expect, it } from 'vitest';
import { injectConfirmation } from './confirmation.component';
import { confirmation, useTestDialogs } from './confirmation.testing';

@Component({ template: '<button (click)="remove()">Remove</button>' })
class TestOwner {
  readonly ask = injectConfirmation();
  id = 'one';
  company = 'first';
  selection = ['a'];
  actions = 0;
  async remove() {
    if (await this.ask('Delete this record?', () => [this.company, this.id, ...this.selection])) {
      this.actions++;
    }
  }
}

describe('Shared confirmation', () => {
  useTestDialogs();

  function setup() {
    const fixture = TestBed.createComponent(TestOwner);
    fixture.detectChanges();
    const trigger = fixture.nativeElement.querySelector('button') as HTMLButtonElement;
    trigger.focus();
    const owner = fixture.componentInstance;
    const result = owner.remove();
    return { fixture, trigger, owner, result, ...confirmation() };
  }

  it('shows the original message and confirms exactly once on double click', async () => {
    const { owner, result, dialog, confirm } = setup();
    expect(dialog.textContent).toContain('Delete this record?');
    expect(owner.actions).toBe(0);
    confirm.click();
    confirm.click();
    await result;
    expect(owner.actions).toBe(1);
    expect(dialog.isConnected).toBe(false);
  });

  it('does nothing on Cancel and restores focus', async () => {
    const { owner, result, trigger, cancel } = setup();
    cancel.focus();
    cancel.click();
    await result;
    expect(owner.actions).toBe(0);
    expect(document.activeElement).toBe(trigger);
  });

  it('cancels on Escape without forwarding Escape to the underlying view', async () => {
    const { owner, result, dialog, cancel } = setup();
    const escape = new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true });
    cancel.dispatchEvent(escape);
    await result;
    expect(escape.defaultPrevented).toBe(true);
    expect(dialog.isConnected).toBe(false);
    expect(owner.actions).toBe(0);
  });

  it.each(['company', 'id', 'selection'] as const)('rejects stale %s', async field => {
    const { owner, result, confirm } = setup();
    if (field === 'selection') owner.selection.push('b');
    else owner[field] = 'changed';
    confirm.click();
    await result;
    expect(owner.actions).toBe(0);
  });

  it('rejects overlapping requests and expires when the calling view is destroyed', async () => {
    const { fixture, owner, result, dialog } = setup();
    await owner.remove();
    expect(document.querySelectorAll('misa-confirmation')).toHaveLength(1);
    fixture.destroy();
    await result;
    expect(dialog.isConnected).toBe(false);
    expect(owner.actions).toBe(0);
  });
});
