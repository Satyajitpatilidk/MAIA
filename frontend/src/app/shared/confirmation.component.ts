import {
  AfterViewInit, ApplicationRef, ChangeDetectorRef, Component, DestroyRef, ElementRef,
  EnvironmentInjector, createComponent, inject, input, output, viewChild,
} from '@angular/core';
import { DialogDirective } from './dialog.directive';

@Component({
  selector: 'misa-confirmation',
  standalone: true,
  imports: [DialogDirective],
  template: `
    <dialog #panel misaDialog aria-labelledby="confirm-title" aria-describedby="confirm-message"
            (dismissDialog)="answer.emit(false)" (cancel)="$event.preventDefault(); answer.emit(false)">
      <h2 id="confirm-title">Confirm action</h2>
      <p id="confirm-message">{{ message() }}</p>
      <div>
        <button type="button" class="misa-quiet" autofocus (click)="answer.emit(false)">Cancel</button>
        <button type="button" class="misa-primary" (click)="answer.emit(true)">Confirm</button>
      </div>
    </dialog>
  `,
  styles: [`
    dialog {
      box-sizing: border-box;
      width: min(26rem, calc(100vw - 2 * var(--misa-space-4)));
      max-height: 90dvh;
      padding: var(--misa-space-5);
      border: 1px solid var(--misa-border);
      border-radius: var(--misa-radius-dialog);
      background: var(--misa-surface);
      color: var(--misa-text);
      box-shadow: 0 16px 48px var(--misa-shadow-strong);
      overflow-wrap: anywhere;
    }
    dialog::backdrop { background: var(--misa-backdrop); }
    h2 { margin: 0; font-size: var(--misa-type-section); }
    p { margin: var(--misa-space-3) 0 var(--misa-space-5); line-height: 1.5; }
    div { display: flex; justify-content: flex-end; gap: var(--misa-space-3); flex-wrap: wrap; }
    button { min-height: 44px; border-radius: var(--misa-radius-pill); }
  `],
})
export class ConfirmationComponent implements AfterViewInit {
  readonly message = input.required<string>();
  readonly answer = output<boolean>();
  readonly panel = viewChild.required<ElementRef<HTMLDialogElement>>('panel');

  ngAfterViewInit() {
    this.panel().nativeElement.showModal();
  }
}

/** Called from lazy features. The caller's view owns the dialog and its lifetime.
 * A null answer means the request expired, distinct from declining a resume prompt.
 */
export function injectConfirmation() {
  const owner = inject(DestroyRef);
  const app = inject(ApplicationRef);
  const environmentInjector = inject(EnvironmentInjector);
  const cd = inject(ChangeDetectorRef);
  return (message: string, context: () => readonly unknown[]): Promise<boolean | null> => {
    if (owner.destroyed || document.querySelector('misa-confirmation')) return Promise.resolve(null);
    const before = context();
    const url = location.href;
    const ref = createComponent(ConfirmationComponent, { environmentInjector });
    const host: HTMLElement = ref.location.nativeElement;
    document.body.appendChild(host);
    app.attachView(ref.hostView);
    ref.setInput('message', message);
    return new Promise(resolve => {
      let settled = false;
      const finish = (answer: boolean | null) => {
        if (settled) return;
        settled = true;
        if (!owner.destroyed) unregister();
        ref.instance.panel().nativeElement.close();
        app.detachView(ref.hostView);
        ref.destroy();
        host.remove();
        if (answer === null || owner.destroyed || location.href !== url) return resolve(null);
        cd.markForCheck();
        try {
          const after = context();
          const unchanged = after.length === before.length &&
            before.every((value, index) => Object.is(value, after[index]));
          resolve(unchanged ? answer : null);
        } catch {
          // A removed record or unavailable session storage invalidates the prompt.
          resolve(null);
        }
      };
      const unregister = owner.onDestroy(() => finish(null));
      ref.instance.answer.subscribe(finish);
      ref.changeDetectorRef.detectChanges();
    });
  };
}
