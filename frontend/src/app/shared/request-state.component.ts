import { Component, input, output } from '@angular/core';
import { accessDenied } from '../core/request-message';

@Component({
  selector: 'misa-request-state',
  standalone: true,
  template: `
    @if (loading()) {
      <div class="state loading" role="status">
        <span class="spinner" aria-hidden="true"></span>{{ loading() }}
      </div>
    } @else if (error()) {
      <div class="state" [class.denied]="denied" [class.failure]="!denied" role="alert">
        <div>
          @if (denied) { <strong>Access denied</strong> }
          {{ error() }}
        </div>
        @if (retryable() && !denied) {
          <button type="button" class="misa-quiet" (click)="retry.emit()">{{ retryLabel() }}</button>
        }
      </div>
    } @else if (empty()) {
      <div class="state empty" role="status">{{ empty() }}</div>
    }
  `,
  styles: [`
    :host { display: block; min-width: 0; }
    .state {
      display: flex;
      align-items: center;
      flex-wrap: wrap;
      gap: var(--misa-space-3);
      padding: var(--misa-space-4);
      margin-block: var(--misa-space-3);
      border-radius: var(--misa-radius-panel);
      background: var(--misa-surface-muted);
      color: var(--misa-text-secondary);
      font-size: var(--misa-type-body);
      overflow-wrap: anywhere;
    }
    .state > div { flex: 1 1 14rem; min-width: 0; }
    strong { display: block; margin-bottom: var(--misa-space-1); }
    .failure { background: var(--misa-bad-bg); color: var(--misa-bad-text); }
    .denied { background: var(--misa-warn-bg); color: var(--misa-warn-text); }
    .spinner {
      width: 1em;
      height: 1em;
      border: 2px solid var(--misa-border);
      border-top-color: var(--misa-accent-text);
      border-radius: 50%;
    }
    @media (prefers-reduced-motion: no-preference) {
      .spinner { animation: spin .9s linear infinite; }
      @keyframes spin { to { transform: rotate(1turn); } }
    }
  `],
})
export class RequestStateComponent {
  readonly loading = input('');
  readonly error = input('');
  readonly empty = input('');
  readonly retryLabel = input('Retry');
  readonly retryable = input(false);
  readonly retry = output<void>();

  get denied(): boolean {
    return this.error() === accessDenied || this.error() === 'No administration permissions assigned.';
  }
}
