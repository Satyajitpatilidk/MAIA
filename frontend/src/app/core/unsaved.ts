import { DestroyRef, ElementRef, Injectable, inject } from '@angular/core';
import { CanDeactivateFn, Router } from '@angular/router';
import { injectConfirmation } from '../shared/confirmation.component';

type Entry = {
  host: HTMLElement;
  message: string;
  state: () => string;
  ask: ReturnType<typeof injectConfirmation>;
};

@Injectable({ providedIn: 'root' })
export class Unsaved {
  private entries = new Set<Entry>();
  private generation = 0;
  private unload = (event: BeforeUnloadEvent) => {
    if (!this.dirty().length) return;
    event.preventDefault();
    event.returnValue = true;
  };

  add(entry: Entry, owner: DestroyRef) {
    this.entries.add(entry);
    window.addEventListener('beforeunload', this.unload);
    owner.onDestroy(() => {
      this.entries.delete(entry);
      if (!this.entries.size) window.removeEventListener('beforeunload', this.unload);
    });
  }

  endSession() {
    this.generation++;
    this.entries.clear();
    window.removeEventListener('beforeunload', this.unload);
  }

  private dirty(scope?: HTMLElement | Entry) {
    return [...this.entries].filter(e =>
      (!scope || (scope instanceof HTMLElement ? scope.contains(e.host) : e === scope)) && e.state());
  }

  confirm(scope?: HTMLElement | Entry, context: () => readonly unknown[] = () => []) {
    const edits = this.dirty(scope);
    if (!edits.length) return undefined;
    const message = edits.length === 1 ? edits[0].message : 'Discard all unsaved changes and continue?';
    return edits[0].ask(message, () => [
      this.generation, ...context(), ...this.dirty(scope).flatMap(e => [e, e.state()]),
    ]);
  }

  intercept(action: () => void, scope?: HTMLElement | Entry) {
    const result = this.confirm(scope);
    if (!result) return false;
    result.then(ok => { if (ok) action(); });
    return true;
  }
}

export const leaveEditor: CanDeactivateFn<unknown> = () => {
  const router = inject(Router);
  const answer = inject(Unsaved).confirm(undefined, () => [router.currentNavigation()?.id]);
  return answer ? answer.then(ok => ok === true) : true;
};

// Only non-sensitive editable values belong in snapshots. Sensitive editors supply
// a boolean or a revision instead. Nothing here is written to browser storage.
export function snapshot(value: unknown) {
  return JSON.stringify(value, (_, v) => v instanceof Set ? [...v].sort() :
    v instanceof File ? [v.name, v.size, v.lastModified] : v);
}

export function editor(label: string, dirty: () => unknown) {
  const registry = inject(Unsaved);
  const host: HTMLElement = inject(ElementRef).nativeElement;
  const entry: Entry = {
    host, ask: injectConfirmation(),
    message: label.endsWith('.') ? label : 'Discard unsaved changes to ' + label + '?',
    state: () => {
      const value = dirty();
      return value ? snapshot(value) : '';
    },
  };
  registry.add(entry, inject(DestroyRef));
  return {
    confirm: () => registry.confirm(entry),
    intercept: (action: () => void) => registry.intercept(action, entry),
    within: (action: () => void) => registry.intercept(action, host),
    subtree: (context?: () => readonly unknown[]) => registry.confirm(host, context),
  };
}

// Capture the clean model before Angular applies the first input, not during
// asynchronous initial hydration. Reverting the change makes the editor clean.
export function watchEdits(label: string, read: () => unknown, selector = 'input,select,textarea') {
  let baseline: string | undefined;
  const host: HTMLElement = inject(ElementRef).nativeElement;
  function begin() { baseline ??= snapshot(read()); }
  const listen = (event: Event) => {
    if (event.target instanceof Element && event.target.matches(selector)) begin();
  };
  const owner = inject(DestroyRef);
  for (const name of ['input', 'change']) {
    host.addEventListener(name, listen, true);
    owner.onDestroy(() => host.removeEventListener(name, listen, true));
  }
  function saved() { baseline = undefined; }
  const guard = editor(label, () => {
    if (baseline === undefined) return false;
    const current = snapshot(read());
    return current !== baseline && current;
  });
  return { ...guard, saved, begin, leave(action: () => void) {
    const run = () => { saved(); action(); };
    if (!guard.intercept(run)) run();
  }};
}
