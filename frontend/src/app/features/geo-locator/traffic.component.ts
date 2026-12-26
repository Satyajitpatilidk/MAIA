import { RequestStateComponent } from '../../shared/request-state.component';
import { requestMessage } from '../../core/request-message';
import { inject as injectAccess } from '@angular/core';
import { WorkspaceAccess } from '../../core/workspace-access';
import {
  Component,
  Input,
  inject,
  ElementRef,
  ViewChild,
  OnChanges,
  ChangeDetectorRef,
  OnDestroy,
} from '@angular/core';
import { DecimalPipe, DatePipe, KeyValuePipe } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { firstValueFrom } from 'rxjs';
import { ApiService } from '../../core/api.service';
import {
  CountedFilterComponent,
  FilterOption,
} from '../../shared/counted-filter/counted-filter.component';
import { PaginationComponent, PageRequest } from '../../shared/pagination/pagination.component';

export const trafficTypes: FilterOption[] = [
  { value: '', label: 'All traffic' },
  { value: 'human', label: 'Likely human', color: 'var(--geo-green)' },
  { value: 'search', label: 'Search crawler', color: 'var(--geo-blue)' },
  { value: 'ai', label: 'AI crawler', color: 'var(--geo-purple)' },
  { value: 'assistant', label: 'Assistant fetch', color: 'light-dark(#006a7b,#65e0fa)' },
  { value: 'service', label: 'Automated service', color: 'light-dark(#766000,#f3e567)' },
  { value: 'suspected', label: 'Suspected automation', color: 'var(--geo-amber)' },
  { value: 'unknown', label: 'Unknown', color: 'var(--geo-slate)' },
];
export const trafficLabels = Object.fromEntries(trafficTypes.map((x) => [x.value, x]));
const verification: FilterOption[] = [
  { value: '', label: 'All checks' },
  { value: 'matched', label: 'Provider match', color: 'var(--geo-green)' },
  { value: 'current', label: 'Current range only', color: 'var(--geo-blue)' },
  { value: 'unverified', label: 'Unverified', color: 'var(--geo-amber)' },
  { value: 'none', label: 'No claim' },
];
type Unit = 'requests' | 'sessions';
type Evidence = {
  ip: string | null;
  path: string | null;
  reason: string;
  session: number | null;
  pages?: string[];
  requests?: number;
  seconds?: number;
  limited?: number;
  indicator: boolean;
};
type RecordRow = {
  ordinal: number;
  first_seen: string | null;
  client: string;
  kind: string;
  verification: string;
  device_type: string;
  host: string;
  outcome: string;
  status: string;
  details: Evidence;
};
type Report = {
  trend: { date: string; counts: Record<string, number>; total: number }[];
  total: number;
  items: RecordRow[];
  counts: Record<string, Record<string, number>>;
  groups: { label: string; rows: [string, number][] }[];
};
@Component({
  selector: 'app-geo-traffic',
  standalone: true,
  imports: [RequestStateComponent,
    FormsModule,
    DecimalPipe,
    DatePipe,
    KeyValuePipe,
    CountedFilterComponent,
    PaginationComponent,
  ],
  templateUrl: './traffic.component.html',
  styleUrl: './traffic.component.scss',
})
export class TrafficComponent implements OnChanges, OnDestroy {
  readonly workspaceAccess = injectAccess(WorkspaceAccess);
  @ViewChild('records') records?: ElementRef<HTMLElement>;
  @Input({ required: true }) runId!: string;
  @Input({ required: true }) summary!: any;
  private api = inject(ApiService);
  private cd = inject(ChangeDetectorRef);
  private version = 0;
  series = [
    trafficLabels['human'],
    { value: 'declared', label: 'Declared automation', color: 'var(--geo-blue)' },
    trafficLabels['suspected'],
    trafficLabels['unknown'],
  ];
  types = trafficTypes;
  labels = trafficLabels;
  checks = verification;
  checkLabels = Object.fromEntries(verification.map((x) => [x.value, x.label]));
  hosts: FilterOption[] = [{ value: '', label: 'All websites' }];
  unit: Unit = 'requests';
  kind = '';
  host = '';
  verification = '';
  sort = 'ordinal';
  desc = false;
  page: PageRequest = { offset: 0, limit: 50 };
  report?: Report;
  selected?: RecordRow;
  loading = false;
  error = '';
  downloadError = '';
  exporting = false;
  ngOnChanges() {
    this.report = undefined;
    this.reset();
  }
  ngOnDestroy() {
    this.version++;
  }
  filterChanged(name: string, value: string) {
    if (name === 'kind') this.kind = value;
    else if (name === 'verification') this.verification = value;
    else this.host = value;
    return this.load();
  }
  reset() {
    this.host = this.kind = this.verification = '';
    this.sort = 'ordinal';
    this.desc = false;
    return this.load();
  }
  get params() {
    return {
      ...this.page,
      unit: this.unit,
      kind: this.kind,
      verification: this.verification,
      host: this.host,
      sort: this.sort,
      desc: this.desc,
    };
  }
  async load(page: PageRequest = { offset: 0, limit: this.page.limit }) {
    const version = ++this.version;
    this.loading = true;
    this.selected = undefined;
    this.error = this.downloadError = '';
    this.page = page;
    try {
      const report = await firstValueFrom(
        this.api.request<Report>('GET', '/geo/runs/' + this.runId + '/traffic', null, this.params),
      );
      if (this.version !== version) return;
      this.report = report;
      if (this.records) this.records.nativeElement.scrollTop = 0;
      this.hosts = [
        this.hosts[0],
        ...Object.keys(report.counts['host'])
          .filter((x) => x !== 'all')
          .sort()
          .map((value) => ({ label: value, value })),
      ];
    } catch (e) {
      if (this.version === version) {
        this.report = undefined;
        this.error = requestMessage(e, 'Traffic could not be loaded. Try again.');
      }
    } finally {
      if (this.version === version) {
        this.loading = false;
        this.cd.markForCheck();
      }
    }
  }
  async download(format: string) {
    this.downloadError = '';
    this.exporting = true;
    const unit = this.unit;
    try {
      const file = await firstValueFrom(this.api.geoExport(this.runId, format, this.params, true));
      const a = document.createElement('a');
      a.href = URL.createObjectURL(file);
      a.download = 'traffic-' + unit + '.' + format;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    } catch {
      this.downloadError = 'Could not export traffic. Check your export access and try again.';
    } finally {
      this.exporting = false;
      this.cd.markForCheck();
    }
  }
}
