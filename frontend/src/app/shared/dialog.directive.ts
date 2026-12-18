import { AfterViewInit, Directive, ElementRef, OnDestroy, inject, output } from '@angular/core';

@Directive({
  selector: '[misaDialog]',
  host: {
    role: 'dialog',
    'aria-modal': 'true',
    tabindex: '-1',
    '(keydown)': 'handleKey($event)',
  },
})
export class DialogDirective implements AfterViewInit, OnDestroy {
  readonly dismissDialog = output<void>();
  private readonly panel: HTMLElement = inject(ElementRef).nativeElement;
  private readonly trigger = document.activeElement as HTMLElement | null;

  ngAfterViewInit() {
    queueMicrotask(() => {
      if (!this.panel.isConnected) return;
      const controls = this.controls();
      const field = controls.find(el => el.matches('input, textarea, select'));
      (field ?? controls[0] ?? this.panel).focus();
    });
  }

  private controls() {
    return Array.from(this.panel.querySelectorAll<HTMLElement>(
      'button, input, textarea, select, a[href], [tabindex]',
    )).filter(el => el.tabIndex >= 0 && !el.matches(':disabled') &&
      el.getClientRects().length && getComputedStyle(el).visibility !== 'hidden');
  }

  handleKey(event: KeyboardEvent) {
    if (event.defaultPrevented) return;
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      this.dismissDialog.emit();
    } else if (event.key === 'Tab') {
      const controls = this.controls();
      const first = controls[0] ?? this.panel;
      const last = controls.at(-1) ?? this.panel;
      if (event.target === this.panel || event.target === (event.shiftKey ? first : last)) {
        event.preventDefault();
        (event.shiftKey ? last : first).focus();
      }
    }
  }

  ngOnDestroy() {
    if (this.trigger?.isConnected) this.trigger.focus();
  }
}
