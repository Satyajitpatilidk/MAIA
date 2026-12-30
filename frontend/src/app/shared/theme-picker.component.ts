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
        <div class="pop-head">
          <span>Theme</span>
          <strong aria-live="polite">{{ currentName }}</strong>
        </div>
        <div class="slider-wrap">
          <input class="slider" type="range" min="0" [max]="options.length - 1" step="1"
            [value]="currentIndex"
            aria-label="Theme"
            [attr.aria-valuetext]="currentName"
            (input)="onSlide($event)"
            (keydown)="onKey($event)">
        </div>
        <div class="stops">
          @for (a of options; track a.name; let i = $index) {
            <button type="button" class="stop-label" [attr.aria-pressed]="i === currentIndex" (click)="choose(a)">
              <i class="stop-swatch" [style.background]="'linear-gradient(135deg,' + a.swatch + ')'" aria-hidden="true">{{ i === currentIndex ? '✓' : '' }}</i>
              <span>{{ a.name }}</span>
            </button>
          }
        </div>
      </div>
    }`,
  styles: `
    :host { position: relative; }
    .trigger { display: inline-flex; align-items: center; gap: 6px; cursor: pointer; }
    .pop { position: absolute; top: calc(100% + 8px); right: 0; z-index: 20; width: 356px; max-width: calc(100vw - 16px); box-sizing: border-box;
      padding: 12px 10px 10px; background: var(--misa-surface); border: 1px solid var(--misa-border); border-radius: 16px; box-shadow: 0 18px 44px #0004; }
    .pop-head { display: flex; align-items: center; justify-content: space-between; padding: 0 6px 8px; font-size: 12px; color: var(--misa-text-secondary); }
    .pop-head strong { color: var(--misa-text); font-size: 12px; }
    .slider-wrap { padding: 4px calc(100% / 12); }
    .slider { -webkit-appearance: none; appearance: none; display: block; width: 100%; height: 22px; margin: 0; background: transparent; cursor: pointer; touch-action: pan-x; }
    .slider::-webkit-slider-runnable-track { height: 8px; border-radius: 999px; border: 1px solid var(--misa-border);
      background: linear-gradient(90deg, #ddd3ff 0%, #fbd5ee 14%, #ffd9c4 28%, #8fe3ee 44%, #4c1d95 62%, #4a5060 80%, #000000 100%); }
    .slider::-moz-range-track { height: 8px; border-radius: 999px; border: 1px solid var(--misa-border);
      background: linear-gradient(90deg, #ddd3ff 0%, #fbd5ee 14%, #ffd9c4 28%, #8fe3ee 44%, #4c1d95 62%, #4a5060 80%, #000000 100%); }
    .slider::-webkit-slider-thumb { -webkit-appearance: none; appearance: none; width: 20px; height: 20px; margin-top: -7px; border-radius: 50%;
      background: var(--misa-surface); border: 2.5px solid var(--misa-accent-text); box-shadow: 0 2px 6px #0005; }
    .slider::-moz-range-thumb { width: 20px; height: 20px; border-radius: 50%;
      background: var(--misa-surface); border: 2.5px solid var(--misa-accent-text); box-shadow: 0 2px 6px #0005; }
    .slider:focus-visible { outline: 2px solid var(--misa-accent-text); outline-offset: 2px; border-radius: 999px; }
    .stops { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 0; margin-top: 2px; }
    .stop-label { display: grid; justify-items: center; gap: 4px; padding: 6px 1px; border: 0; border-radius: 10px; background: none;
      color: var(--misa-text-secondary); font-size: 11px; line-height: 1.15; cursor: pointer; min-width: 0; }
    .stop-label:hover { background: var(--misa-accent-bg); color: var(--misa-text); }
    .stop-label[aria-pressed='true'] { color: var(--misa-text); font-weight: 700; }
    .stop-label span { white-space: nowrap; }
    .stop-swatch { width: 22px; height: 22px; border-radius: 50%; border: 2px solid var(--misa-border); display: grid; place-items: center;
      font-style: normal; font-size: 11px; color: #fff; text-shadow: 0 0 4px #000; box-sizing: border-box; }
    .stop-label[aria-pressed='true'] .stop-swatch { border-color: var(--misa-accent-text); box-shadow: 0 0 0 2px var(--misa-accent-bg); }
    @media (max-width: 680px) {
      .trigger span { display: none; }
      .pop { position: fixed; top: 58px; left: 8px; right: 8px; width: auto; max-width: calc(100vw - 16px); padding: 12px 6px 10px; }
      .stop-label { font-size: 10px; letter-spacing: -0.02em; }
    }
    @media (max-width: 360px) {
      .pop { padding: 10px 4px 8px; }
      .stop-label { font-size: 9.5px; letter-spacing: -0.03em; padding: 5px 0; }
      .stop-swatch { width: 20px; height: 20px; }
    }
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

  get currentIndex(): number {
    const idx = this.options.findIndex(a => this.isCurrent(a));
    return idx >= 0 ? idx : 0;
  }

  get currentName(): string {
    return this.options[this.currentIndex]?.name ?? this.options[0].name;
  }

  isCurrent(a: Aesthetic) {
    const mode = this.theme === 'system'
      ? (window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')
      : this.theme;
    return a.mode === mode && a.style === (mode === 'dark' ? this.darkStyle : this.lightStyle);
  }

  choose(a: Aesthetic) { this.pick.emit(a); }

  onSlide(event: Event) {
    const raw = Number((event.target as HTMLInputElement).value);
    const idx = Number.isFinite(raw) ? Math.min(this.options.length - 1, Math.max(0, Math.round(raw))) : 0;
    this.choose(this.options[idx]);
  }

  onKey(event: KeyboardEvent) {
    let next: number | null = null;
    if (event.key === 'ArrowRight' || event.key === 'ArrowUp') next = Math.min(this.options.length - 1, this.currentIndex + 1);
    else if (event.key === 'ArrowLeft' || event.key === 'ArrowDown') next = Math.max(0, this.currentIndex - 1);
    else if (event.key === 'Home') next = 0;
    else if (event.key === 'End') next = this.options.length - 1;
    if (next === null) return;
    event.preventDefault();
    this.choose(this.options[next]);
  }

  @HostListener('keydown.escape')
  escape() { if (this.open) { this.open = false; this.toggle.nativeElement.focus(); } }
  @HostListener('document:click', ['$event.target'])
  outside(target: any) { if (!this.host.nativeElement.contains(target)) this.open = false; }
  @HostListener('focusout', ['$event.relatedTarget'])
  leave(next: any) { if (next && !this.host.nativeElement.contains(next)) this.open = false; }
}
