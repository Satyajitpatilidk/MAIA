import { TestBed } from '@angular/core/testing';
import { describe, expect, it, vi } from 'vitest';
import { accessDenied } from '../core/request-message';
import { RequestStateComponent } from './request-state.component';

describe('RequestStateComponent', () => {
  it('announces one state at a time and emits only for explicit retry', () => {
    const fixture = TestBed.createComponent(RequestStateComponent);
    const root = fixture.nativeElement as HTMLElement;
    const retry = vi.fn();
    fixture.componentInstance.retry.subscribe(retry);
    function set(name: string, value: string | boolean) {
      fixture.componentRef.setInput(name, value);
      fixture.detectChanges();
    }
    set('empty', 'No items');
    expect(root.querySelector('[role=status]')?.textContent).toContain('No items');
    set('error', 'Unavailable');
    expect(root.querySelector('button')).toBeNull();
    set('retryable', true);
    set('loading', 'Loading');
    expect(root.textContent?.trim()).toBe('Loading');
    set('loading', '');
    root.querySelector('button')!.click();
    expect(retry).toHaveBeenCalledTimes(1);
    set('error', accessDenied);
    expect(root.querySelector('[role=alert]')?.textContent).toContain('Access denied');
    expect(root.querySelector('button')).toBeNull();
  });
});

