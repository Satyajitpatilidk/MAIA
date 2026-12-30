import { Component, ElementRef, EventEmitter, HostListener, Input, Output, ViewChild, inject } from '@angular/core';

export type Aesthetic = { name: string; mode: 'light' | 'dark'; style: string; swatch: string };
export const AESTHETICS: Aesthetic[] = [
  { name: 'Lavender', mode: 'light', style: 'classic', swatch: '#ddd3ff,#fbd5ee' },
  { name: 'Peach', mode: 'light', style: 'sand', swatch: '#ffd9c4,#ffe3a3' },
  { name: 'Cyan', mode: 'light', style: 'mint', swatch: '#8fe3ee,#e9e4ff' },
  { name: 'Midnight', mode: 'dark', style: 'midnight', swatch: '#1e1b4b,#4c1d95' },
  { name: 'Graphite', mode: 'dark', style: 'graphite', swatch: '#25282b,#4a5060' },
  { name: 'Black', mode: 'dark', style: 'black', swatch: '#000000,#2a1c3a' },
];

@Component({
  selector: 'misa-theme-picker',
  template: `
    <button #toggle type="button" class="trigger quiet small" aria-label="Theme" aria-controls="theme-pop"
      [attr.aria-expanded]="open" (click)="open = !open">
      <svg width="17" height="17" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
        <path d="M12 3a9 9 0 1 0 0 18c1.5 0 2-1 1.500-2.200-.6-1.400.2-2.800 1.800-2.800H18a3 3 0 0 0 3-3c0-5.500-4-10-9-10z"/>
        <path d="M7.5 11h.01M10 7.500h.01M15 7.500h.01"/>
      </svg><span>Theme</span>
    </button>
    @if (open) {
      <div id="theme-pop" class="pop" role="group" aria-label="Choose a theme">
        @for (a of options; track a.name) {
          <button type="button" [attr.aria-pressed]="isCurrent(a)" (click)="choose(a)">
            <i [style.background]="'linear-gradient(135deg,' + a.swatch + ')'">{{ isCurrent(a) ? '✓' : '' }}</i>{{ a.name }}
          </button>
        }
      </div>
    }`,
  styles: `
    :host { position: relative; }
    .trigger { display: inline-flex; align-items: center; gap: 6px; cursor: pointer; }
    .pop { position: absolute; top: calc(100% + 8px); right: 0; z-index: 20; display: grid; grid-template-columns: repeat(3, 84px); gap: 6px; padding: 10px;
      background: var(--misa-surface); border: 1px solid var(--misa-border); border-radius: 16px; box-shadow: 0 18px 44px #0004; }
    .pop button { display: grid; justify-items: center; gap: 6px; padding: 8px 4px; border: 2px solid transparent; border-radius: 12px; background: none; color: var(--misa-text); font-size: 12px; cursor: pointer; }
    .pop button:hover { background: var(--misa-accent-bg); }
    .pop button[aria-pressed='true'] { border-color: var(--misa-accent-text); font-weight: 700; }
    i { width: 34px; height: 34px; border-radius: 10px; border: 1px solid #8886; display: grid; place-items: center; font-style: normal; color: #fff; text-shadow: 0 0 4px #000; }
    @media (max-width: 680px) { .trigger span { display: none; } .pop { position: fixed; top: 58px; right: 12px; grid-template-columns: repeat(3, minmax(76px, 1fr)); } }
  `,
})
export class ThemePickerComponent {
  @Input() theme = 'light';
  @Input() lightStyle = 'classic';
  @Input() darkStyle = 'midnight';
  @Output() pick = new EventEmitter<Aesthetic>();
  @ViewChild('toggle') toggle!: ElementRef<HTMLButtonElement>;
  private host = inject<ElementRef<HTMLElement>>(ElementRef);
  readonly options = AESTHETICS;
  open = false;

  isCurrent(a: Aesthetic) {
    const mode = this.theme === 'system'
      ? (window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')
      : this.theme;
    return a.mode === mode && a.style === (mode === 'dark' ? this.darkStyle : this.lightStyle);
  }
  choose(a: Aesthetic) { this.pick.emit(a); }

  @HostListener('keydown.escape')
  escape() { if (this.open) { this.open = false; this.toggle.nativeElement.focus(); } }
  @HostListener('document:click', ['$event.target'])
  outside(target: any) { if (!this.host.nativeElement.contains(target)) this.open = false; }
  @HostListener('focusout', ['$event.relatedTarget'])
  leave(next: any) { if (next && !this.host.nativeElement.contains(next)) this.open = false; }
}
