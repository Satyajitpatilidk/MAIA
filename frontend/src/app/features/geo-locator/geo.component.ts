import { editor, watchEdits } from '../../core/unsaved';
import { AccountStorage } from '../../core/account-storage';
import { injectConfirmation } from '../../shared/confirmation.component';
import { RequestStateComponent } from '../../shared/request-state.component';
import { requestMessage } from '../../core/request-message';
import { inject as injectAccess } from '@angular/core';
import { WorkspaceAccess } from '../../core/workspace-access';
import {
  Component,
  inject,
  ChangeDetectorRef,
  ElementRef,
  ViewChild,
  OnInit,
  OnDestroy,
} from '@angular/core';
import { TrafficComponent, trafficLabels } from './traffic.component';
import { FormsModule } from '@angular/forms';
import { DatePipe, DecimalPipe, KeyValuePipe } from '@angular/common';
import { firstValueFrom } from 'rxjs';
import {
  PaginationComponent,
  PageRequest,
  sizes,
} from '../../shared/pagination/pagination.component';

import {
  CountedFilterComponent,
  FilterOption,
} from '../../shared/counted-filter/counted-filter.component';
import { ApiService } from '../../core/api.service';
import { flag, mapsUrl, sameNetwork, validIp } from './geo-tools';

type ListName = 'history' | 'rules';
type Section = ListName | 'results' | 'issues';
function pageSize(section: Section) {
  try {
    const saved = Number(inject(AccountStorage).read('misa.geo.size.' + section, true));
    if (sizes.includes(saved)) return saved;
  } catch {}
  return 50;
}
function initialPage(section: Section) {
  return { offset: 0, limit: pageSize(section) };
}

@Component({
  selector: 'app-geo',
  standalone: true,
  imports: [RequestStateComponent,
    TrafficComponent,
    CountedFilterComponent,
    PaginationComponent,
    FormsModule,
    DatePipe,
    DecimalPipe,
    KeyValuePipe,
  ],
  templateUrl: './geo.component.html',
  styleUrl: './geo.component.scss',
})
export class GeoComponent implements OnInit, OnDestroy {
  private readonly inputEdits = editor('the Geo Locator input', () =>
    (this.single || this.multiple || this.file) && [this.company,this.single,this.multiple,this.file,this.mapping,this.sheet,this.header]);
  private readonly ruleEdits = watchEdits('the network correction', () => this.draft, 'dialog input,dialog select,dialog textarea');
  dismissCorrection() { this.ruleEdits.leave(() => this.panel.nativeElement.close()); }
  private readonly requestConfirmation = injectConfirmation();
  readonly workspaceAccess = injectAccess(WorkspaceAccess);
  private storage = inject(AccountStorage);
  private api = inject(ApiService);
  private cd = inject(ChangeDetectorRef);
  @ViewChild('panel') panel!: ElementRef<HTMLDialogElement>;
  views = ['Lookup', 'Audience', 'History', 'Verified locations'];
  trafficLabels = trafficLabels;
  human = false;
  private audienceVersion = 0;
  tabs = ['Single IP', 'Multiple IPs', 'Upload file'];
  fields = [
    'ipAddress',
    'status',
    'host',
    'request',
    'userAgent',
    'countryCode',
    'sizeBytes',
    'durationMs',
    'timestamp',
  ];
  columns = [
    ['ip_prefix', 'IP address'],
    ['country', 'Country'],
    ['region', 'Region'],
    ['city', 'City'],
    ['visit_count', 'Visits'],
    ['confidence', 'Confidence'],
    ['status', 'Status'],
  ];
  readonly levels: FilterOption[] = [
    { value: '', label: 'All levels' },
    { value: 'verified', label: 'Verified by team', color: 'var(--geo-purple)' },
    { value: 'high', label: 'High', color: 'var(--geo-green)' },
    { value: 'medium', label: 'Medium', color: 'var(--geo-amber)' },
    { value: 'low', label: 'Low', color: 'var(--geo-red)' },
    { value: 'unknown', label: 'Unknown', color: 'var(--geo-slate)' },
  ];
  readonly statuses: FilterOption[] = [
    { value: '', label: 'All results' },
    { value: 'ok', label: 'Located', color: 'var(--geo-blue)' },
    { value: 'not_found', label: 'Not found', color: 'var(--geo-amber)' },
    { value: 'unavailable', label: 'Unavailable', color: 'var(--geo-red)' },
  ];
  readonly badges: Record<string, FilterOption> = Object.fromEntries(
    [...this.levels, ...this.statuses].filter((o) => o.value).map((o) => [o.value, o]),
  );
  get filterCounts() {
    return this.loading.results || this.pageError.results ? undefined : this.run?.filter_counts;
  }
  view = 0;
  tab = 0;
  single = '';
  multiple = '';
  company = '';
  companies: any[] = [];
  file?: File;
  mapping: Record<string, string> = {};
  sheet = '';
  header = '';
  preview: any;
  listPreview: any;
  cfg: any = {};
  run: any;
  selected: any;
  audience: any;
  history: any[] = [];
  rules: any[] = [];
  draft: any;
  confidence = '';
  status = '';
  search = '';
  sort = 'visit_count';
  desc = true;
  pages = {
    results: initialPage('results'),
    issues: initialPage('issues'),
    history: initialPage('history'),
    rules: initialPage('rules'),
  };
  totals = { history: 0, rules: 0 };
  private versions = { history: 0, rules: 0, results: 0 };
  loading = { history: false, rules: false, results: false };
  retry: Partial<Record<ListName | 'results', () => void>> = {};
  pageError = { history: '', rules: '', results: '' };
  private networks: { id: string; ip_prefix: string }[] = [];
  exportScope: 'all' | 'filtered' | 'page' = 'all';
  appliedSearch = '';
  @ViewChild('resultScroll') resultScroll?: ElementRef<HTMLElement>;
  @ViewChild('resultHeading') resultHeading?: ElementRef<HTMLElement>;
  @ViewChild('issuesHeading') issuesHeading?: ElementRef<HTMLElement>;
  @ViewChild('historyHeading') historyHeading?: ElementRef<HTMLElement>;
  @ViewChild('rulesHeading') rulesHeading?: ElementRef<HTMLElement>;
  get exportDisabled() {
    const count = this.exportScope === 'all' ? this.resultTotal : this.run?.matched;
    return this.loading.results || !!this.pageError.results || !count;
  }
  get resultTotal() {
    return this.run?.counts?.unique ?? this.run?.matched ?? 0;
  }
  get filters() {
    return {
      search: this.appliedSearch,
      confidence: this.confidence,
      status: this.status,
      sort: this.sort,
      desc: this.desc,
    };
  }
  get activeList(): ListName | 'results' {
    return this.view === 2 ? 'history' : this.view === 3 ? 'rules' : 'results';
  }
  private remember(section: Section, page: PageRequest) {
    if (this.pages[section].limit !== page.limit) {
      try {
        this.storage.write('misa.geo.size.' + section, String(page.limit), true);
      } catch {}
    }
    this.pages[section] = page;
  }
  private scrollToSection(section: Section) {
    requestAnimationFrame(() => {
      if (this.destroyed) return;
      const heading = {
        results: this.resultHeading,
        issues: this.issuesHeading,
        history: this.historyHeading,
        rules: this.rulesHeading,
      }[section]?.nativeElement;
      heading?.focus({ preventScroll: true });
      heading?.scrollIntoView?.({
        block: 'start',
        behavior: window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
          ? 'instant'
          : 'smooth',
      });
    });
  }
  private async requestPage(
    section: ListName | 'results',
    fetch: () => Promise<any>,
    apply: (data: any) => void,
    retry: () => void,
  ) {
    const version = ++this.versions[section];
    this.loading[section] = true;
    this.pageError[section] = '';
    delete this.retry[section];
    this.refresh();
    try {
      const data = await fetch();
      if (!this.destroyed && version === this.versions[section]) apply(data);
    } catch (e: any) {
      if (this.destroyed || version !== this.versions[section]) return;
      this.pageError[section] = requestMessage(e, 'Could not load this page. Please try again.');
      this.retry[section] = retry;
    } finally {
      if (version === this.versions[section]) {
        this.loading[section] = false;
        this.refresh();
      }
    }
  }
  reliable = false;
  busy = false;
  error = '';
  notice = '';
  flag = flag;
  url = mapsUrl;
  valid = validIp;
  private timer?: ReturnType<typeof setTimeout>;

  private destroyed = false;
  get processing() {
    return ['queued', 'running'].includes(this.run?.status);
  }
  get tokens() {
    return this.multiple.split(/[\s,;]+/).filter(Boolean);
  }
  get stats() {
    const vals = this.tokens,
      invalid = vals.filter((x) => !validIp(x)).length;
    return (
      vals.length +
      ' entered · ' +
      invalid +
      ' invalid · ' +
      (vals.length - new Set(vals).size) +
      ' exact duplicates'
    );
  }
  impact: number | null = null;
  async previewImpact() {
    const prefix = this.draft.ip_prefix;
    await this.safe(async () => {
      const x = await this.call('GET', '/overrides/impact', null, { prefix });
      if (this.draft?.ip_prefix === prefix) this.impact = x.matches;
    });
  }
  historyDate = '';
  get cards() {
    const c = this.run.counts;
    return [
      ['Input rows', c.total],
      ['Public IPs', c.unique],
      ['Estimated visits', c.visits],
      ['Located', c.ok, this.badges['ok'].color],
      ['Low confidence', c.low, this.badges['low'].color],
      ['Not found', c.not_found, this.badges['not_found'].color],
      ['Private / invalid', c.private + c.invalid],
      [c.traffic ? 'Bot indicators' : 'Bot exclusions', c.traffic?.indicators ?? c.bots],
      ['Countries', c.countries],
      ['Duplicates', c.duplicates],
    ];
  }
  get overlaps() {
    return this.networks
      .filter((r) => r.id !== this.draft.id && sameNetwork(r.ip_prefix, this.draft.ip_prefix || ''))
      .map((r) => r.ip_prefix)
      .join(', ');
  }
  get wide() {
    const prefix = this.draft.ip_prefix || '';
    return Number(prefix.split('/')[1]) < (prefix.includes(':') ? 48 : 24);
  }
  get topPages() {
    return Object.entries(this.selected?.page_paths_json || {})
      .sort((a, b) => Number(b[1]) - Number(a[1]))
      .slice(0, 10);
  }
  get locationTime() {
    try {
      return this.selected?.details.timezone
        ? new Intl.DateTimeFormat(undefined, {
            timeStyle: 'medium',
            timeZone: this.selected.details.timezone,
          }).format(new Date())
        : 'Unavailable';
    } catch {
      return 'Unavailable';
    }
  }
  settingsLoading = false;
  settingsError = '';
  async ngOnInit() { await this.loadSettings(); }

  async loadSettings() {
    if (this.settingsLoading) return;
    this.settingsLoading = true;
    this.settingsError = '';
    await this.safe(async () => {
      this.cfg = await this.call('GET', '/settings');
    });
    this.settingsError = this.error;
    this.error = '';
    try {
      this.companies = await firstValueFrom(this.api.listContexts());
      this.refresh();
    } catch (e) {
      this.companies = [];
      this.settingsError ||= requestMessage(e, 'Companies could not be loaded.');
    } finally {
      this.settingsLoading = false;
      this.refresh();
    }
  }
  ngOnDestroy() {
    this.destroyed = true;
    clearTimeout(this.timer);
    this.versions.results++;
  }
  refresh() {
    if (!this.destroyed) this.cd.markForCheck();
  }
  call(method: string, path: string, body?: any, params?: any) {
    return firstValueFrom(this.api.request<any>(method, '/geo' + path, body, params));
  }
  async safe(fn: () => Promise<void>) {
    this.error = '';
    this.notice = '';
    try {
      await fn();
    } catch (e: any) {
      this.error = requestMessage(e);
    } finally {
      this.refresh();
    }
  }
  tabKey(e: KeyboardEvent) {
    const i = (
      { ArrowRight: (this.tab + 1) % 3, ArrowLeft: (this.tab + 2) % 3, Home: 0, End: 2 } as Record<
        string,
        number
      >
    )[e.key];
    if (i === undefined) return;
    e.preventDefault();
    this.tab = i;
    ((e.target as HTMLElement).parentElement!.children[i] as HTMLElement).focus();
  }
  async navigate(i: number) {
    this.view = i;
    this.error = '';
    this.notice = '';
    if (i === 1) await this.loadAudience();
    if (i === 2) await this.loadHistory(0);
    if (i === 3) await this.listPage('rules', { ...this.pages.rules, offset: 0 });
  }
  loadHistory(offset = 0) {
    return this.listPage('history', { ...this.pages.history, offset });
  }
  listPage(section: ListName, page: PageRequest, scroll = false) {
    const params =
      section === 'history' ? { ...page, company_id: this.company, day: this.historyDate } : page;
    return this.requestPage(
      section,
      () => this.call('GET', section === 'history' ? '/runs' : '/overrides', null, params),
      (data) => {
        this[section] = data.items;
        this.totals[section] = data.total;
        this.remember(section, { offset: data.offset, limit: page.limit });
        if (scroll) this.scrollToSection(section);
      },
      () => this.listPage(section, page, scroll),
    );
  }
  async loadAudience() {
    const version = ++this.audienceVersion;
    const id = this.run?.id;
    this.audience = null;
    if (id && !this.processing)
      await this.safe(async () => {
        const a = await this.call('GET', '/runs/' + id + '/audience', null, {
          ...(this.human ? { human: true } : {}),
          confidence: this.reliable ? 'verified,high,medium' : '',
        });
        if (this.run?.id === id && this.audienceVersion === version) this.audience = a;
      });
  }
  loadRules() {
    return this.listPage('rules', this.pages.rules);
  }
  selectFile(file?: File) {
    if (this.busy || this.processing) return;
    this.file = file;
    this.sheet = '';
    this.header = '';
    this.mapping = {};
    this.preview = null;
    if (file) this.submit(true);
  }
  async submit(preview = false) {
    if (this.busy || this.processing) return;
    this.busy = true;
    const tab = this.tab;
    await this.safe(async () => {
      let response: any;
      const company_id = this.company || null;
      if (tab === 2) {
        if (!this.file) throw Error('Choose a file first.');
        if (this.file.size > this.cfg.max_bytes) throw Error('File exceeds the upload limit.');
        const form = new FormData();
        form.append('file', this.file);
        form.append(
          'options',
          JSON.stringify({
            preview,
            company_id,
            sheet: this.sheet || null,
            header: this.header === '' ? null : this.header === 'yes',
            mapping: Object.fromEntries(Object.entries(this.mapping).filter(([, v]) => !!v)),
          }),
        );
        response = await this.call('POST', '/upload', form);
        if (preview || response.required) {
          this.preview = response;
          if (response.mapping) this.mapping = { ...response.mapping };
          return;
        }
      } else {
        if (!tab && !validIp(this.single))
          throw Error('Enter one IPv4 or IPv6 address without a port or network prefix.');
        if (tab && !this.multiple.trim()) throw Error('Enter at least one address.');
        response = await this.call('POST', '/lookup', {
          ips: tab ? [this.multiple] : [this.single.trim()],
          company_id,
          preview,
        });
        if (preview) {
          this.listPreview = response;
          return;
        }
      }
      if (tab === 2) {
        this.file = undefined;
        this.preview = null;
      } else if (tab === 1) {
        this.multiple = '';
        this.listPreview = null;
      } else this.single = '';
      await this.open(response);
    });
    this.busy = false;
    this.refresh();
  }
  async open(r: any) {
    this.view = 0;
    this.search = '';
    this.confidence = '';
    this.status = '';
    this.pages.issues.offset = 0;
    this.pages.results.offset = 0;
    this.exportScope = 'all';
    this.run = r;
    this.human = false;
    this.audience = null;
    await this.load();
  }
  clearFilters() {
    this.status = this.confidence = this.search = '';
    return this.load();
  }
  load() {
    this.appliedSearch = this.search.trim();
    return this.changePage('results', { offset: 0, limit: this.pages.results.limit });
  }
  changePage(section: 'results' | 'issues', page: PageRequest, scroll = false) {
    clearTimeout(this.timer);
    const id = this.run.id;
    const results = section === 'results' ? page : this.pages.results;
    const issues = section === 'issues' ? page : this.pages.issues;
    const params = {
      ...results,
      issue_offset: issues.offset,
      issue_limit: issues.limit,
      ...this.filters,
    };
    return this.requestPage(
      'results',
      () => this.call('GET', '/runs/' + id, null, params),
      (r) => {
        this.run = r;
        this.remember(section, page);
        if (section === 'results' && this.resultScroll)
          this.resultScroll.nativeElement.scrollTop = 0;
        if (scroll) this.scrollToSection(section);
        if (this.processing) this.timer = setTimeout(() => this.load(), 1500);
        else if (this.view === 1) this.loadAudience();
      },
      () => this.changePage(section, page, scroll),
    );
  }
  order(field: string) {
    this.desc = this.sort === field ? !this.desc : false;
    this.sort = field;
    this.load();
  }
  async cancel() {
    await this.safe(async () => {
      await this.call('POST', '/runs/' + this.run.id + '/cancel', {});
      await this.load();
    });
  }
  async erase(r: any) {
    if (!await this.requestConfirmation('Permanently delete this run and its visit data?', () => [
      this.company, this.view, this.run?.id, r.id, this.history.includes(r), JSON.stringify(r),
    ])) return;
    await this.safe(async () => {
      await this.call('DELETE', '/runs/' + r.id);
      if (this.run?.id === r.id) {
        this.versions.results++;
        this.loading.results = false;
        this.pageError.results = '';
        delete this.retry.results;
        clearTimeout(this.timer);
        this.run = this.audience = null;
      }
      await this.loadHistory(this.pages.history.offset);
    });
  }
  async download(format: string, template = false) {
    await this.safe(async () => {
      const scope = this.exportScope;
      const params = template ? {} : { ...this.filters, scope, ...this.pages.results };
      const blob = await firstValueFrom(
        this.api.geoExport(template ? '' : this.run.id, format, params),
      );
      const link = document.createElement('a');
      link.href = URL.createObjectURL(blob);
      link.download = (template ? 'visitor-log.' : 'geo-locator-' + scope + '.') + format;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    });
  }
  async copy(value: string) {
    await this.safe(async () => {
      await navigator.clipboard.writeText(value);
      this.notice = 'Copied ' + value;
    });
  }
  details(row: any) {
    this.selected = row;
    this.draft = null;
    this.error = '';
    this.panel.nativeElement.showModal();
    this.refresh();
  }
  correct(row: any = {}, editing = false) {
    this.impact = null;
    this.ruleEdits.saved();
    this.draft = {
      id: editing ? row.id : null,
      ip_prefix: row.ip_prefix || '',
      city: row.city || '',
      region: row.region || '',
      country: row.country || '',
      lat: row.lat ?? null,
      lon: row.lon ?? null,
      note: row.note || '',
    };
    this.selected = null;
    this.error = '';
    this.refresh();
    if (!this.panel.nativeElement.open) this.panel.nativeElement.showModal();
    this.networks = [];
    this.safe(async () => {
      this.networks = await this.call('GET', '/overrides/prefixes');
    });
  }
  async save() {
    if (
      (this.wide || this.overlaps) &&
      !await this.requestConfirmation('This correction may affect several networks. Save it for future runs?', () => [
        this.company, this.view, this.panel.nativeElement.open, this.draft,
        JSON.stringify(this.draft), JSON.stringify(this.networks),
      ])
    ) return;
    await this.safe(async () => {
      const { id, ...body } = this.draft;
      await this.call(id ? 'PATCH' : 'POST', id ? '/overrides/' + id : '/overrides', body);
      this.ruleEdits.saved();
      this.panel.nativeElement.close();
      await this.loadRules();
      this.notice = 'Correction saved for future runs.';
    });
  }
  async removeRule(id: string) {
    if (await this.requestConfirmation('Remove this correction for future runs?', () => [
      this.company, this.view, JSON.stringify(this.rules.find(rule => rule.id === id)),
    ]))
      await this.safe(async () => {
        await this.call('DELETE', '/overrides/' + id);
        await this.loadRules();
      });
  }
  sample() {
    const a = document.createElement('a');
    a.href =
      'data:text/csv;charset=utf-8,' +
      encodeURIComponent(
        this.fields.join(',') +
          '\r\n200,192.0.2.1,example.org,/products,Example,IN,1500,120,2026-01-01T00:00:00Z',
      );
    a.download = 'visitor-log.csv';
    a.click();
  }
}
