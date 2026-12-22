import { Injectable, signal } from '@angular/core';

@Injectable({ providedIn: 'root' })
export class WorkspaceAccess {
  private readonly actions = signal<Set<string> | null>(null);

  update(keys?: string[]) {
    this.actions.set(keys ? new Set(keys) : null);
  }

  // The API authorizes every request, including while the profile is loading.
  denied(key: string) {
    const keys = this.actions();
    return !!keys && !keys.has(key);
  }
}
