import { watchEdits } from '../../core/unsaved';
import { injectConfirmation } from '../../shared/confirmation.component';
import { RequestStateComponent } from '../../shared/request-state.component';
import { requestMessage } from '../../core/request-message';
import { inject as injectAccess } from '@angular/core';
import { WorkspaceAccess } from '../../core/workspace-access';
import {
  Directive,
  ElementRef,
  Component,
  ChangeDetectorRef,
  Input,
  Output,
  EventEmitter,
  inject,
  OnChanges,
  OnDestroy,
} from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { firstValueFrom } from 'rxjs';
import { ApiService } from '../../core/api.service';

const metrics =
  'reach impressions reactions comments shares saves clicks visits follows views seconds completion leads conversions spend revenue'.split(
    ' ',
  );
const content = 'external_id url caption hook cta hashtags pillar campaign objective notes'.split(
  ' ',
);
const formats: Record<string, string[]> = {
  instagram: ['static', 'carousel', 'reel', 'story'],
  linkedin: ['static', 'document_carousel', 'text', 'video', 'poll', 'case_snippet'],
};
const local = (date = new Date()) =>
  new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 19);
export function checkpoint(p: any, hours: number, scope: string) {
  return p.snapshots.find((s: any) => {
    const age = (Date.parse(s.observed_at) - Date.parse(p.published_at)) / 3600000;
    return (!scope || s.scope === scope) && (!hours || (age <= hours && age >= hours * 0.9));
  });
}
export function outcome(m: any, k: string) {
  if (k === 'interaction %')
    return m.impressions && ['reactions', 'comments', 'shares'].every((x) => m[x] != null)
      ? (100 * (m.reactions + m.comments + m.shares)) / m.impressions
      : null;
  if (k === 'save %') return m.reach && m.saves != null ? (100 * m.saves) / m.reach : null;
  if (k === 'lead %') return m.clicks && m.leads != null ? (100 * m.leads) / m.clicks : null;
  return m[k] ?? null;
}
@Directive({ selector: '[postPreview]', standalone: true })
class PostPreview implements OnDestroy {
  @Output() postPreview = new EventEmitter<void>();
  private observer?: IntersectionObserver;
  constructor() {
    if (typeof IntersectionObserver !== 'undefined') {
      this.observer = new IntersectionObserver((entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          this.observer?.disconnect();
          this.postPreview.emit();
        }
      });
      this.observer.observe(inject(ElementRef).nativeElement);
    }
  }
  ngOnDestroy() {
    this.observer?.disconnect();
  }
}
@Component({
  selector: 'app-our-posts',
  standalone: true,
  imports: [RequestStateComponent, FormsModule, CommonModule, PostPreview],
  templateUrl: './our-posts.component.html',
  styleUrl: './our-posts.component.scss',
})
export class OurPostsComponent implements OnChanges, OnDestroy {
  readonly edits = watchEdits('this post', () => this.panel === 'Edit' ?
    this.form : this.panel === 'Detail' ? [this.alt,this.transcript] :
    this.panel === 'Snapshot' ? this.snap :
    this.panel === 'Import' ? [this.mapping,this.zone,this.file,this.preview?.rows?.map((r:any) => r.checked)] : null);
  editCurrent() { this.edits.leave(() => this.edit(this.current)); }
  measureCurrent(s?: any) { this.edits.leave(() => this.observation(this.current,s)); }
  backToLibrary() {
    this.edits.leave(() => { this.start(''); this.clearLink.emit(); });
  }
  private readonly requestConfirmation = injectConfirmation();
  readonly workspaceAccess = injectAccess(WorkspaceAccess);
  @Input() company = '';
  @Input() guide: any;
  @Input() guides: any[] = [];
  @Input() performance = false;
  @Input() linked: any;
  @Output() clearLink = new EventEmitter<void>();
  @Output() research = new EventEmitter<string[]>();
  api = inject(ApiService);
  cd = inject(ChangeDetectorRef);
  rows: any[] = [];
  filtered: any[] = [];
  selected: any[] = [];
  stats: any[] = [];
  peak = 1;
  versions: any[] = [];
  batches: any[] = [];
  metrics = metrics;
  content = content;
  formats = formats;
  allFormats = [...new Set(Object.values(formats).flat())];
  fields = [
    'platform',
    'account',
    'external_id',
    'url',
    'published_at',
    'format',
    ...content.slice(2),
    'observed_at',
    'scope',
    'currency',
    ...metrics,
  ];
  scopes = ['organic', 'paid', 'mixed', 'unknown'];
  measures = ['interaction %', 'save %', 'lead %', ...metrics];
  busy = false;
  error = '';
  message = '';
  mode = 'Grid';
  panel = '';
  page = 1;
  size = 12;
  archived = false;
  filter: any = {};
  hours = 0;
  distribution = '';
  metric = 'reach';
  group = 'format';
  oldest = false;
  includeMedia = false;
  form: any = {};
  snap: any = {};
  current: any;
  history: any[] = [];
  images: Record<string, string> = {};
  alt = '';
  transcript = '';
  mapping: any = {};
  preview: any;
  file?: File;
  zone = '+05:30';
  result: any;
  showMissing = false;
  private epoch = 0;
  private imageEpoch = 0;
  get root() {
    return '/companies/' + this.company + '/our-posts';
  }
  get pages() {
    return Math.ceil(this.filtered.length / this.size);
  }
  get visible() {
    return this.filtered.slice((this.page - 1) * this.size, this.page * this.size);
  }
  get numbers() {
    return Array.from({ length: this.pages }, (_, i) => i + 1).filter(
      (n) => Math.abs(n - this.page) < 3 || n === 1 || n === this.pages,
    );
  }
  ngOnChanges(ch: any) {
    if (ch.company) {
      this.edits.saved();
      this.epoch++;
      this.busy = false;
      this.rows = [];
      this.filtered = [];
      this.selected = [];
      this.filter = {};
      this.current = null;
      this.form = {};
      this.snap = {};
      this.file = undefined;
      this.accounts = [];
      this.panel = '';
      this.preview = undefined;
      this.batches = [];
      this.versions = [];
      this.release();
      this.loadInitial();
    }
    if (ch.performance) {
      this.hours = this.performance ? 168 : 0;
      this.distribution = this.performance ? 'organic' : '';
      this.apply();
    }
  }
  loadFailed = false;
  private loadingInitial = false;
  loadInitial() {
    if (this.busy) return;
    this.loadingInitial = true;
    this.run(async () => {
      await this.load();
      if (this.linked) this.edit();
    });
  }
  ngOnDestroy() {
    this.epoch++;
    this.release();
  }
  release() {
    this.imageEpoch++;
    Object.values(this.images).forEach((u) => URL.revokeObjectURL(u));
    this.images = {};
  }
  async call(path: string, body?: any, method = body === undefined ? 'GET' : 'POST') {
    const epoch = this.epoch;
    const r = await firstValueFrom(this.api.request(method, this.root + path, body));
    if (epoch !== this.epoch) throw Error('Context changed');
    return r;
  }
  async run(fn: () => Promise<any>) {
    if (this.busy) return;
    const epoch = this.epoch;
    this.busy = true;
    this.loadFailed = false;
    this.error = this.message = '';
    try {
      await fn();
    } catch (e: any) {
      if (epoch === this.epoch) this.error = requestMessage(e, 'Could not update the post library.');
    } finally {
      if (epoch === this.epoch) {
        this.loadFailed = this.loadingInitial && !!this.error;
        this.loadingInitial = false;
        this.busy = false;
        this.cd.markForCheck();
      }
    }
  }
  async load() {
    const all: any[] = [];
    for (;;) {
      const rows = await this.call('?offset=' + all.length + '&archived=' + this.archived);
      all.push(...rows);
      if (rows.length < 200) break;
    }
    this.rows = all;
    this.selected = [];
    this.apply();
    this.release();
    this.versions = await this.call('/styles');
    if (this.current) this.current = all.find((x) => x.id === this.current.id);
  }
  refresh() {
    this.run(() => this.load());
  }
  // The desktop column and the mobile metric card identify the same post.
  comparisonHeading(p: {
    account: string;
    external_id?: string;
    url?: string;
    format: string;
    guide?: string;
    version?: number;
  }): string {
    return `${p.account ?? ''} · ${p.external_id || p.url || ''} · ${p.format ?? ''} · ${p.guide || 'Unlinked'} ${p.version ?? ''}`;
  }

  sample(p: any) {
    return checkpoint(p, this.hours, this.distribution);
  }
  value(p: any, k = this.metric) {
    return outcome(this.sample(p)?.metrics || {}, k);
  }
  apply() {
    const f = this.filter;
    this.filtered = this.rows.filter((p) => {
      const day = local(new Date(p.published_at)).slice(0, 10);
      return (
        (!f.from || day >= f.from) &&
        (!f.to || day <= f.to) &&
        (!this.showMissing || this.value(p) == null) &&
        (!f.q ||
          [p.caption, p.hook, p.hashtags, p.account, p.external_id, p.url]
            .join(' ')
            .toLowerCase()
            .includes(f.q.toLowerCase())) &&
        ['platform', 'account', 'format', 'campaign', 'objective', 'pillar', 'guide_id'].every(
          (k) => !f[k] || p[k] === f[k],
        )
      );
    });
    if (this.oldest) this.filtered.reverse();
    this.page = 1;
    const groups = new Map<string, number[]>(),
      totals = new Map<string, number>();
    for (const p of this.filtered) {
      const s = this.sample(p);
      const label =
        this.group === 'style'
          ? p.guide
          : this.group === 'version'
            ? p.guide
              ? p.guide + ' v' + p.version
              : 'Unlinked'
            : this.group === 'day'
              ? local(new Date(p.published_at)).slice(0, 10)
              : this.group === 'hour'
                ? local(new Date(p.published_at)).slice(11, 13) + ':00'
                : p[this.group];
      const key = [
        p.platform,
        p.account,
        p.objective || 'No objective',
        s?.scope || 'No snapshot',
        this.group === 'format' ? (p.guide ? p.guide + ' v' + p.version : 'Unlinked') : p.format,
        label || 'Unknown',
        ...(['spend', 'revenue'].includes(this.metric) ? [s?.currency] : []),
      ].join(' · ');
      if (!groups.has(key)) groups.set(key, []);
      totals.set(key, (totals.get(key) || 0) + 1);
      const n = this.value(p);
      if (n != null) groups.get(key)!.push(n);
    }
    this.stats = Array.from(groups, ([name, a]) => {
      a.sort((x, y) => x - y);
      const n = a.length;
      return {
        name,
        n,
        total: totals.get(name),
        median: n ? (a[Math.floor((n - 1) / 2)] + a[Math.floor(n / 2)]) / 2 : null,
        min: a[0],
        max: a[n - 1],
      };
    });
    this.peak = this.stats.reduce((max, item) => Math.max(max, item.median || 0), 1);
  }
  options(k: string) {
    return [...new Set(this.rows.map((p) => p[k]).filter(Boolean))];
  }
  toggle(p: any) {
    this.selected = this.selected.includes(p)
      ? this.selected.filter((x) => x !== p)
      : [...this.selected, p];
  }
  get compatible() {
    return (
      !!this.hours &&
      new Set(
        this.selected.map((p) =>
          [p.platform, p.account, p.objective, this.sample(p)?.scope].join('|'),
        ),
      ).size === 1 &&
      this.selected.every(
        (p) => this.sample(p) && p.objective && this.sample(p).scope !== 'unknown',
      )
    );
  }
  start(panel: string, p?: any) {
    this.edits.saved();
    this.panel = panel;
    this.current = p;
    this.history = [];
    this.error = this.message = '';
    this.alt = this.transcript = '';
  }
  edit(p?: any) {
    this.start('Edit', p);
    const src = p || this.linked || {};
    this.form = {
      platform: src.platform || 'linkedin',
      account: src.account || '',
      format: src.format || 'static',
      published_at: local(p ? new Date(p.published_at) : new Date()),
      idea_id: src.idea_id || null,
      version_id: src.version_id || null,
    };
    for (const k of content) this.form[k] = src[k] || '';
  }
  save() {
    this.run(async () => {
      const x = this.current;
      const payload = {
        ...this.form,
        published_at: new Date(this.form.published_at).toISOString(),
      };
      const r = await this.call(
        x ? '/' + x.id + '?revision=' + x.revision : '',
        payload,
        x ? 'PUT' : 'POST',
      );
      this.clearLink.emit();
      await this.load();
      this.start(
        'Detail',
        this.rows.find((p) => p.id === (x?.id || r.id)),
      );
      this.message = 'Post saved.';
    });
  }
  detail(p: any) {
    this.start('Detail', p);
    this.run(async () => {
      this.history = await this.call('/' + p.id + '/history');
    });
  }
  archive(p: any) {
    this.edits.leave(() => this.applyArchive(p));
  }
  private applyArchive(p: any) {
    this.run(async () => {
      await this.call('/' + p.id + '/archive?archived=' + !p.archived, {});
      this.start('');
      await this.load();
    });
  }
  observation(p: any, s?: any) {
    this.start('Snapshot', p);
    this.snap = {
      observed_at: local(s ? new Date(s.observed_at) : new Date()),
      metrics: { ...s?.metrics },
      scope: s?.scope || 'unknown',
      currency: s?.currency || '',
      correct: s?.id,
    };
  }
  saveSnapshot() {
    this.run(async () => {
      const { correct, ...data } = this.snap;
      data.metrics = Object.fromEntries(Object.entries(data.metrics).filter(([k, v]) => v != null));
      data.observed_at = new Date(data.observed_at).toISOString();
      await this.call(
        '/' + this.current.id + '/snapshots' + (correct ? '?correct=' + correct : ''),
        data,
      );
      await this.load();
      this.edits.saved();
      this.panel = 'Detail';
      this.message = 'Measurement saved.';
    });
  }
  upload(el: HTMLInputElement, insights = false) {
    if (!el.files?.length) return;
    const data = new FormData();
    for (const f of Array.from(el.files)) data.append(insights ? 'file' : 'files', f);
    data.append('alt', this.alt);
    data.append('transcript', this.transcript);
    el.value = '';
    this.run(async () => {
      if (insights) {
        const r = await this.call('/extract', data);
        this.snap.metrics = { ...r.metrics, ...this.snap.metrics };
        this.message = 'Check extracted numbers and enter the measurement time before saving.';
      } else {
        await this.call('/' + this.current.id + '/media', data);
        await this.load();
        this.edits.saved();
        this.message = 'Media saved.';
      }
    });
  }
  async show(asset: any) {
    if (this.images[asset.id]) return;
    const epoch = this.imageEpoch;
    try {
      const blob = await firstValueFrom(this.api.privateMedia(this.root + '/media/' + asset.id));
      if (epoch === this.imageEpoch && !this.images[asset.id])
        this.images[asset.id] = URL.createObjectURL(blob);
    } catch {
      if (epoch === this.imageEpoch) this.error = 'Unable to load private media.';
    }
    this.cd.markForCheck();
  }
  accounts: any[] = [];
  connections() {
    this.start('Connections');
    this.accounts = [];
    this.run(async () => {
      this.accounts = await this.call('/connections');
    });
  }
  connect(key: string, action: string) {
    this.run(async () => {
      await this.call('/connections/' + key + '/' + action, {});
      this.accounts = await this.call('/connections');
      await this.load();
      this.message = 'Account updated.';
    });
  }
  importResearch() {
    this.run(async () => {
      this.preview = await this.call('/samples');
      this.result = null;
      this.file = undefined;
      this.mapping = {};
      if (!this.preview.rows.length) this.message = 'No eligible company Instagram samples found.';
    });
  }
  openImport() {
    this.start('Import');
    this.file = undefined;
    this.preview = this.result = null;
    this.mapping = {};
    this.run(async () => {
      this.batches = await this.call('/imports');
    });
  }
  template() {
    const url = URL.createObjectURL(
      new Blob([this.fields.join(',') + '\r\n'], { type: 'text/csv' }),
    );
    const a = document.createElement('a');
    a.href = url;
    a.download = 'our-posts.csv';
    a.click();
    URL.revokeObjectURL(url);
  }
  inspect(file?: File) {
    if (file) {
      this.mapping = {};
      this.file = file;
      this.preview = null;
    }
    if (!this.file) return;
    const data = new FormData();
    data.append('file', this.file);
    data.append('zone', this.zone);
    data.append('mapping', JSON.stringify(this.mapping));
    this.run(async () => {
      this.preview = await this.call('/preview', data);
      this.mapping = this.preview.mapping;
      for (const r of this.preview.rows) r.checked = ['create', 'append'].includes(r.action);
    });
  }
  importNow() {
    const picked = this.preview.rows.filter((r: any) => r.checked);
    if (!picked.length) return;
    this.run(async () => {
      this.result = await this.call('/import', { entries: picked.map((r: any) => r.entry) });
      this.edits.saved();
      picked.forEach((r: any, i: number) => {
        const err = this.result.errors.find((x: any) => x.entry === i + 1);
        r.checked = !!err;
        r.action = err ? 'retry' : 'saved';
        r.error = err?.error;
      });
      await this.load();
      this.batches = await this.call('/imports');
    });
  }
  async reverse(batch: string) {
    if (await this.requestConfirmation('Reverse this batch? Untouched new posts will be archived.', () => [
      this.epoch, this.company, this.guide?.id, this.panel, this.busy,
      JSON.stringify(this.batches.find(item => item.batch === batch)), ...this.selected.map(p => p.id),
    ]))
      this.run(async () => {
        await this.call('/imports/' + batch + '/reverse', {});
        await this.load();
        this.batches = await this.call('/imports');
      });
  }
  source() {
    this.run(async () => {
      const r = await this.call('/research', {
        post_ids: this.selected.map((p) => p.id),
        guide_id: this.guide.id,
        include_media: this.includeMedia,
      });
      this.research.emit(r.source_ids);
    });
  }
}
