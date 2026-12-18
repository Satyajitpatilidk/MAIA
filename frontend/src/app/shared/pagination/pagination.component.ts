import { Component, EventEmitter, Input, Output, OnChanges, SimpleChanges } from '@angular/core';
import { DecimalPipe } from '@angular/common';
import { FormsModule } from '@angular/forms';

export interface PageRequest {
  offset: number;
  limit: number;
}
export const sizes = [10, 25, 50, 100, 200];

export function pageNumbers(page: number, pages: number): number[] {
  if (pages <= 7) return Array.from({ length: pages }, (_, i) => i + 1);
  const first = Math.min(Math.max(1, page - 2), pages - 4);
  const numbers: number[] = [];
  if (first > 1) numbers.push(1);
  if (first > 2) numbers.push(0);
  for (let n = first; n < first + 5; n++) numbers.push(n);
  if (first + 4 < pages - 1) numbers.push(0);
  if (first + 4 < pages) numbers.push(pages);
  return numbers;
}

@Component({
  selector: 'app-pagination',
  standalone: true,
  imports: [DecimalPipe, FormsModule],
  templateUrl: './pagination.component.html',
  styleUrl: './pagination.component.scss',
})
export class PaginationComponent implements OnChanges {
  @Input() total = 0;
  @Input() offset = 0;
  @Input() limit = 50;
  @Input() label = 'results';
  @Input() fullTotal?: number;
  @Input() mode: 'top' | 'bottom' | 'full' = 'full';
  @Input() loading = false;
  @Output() requested = new EventEmitter<PageRequest>();
  readonly sizes = sizes;
  jump = '';
  error = '';
  get pages() {
    return Math.ceil(this.total / this.limit);
  }
  get page() {
    return Math.floor(this.offset / this.limit) + 1;
  }
  get end() {
    return Math.min(this.total, this.offset + this.limit);
  }
  get numbers() {
    return pageNumbers(this.page, this.pages);
  }
  ngOnChanges(changes: SimpleChanges) {
    if (changes['offset'] || changes['limit'] || changes['total']) {
      this.jump = '';
      this.error = '';
    }
  }
  go(page: number) {
    if (this.loading || page < 1 || page > this.pages || page === this.page) return;
    this.requested.emit({ offset: (page - 1) * this.limit, limit: this.limit });
  }
  resize(limit: number) {
    if (!this.loading && sizes.includes(limit) && limit !== this.limit)
      this.requested.emit({ offset: Math.floor(this.offset / limit) * limit, limit });
  }
  submit() {
    const value = this.jump.trim(),
      page = Number(value);
    if (!/^\d+$/.test(value) || page < 1 || page > this.pages) {
      this.error = 'Enter a whole page number from 1 to ' + this.pages + '.';
      return;
    }
    this.jump = '';
    this.error = '';
    this.go(page);
  }
  key(event: KeyboardEvent) {
    const target = (
      { ArrowLeft: this.page - 1, ArrowRight: this.page + 1, Home: 1, End: this.pages } as Record<
        string,
        number
      >
    )[event.key];
    if (target === undefined || event.altKey || event.ctrlKey || event.metaKey) return;
    event.preventDefault();
    this.go(target);
  }
}
