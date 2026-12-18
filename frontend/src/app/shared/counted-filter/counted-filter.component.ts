import {
  Component,
  ElementRef,
  EventEmitter,
  HostListener,
  Input,
  Output,
  ViewChild,
  inject,
} from '@angular/core';
import { DecimalPipe } from '@angular/common';

export interface FilterOption {
  value: string;
  label: string;
  color?: string;
}

@Component({
  selector: 'app-counted-filter',
  standalone: true,
  imports: [DecimalPipe],
  templateUrl: './counted-filter.component.html',
  styleUrl: './counted-filter.component.scss',
})
export class CountedFilterComponent {
  @Input({ required: true }) controlId!: string;
  @Input({ required: true }) label!: string;
  @Input({ required: true }) options!: readonly FilterOption[];
  @Input() counts?: Record<string, number>;
  @Input() value = '';
  @Output() valueChange = new EventEmitter<string>();
  @ViewChild('trigger') trigger!: ElementRef<HTMLButtonElement>;
  @ViewChild('list') list!: ElementRef<HTMLElement>;
  private host = inject(ElementRef<HTMLElement>);
  open = false;
  active = 0;
  above = false;
  maxHeight = 320;
  private prefix = '';
  private typedAt = 0;

  get index() {
    return Math.max(
      0,
      this.options.findIndex((o) => o.value === this.value),
    );
  }
  get selected() {
    return this.options[this.index];
  }
  count(option: FilterOption) {
    return this.counts?.[option.value || 'all'];
  }

  @HostListener('window:resize')
  position() {
    if (!this.open) return;
    const box = this.trigger.nativeElement.getBoundingClientRect();
    const below = window.innerHeight - box.bottom - 12,
      above = box.top - 12;
    this.above = below < this.options.length * 44 + 14 && above > below;
    this.maxHeight = Math.max(44, this.above ? above : below);
  }

  @HostListener('document:pointerdown', ['$event'])
  outside(event: PointerEvent) {
    if (this.open && !this.host.nativeElement.contains(event.target as Node)) this.close();
  }
  toggle() {
    if (this.open) this.close();
    else this.highlight(this.index);
  }
  highlight(index: number) {
    this.active = index;
    this.open = true;
    this.position();
    requestAnimationFrame(() => {
      if (this.open)
        this.list.nativeElement.children[this.active]?.scrollIntoView?.({
          block: 'nearest',
          inline: 'nearest',
        });
    });
  }
  close() {
    this.open = false;
    this.prefix = '';
  }
  select(index: number) {
    const choice = this.options[index];
    this.close();
    this.trigger.nativeElement.focus({ preventScroll: true });
    if (choice.value !== this.value) this.valueChange.emit(choice.value);
  }
  onKey(event: KeyboardEvent) {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    const key = event.key;
    if (key === 'Tab') {
      this.close();
      return;
    }
    if (key === 'Escape') {
      if (this.open) {
        event.preventDefault();
        event.stopPropagation();
        this.close();
      }
      return;
    }
    if (key === 'Enter' || key === ' ') {
      event.preventDefault();
      if (event.repeat) return;
      if (this.open) this.select(this.active);
      else this.highlight(this.index);
      return;
    }
    const last = this.options.length - 1;
    const current = this.open ? this.active : this.index;
    const targets: Record<string, number> = {
      ArrowDown: Math.min(last, current + 1),
      ArrowUp: Math.max(0, current - 1),
      Home: 0,
      End: last,
    };
    if (key in targets) {
      event.preventDefault();
      this.prefix = '';
      this.highlight(targets[key]);
      return;
    }
    if (!/^[a-z]$/i.test(key)) return;
    event.preventDefault();
    const letter = key.toLowerCase();
    const now = Date.now();
    this.prefix = (now - this.typedAt < 650 ? this.prefix : '') + letter;
    this.typedAt = now;
    const match = () =>
      this.options.findIndex((o) => o.label.toLowerCase().startsWith(this.prefix));
    let index = match();
    if (index < 0) {
      this.prefix = letter;
      index = match();
    }
    if (index >= 0) this.highlight(index);
  }
}
