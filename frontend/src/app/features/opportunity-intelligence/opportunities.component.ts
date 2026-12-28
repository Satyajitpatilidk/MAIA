import { editor, watchEdits, snapshot } from '../../core/unsaved';
import { AccountStorage } from '../../core/account-storage';
import { RequestStateComponent } from '../../shared/request-state.component';
import { requestMessage } from '../../core/request-message';
import { inject as injectAccess } from '@angular/core';
import { WorkspaceAccess } from '../../core/workspace-access';
import { PostRecommendationsComponent } from '../competitors/post-recommendations.component';
import {
  Component,
  ChangeDetectorRef,
  DoCheck,
  ElementRef,
  HostListener,
  inject,
  OnInit,
  OnDestroy,
  viewChild,
} from '@angular/core';
import { GoogleCooldown, googleSearchKey } from './google-search';
import { FormsModule } from '@angular/forms';
import { discussionWindow, googleDateTerms } from './discussion-window';
import { DomSanitizer, SafeResourceUrl } from '@angular/platform-browser';
import { DatePipe, DecimalPipe, KeyValuePipe } from '@angular/common';
import { firstValueFrom } from 'rxjs';
import { ApiService } from '../../core/api.service';

interface Entry {
  offering?: string;
  value: string;
  origin: 'Manual' | 'AI';
  enabled: boolean;
  reason: string;
  group: string;
}
interface Config {
  exclusions: string;
  known_accounts: string;
  platform: string;
  language: string;
  market: string;
  intent: string;
  competitors: string[];
  ignore_reviewed: boolean;
  exclude_resolved: boolean;
  exclude_promotions: boolean;
  exclude_education: boolean;
  ai_analysis: boolean;
  budget_cents: number;
  context_version: number;
  notify: boolean;
  revision: number;
  offerings: string[];
  sources: Entry[];
  queries: Entry[];
  mode: string;
  method: string;
  kinds: string[];
  minimum: number;
  limit: number;
}
interface Run {
  id: string;
  name: string;
  created_at: string;
  status: string;
  retrieved: number;
  duplicates: number;
  warnings: string[];
  ids: string[];
  sources: string[];
  checkpoints: Record<string, { rows: number; matches: number }>;
  reserved: number;
  leads?: Lead[];
}
interface Campaign {
  id?: string;
  name: string;
  interval_minutes: number;
  lookback_hours: number;
  enabled: boolean;
  config?: Config;
  next_at?: string;
  revision?: number;
}
interface Lead {
  workflow: any;
  version_id: number;
  version: string;
  evidence: string;
  next_action: string;
  urgency: string;
  competitor: string;
  problem: string;
  audience: string;
  feedback_weight: number;
  outdated: boolean;
  id: string;
  sources: string[];
  published: string;
  score: number;
  offering: string;
  text: string;
  parent: string;
  author: string;
  url: string;
  profile: string;
  kind: string;
  confidence: string;
  intent: string;
  terms: string[];
  factors: Record<string, number>;
  methods: string[];
  queries: string[];
  status: string;
  notes: string;
}
interface DiscussionPreview {
  title: string;
  url: string;
  community: string;
  kind: 'Post' | 'Comment';
  snippet: string;
  published: string | null;
}

interface Workspace {
  browser_only?: boolean;
  google_cx?: string;
  bookmarks?: string[];
  batch_cents: number;
  campaigns: Campaign[];
  runs: Run[];
  permissions: string[];
  publish_enabled: boolean;
  ai_enabled: boolean;
  context_version: number;
  competitors: { id: string; name: string }[];
  documents: number;
  websites: string[];
  senders: Record<string, boolean>;
  more: boolean;
  config: Config;
  offerings: { id: string; name: string; type: string }[];
  providers: Record<string, boolean>;
  leads: Lead[];
}

export function timeWindow(period: string, now: Date, from: string, to: string) {
  const start = new Date(now);
  if (period === 'Custom') {
    if (!from || !to || new Date(from) >= new Date(to))
      throw new Error('Choose a valid date range.');
    return { start: new Date(from).toISOString(), end: new Date(to).toISOString() };
  }
  if (/^\d+h$/.test(period)) start.setTime(now.getTime() - Number(period.slice(0, -1)) * 3600000);
  else {
    start.setHours(0, 0, 0, 0);
    if (period === 'This week') start.setDate(start.getDate() - ((start.getDay() + 6) % 7));
    if (period === 'This month') start.setDate(1);
  }
  return { start: start.toISOString(), end: now.toISOString() };
}

export function subredditName(raw: string): string | null {
  if (!raw.trim()) return '';
  const match = raw
    .trim()
    .match(/^(?:(?:https:\/\/(?:www\.|old\.)?reddit\.com\/|\/)?r\/)?([a-z0-9_]{2,21})\/?$/i);
  return match?.[1] ?? null;
}

export function redditSearch(raw: string, query: string, type: string, time: string, sort: string) {
  const community = subredditName(raw);
  if (community === null || !['hour', 'day', 'week', 'month', 'year', 'all'].includes(time))
    return '';
  const root = 'https://www.reddit.com/' + (community ? 'r/' + community + '/' : '');
  if (!query.trim()) return community ? root + (type === 'comments' ? 'comments/' : 'new/') : '';
  const params = new URLSearchParams({ q: query.trim(), type, sort, t: time });
  if (community) params.set('restrict_sr', '1');
  return root + 'search/?' + params;
}

export function googleRedditSearch(
  raw: string,
  phrase: string,
  period: string,
  dates = discussionWindow(period, new Date()),
) {
  if (dates.error || (!dates.inline && !dates.native)) return '';
  const community = subredditName(raw);
  if (community === null || (!community && !phrase.trim())) return '';
  const site = 'site:reddit.com/r/' + (community ? community + '/comments/' : '');
  const terms = dates.native ? '' : googleDateTerms(dates);
  const params = new URLSearchParams({ q: site + ' ' + (phrase.trim() || 'discussion') + terms });
  const range: Record<string, string> = { hour: 'h', day: 'd', week: 'w', month: 'm', year: 'y' };
  if (range[period]) params.set('tbs', 'qdr:' + range[period]);
  return 'https://www.google.com/search?' + params;
}

@Component({
  selector: 'app-opportunities',
  providers: [GoogleCooldown],
  standalone: true,
  imports: [RequestStateComponent, PostRecommendationsComponent, FormsModule, DatePipe, DecimalPipe, KeyValuePipe],
  templateUrl: './opportunities.component.html',
  styleUrl: './opportunities.component.scss',
})
export class OpportunitiesComponent implements OnInit, OnDestroy, DoCheck {
  private readonly selectionEdits = editor('selected leads', () =>
    this.selectedIds.length && [this.company,this.selectedIds]);
  private revision = 0;
  private leadChanges = new Set<string>();
  private readonly reviewEdits = editor('lead notes or replies', () =>
    this.leadChanges.size && [this.company, this.selected, this.revision]);
  private configBase = '';
  private readonly settingsEdits = editor('discovery settings', () =>
    this.configBase && this.data?.config && snapshot(this.config) !== this.configBase && this.config);
  private readonly campaignEdits = watchEdits('the campaign', () => this.campaign);
  private readonly searchEdits = watchEdits('the search brief', () =>
    [this.community,this.phrase,this.linkInput,this.source,this.group,this.query]);
  trackField(field: string, value: unknown, original: unknown) {
    ++this.revision;
    if (value === original) this.leadChanges.delete(field);
    else this.leadChanges.add(field);
  }
  private reviewSaved(reply: boolean) {
    for (const field of this.leadChanges)
      if (field.startsWith('reply') === reply) this.leadChanges.delete(field);
  }
  private leaveReview(action: () => void) {
    const proceed = () => { this.leadChanges.clear(); action(); this.cd.markForCheck(); };
    if (!this.reviewEdits.intercept(proceed)) proceed();
  }
  private readonly reviewPanel = viewChild<ElementRef<HTMLElement>>('reviewPanel');
  private focusReview(id: string) {
    requestAnimationFrame(() => {
      const panel = this.reviewPanel()?.nativeElement;
      if (panel && this.active?.id === id) {
        panel.focus({ preventScroll: true });
        panel.scrollIntoView?.({ block: 'start' });
      }
    });
  }
  selectLead(id: string) {
    if (this.active?.id === id) return this.focusReview(id);
    this.leaveReview(() => {
      this.selected = id;
      this.focusReview(id);
    });
  }
  returnToList(list: HTMLElement) {
    list.querySelector<HTMLButtonElement>('button.lead.on')?.focus();
  }
  setLeadOrder(key: 'filter' | 'tier' | 'sort', value: string, control?: HTMLSelectElement) {
    const current = this.active?.id;
    const previous = this[key];
    const apply = () => {
      this[key] = value;
      if (control) control.value = value;
      if (key === 'sort') this.remember();
    };
    // A reorder can retain the exact same live editor. Keep tracking it.
    this[key] = value;
    const keepsLead = this.active?.id === current;
    this[key] = previous;
    if (keepsLead) return apply();
    if (control) control.value = previous;
    this.leaveReview(apply);
  }
  readonly workspaceAccess = injectAccess(WorkspaceAccess);
  private storage = inject(AccountStorage);
  private api = inject(ApiService);
  private cd = inject(ChangeDetectorRef);
  companies: { id: string; name: string }[] = [];
  company = '';
  data?: Workspace;
  tab = 'Lead Inbox';
  community = '';
  phrase = '';
  contentType = 'posts';
  redditTime = 'week';
  rangeFrom = '';
  rangeTo = '';
  readonly zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  readonly cooldown = inject(GoogleCooldown);
  get dates() {
    return discussionWindow(this.redditTime, new Date(), this.rangeFrom, this.rangeTo);
  }
  get hasScope() {
    return !this.invalidCommunity && !!(this.community.trim() || this.phrase.trim());
  }
  get exaAllowed() {
    return (
      this.hasScope && this.redditSort !== 'top' && (this.dates.native || this.dates.hours > 0)
    );
  }
  redditSort = 'new';
  linkInput = '';

  private sanitizer = inject(DomSanitizer);
  private readonly googleHeading = viewChild<ElementRef<HTMLElement>>('googleHeading');
  private launchNumber = 0;
  googleSearch: {
    company: string;
    engine: string;
    key: string;
    frame: SafeResourceUrl;
    query: string;
    period: string;
    googleUrl: string;
    redditUrl: string;
  } | null = null;
  googleNotice = '';
  get googleFrame() {
    return this.googleSearch?.frame ?? null;
  }
  get googleUrl() {
    return googleRedditSearch(this.community, this.phrase, this.redditTime, this.dates);
  }
  get googleEngine() {
    const cx = this.data?.google_cx;
    return this.tab === 'Explore Leads' &&
      this.data?.permissions?.includes('discover') &&
      cx &&
      /^[a-zA-Z0-9:_-]{5,100}$/.test(cx)
      ? cx
      : '';
  }
  private searchKey(dates: ReturnType<typeof discussionWindow>) {
    const community = subredditName(this.community);
    if (
      !this.company ||
      !this.googleEngine ||
      !dates.inline ||
      community === null ||
      (!community && !this.phrase.trim())
    )
      return '';
    return googleSearchKey(
      this.company,
      this.googleEngine,
      community,
      this.phrase,
      dates.start,
      dates.end,
    );
  }
  get sameGoogleSearch() {
    return !!this.googleSearch && this.googleSearch.key === this.searchKey(this.dates);
  }
  ngDoCheck() {
    if (
      this.googleSearch &&
      (this.googleSearch.company !== this.company || this.googleSearch.engine !== this.googleEngine)
    )
      this.clearPreviews();
  }
  @HostListener('window:focus')
  @HostListener('document:visibilitychange')
  updateCooldown() {
    this.cooldown.sync();
  }
  showGoogle(refresh = false) {
    if (!this.alive || this.busy) return;
    const dates = this.dates;
    const key = this.searchKey(dates);
    if (!key) return;
    if (!refresh && key === this.googleSearch?.key) {
      this.googleNotice = 'Showing existing results.';
      this.googleHeading()?.nativeElement.focus();
      return;
    }
    if (refresh && key !== this.googleSearch?.key) return;
    if (!this.cooldown.begin()) return;
    this.draftChanged();
    const cx = this.googleEngine;
    const query = new URL(googleRedditSearch(this.community, this.phrase, 'all')).searchParams.get(
      'q',
    )!;
    const params = new URLSearchParams({
      cx,
      q: query + googleDateTerms(dates),
      period: this.redditTime,
      launch: String(++this.launchNumber),
    });
    if (dates.start) {
      params.set('start', dates.start);
      params.set('end', dates.end);
    }
    // A stable trusted URL keeps the same sandbox alive across edits and change detection.
    this.googleSearch = {
      company: this.company,
      engine: cx,
      key,
      frame: this.sanitizer.bypassSecurityTrustResourceUrl('/reddit-google.html?' + params),
      query: [
        this.phrase.trim(),
        subredditName(this.community) ? 'r/' + subredditName(this.community) : 'All Reddit',
      ]
        .filter(Boolean)
        .join(' · '),
      period: dates.label,
      googleUrl: this.googleUrl,
      redditUrl: this.redditUrl,
    };
  }
  previews: DiscussionPreview[] | null = null;
  previewError = '';
  draftChanged() {
    this.googleNotice = '';
    this.previews = null;
    this.previewError = '';
  }
  clearPreviews() {
    this.googleSearch = null;
    this.draftChanged();
  }
  searchDiscussions() {
    if (!this.exaAllowed || !this.data.permissions?.includes('discover')) return;
    this.work('Searching indexed Reddit discussions…', async () => {
      this.clearPreviews();
      const company = this.company;
      const request = {
        phrase: this.phrase.trim(),
        community: subredditName(this.community),
        period: this.redditTime,
        order: this.redditSort,
        kind: this.contentType,
      };
      try {
        const response = await firstValueFrom(
          this.api.request<{ results: DiscussionPreview[] }>(
            'POST',
            this.path + '/reddit-search',
            request,
          ),
        );
        if (this.alive && this.company === company && this.tab === 'Explore Leads') {
          this.previews = response.results;
        }
      } catch (error: any) {
        this.previewError = requestMessage(error, 'Search unavailable. Try again or open Reddit directly.');
      }
    });
  }

  get redditUrl() {
    if (!this.phrase.trim() && this.redditTime !== 'all') return '';
    return redditSearch(
      this.community,
      this.phrase,
      this.contentType,
      this.redditTime,
      this.redditSort,
    );
  }
  get invalidCommunity() {
    return subredditName(this.community) === null;
  }
  matchesOffering(entry: Entry) {
    return (
      entry.enabled &&
      (!entry.offering ||
        !this.config.offerings.length ||
        this.config.offerings.includes(entry.offering))
    );
  }
  get communities() {
    return this.config.sources.filter((s) => this.matchesOffering(s) && /^r\//i.test(s.value));
  }
  get phrases() {
    const enabled = this.config.queries
      .filter((q) => this.matchesOffering(q))
      .map((q) => q.value.trim());
    const offerings = this.data.offerings.filter(
      (o) => !this.config.offerings.length || this.config.offerings.includes(o.id),
    );
    return [
      ...new Set(
        [
          ...enabled,
          ...offerings.flatMap((o) => [
            'looking for ' + o.name,
            o.name + ' recommendations',
            o.name + ' alternatives',
          ]),
        ].filter(Boolean),
      ),
    ];
  }
  explore(source = '', phrase = '') {
    this.show('Explore Leads');
    this.community = source;
    this.phrase = phrase;
  }
  bookmark(action: 'save' | 'remove', url: string) {
    this.work(action === 'save' ? 'Saving link' : 'Removing link', async () => {
      const result = await firstValueFrom(
        this.api.request<{ bookmarks: string[]; revision: number }>(
          'POST',
          this.path + '/bookmarks',
          { url: url.trim(), action, revision: this.config.revision },
        ),
      );
      const duplicate = result.bookmarks.length === (this.data.bookmarks || []).length;
      this.data.bookmarks = result.bookmarks;
      this.config.revision = result.revision;
      if (action === 'save' && this.linkInput === url) this.linkInput = '';
      this.notice =
        action === 'remove'
          ? 'Link removed.'
          : duplicate
            ? 'Already saved.'
            : 'Link saved to Saved Leads.';
    });
  }
  readonly navigation = [
    { label: 'Discover', items: ['Explore Leads', 'Source Watchlist', 'Query Studio'] },
    { label: 'Manage', items: ['Lead Inbox', 'Saved Leads'] },
    { label: 'Engage', items: ['Automation', 'Outreach'] },
    { label: 'Measure', items: ['Market Intelligence', 'Analytics'] },
  ];
  readonly tabs = this.navigation.flatMap(group => group.items);
  get activeGroup() {
    return this.navigation.find(group => group.items.includes(this.tab))?.label;
  }
  get visibleGroups() {
    const allowed = this.availableTabs;
    return this.navigation.map(group => ({
      label: group.label, items: group.items.filter(item => allowed.includes(item))
    })).filter(group => group.items.length);
  }
  topic = '';
  get companyName() {
    return this.companies.find((c) => c.id === this.company)?.name || '';
  }
  remove(l: Lead) {
    this.work('Removing conversation', async () => {
      await firstValueFrom(this.api.request('DELETE', this.path + '/leads/' + l.id));
      this.data.leads = this.data.leads.filter((x) => x.id !== l.id);
    });
  }
  tier = 'All';
  report: any;
  days = 30;
  selectedIds: string[] = [];
  edited = false;
  campaign: Campaign = this.freshCampaign();
  timer?: ReturnType<typeof setTimeout>;
  alive = true;
  freshCampaign(): Campaign {
    return { name: '', interval_minutes: 360, lookback_hours: 12, enabled: false };
  }
  ngOnDestroy() {
    this.alive = false;
    this.clearPreviews();
    clearTimeout(this.timer);
  }
  get availableTabs() {
    return this.tabs.filter(
      (t) =>
        !['Market Intelligence', 'Analytics'].includes(t) ||
        this.data.permissions?.includes('analytics'),
    );
  }
  get estimate() {
    const sources = this.config.sources.filter(
      (s) =>
        s.enabled &&
        (this.config.mode === 'Hybrid' || s.origin === this.config.mode) &&
        (this.config.platform === 'All' ||
          this.config.platform === (s.value.startsWith('#') ? 'X' : 'Reddit')),
    );
    const x = this.data.providers['X'] ? sources.filter((s) => s.value.startsWith('#')).length : 0;
    return Math.ceil(
      x * Math.max(10, this.config.limit) * (this.config.method === 'Both' ? 6 : 3) +
        (this.config.ai_analysis
          ? Math.ceil(this.config.limit / 10) * sources.length * this.data.batch_cents
          : 0),
    );
  }
  periods = {
    '1h': 'Last hour',
    '6h': 'Last 6 hours',
    '12h': 'Last 12 hours',
    '24h': 'Last 24 hours',
    '72h': 'Last 3 days',
    '168h': 'Last 7 days',
    '720h': 'Last 30 days',
    Today: 'Today',
    'This week': 'This week',
    'This month': 'This month',
    Custom: 'Custom',
  };
  period = '12h';
  from = '';
  to = '';
  busy = '';
  error = '';
  notice = '';
  warnings: string[] = [];
  setup = false;
  source = '';
  query = '';
  filter = '';
  group = '';
  selected = '';
  sort = 'Score';
  runIds: string[] | null = null;
  statuses = ['New', 'Saved', 'Contacted', 'Responded', 'Converted', 'Dismissed', 'Closed'];
  get path() {
    return '/opportunities/' + this.company;
  }
  get config() {
    return this.data.config;
  }
  get groups() {
    return [...new Set(this.config.sources.map((s) => s.group).filter(Boolean))];
  }
  get leads() {
    return this.data.leads
      .filter(
        (l) =>
          (this.tab === 'Saved Leads'
            ? l.status !== 'New'
            : l.status !== 'Dismissed' && (!this.runIds || this.runIds.includes(l.id))) &&
          (this.tier === 'All' ||
            (this.tier === 'Monitored'
              ? l.workflow.monitor
              : this.tier === 'Hot'
                ? l.score >= 85
                : this.tier === 'Warm'
                  ? l.score >= 70 && l.score < 85
                  : l.score < 70)) &&
          (!this.filter || l.sources.includes(this.filter)),
      )
      .sort((a, b) =>
        this.sort === 'Score'
          ? b.score + (b.feedback_weight || 0) - (a.score + (a.feedback_weight || 0))
          : Date.parse(b.published) - Date.parse(a.published),
      );
  }
  get active() {
    return this.leads.find((l) => l.id === this.selected) || this.leads[0];
  }
  async work(label: string, fn: () => Promise<void>) {
    if (this.busy) return;
    this.busy = label;
    this.error = '';
    this.notice = '';
    this.warnings = [];
    try {
      await fn();
    } catch (e: any) {
      this.error = requestMessage(e, 'Unable to complete request.');
    } finally {
      this.busy = '';
      this.cd.markForCheck();
    }
  }
  ngOnInit() { this.loadCompanies(); }
  loadCompanies() {
    this.work('Loading companies', async () => {
      this.companies = await firstValueFrom(this.api.listContexts());
      if (this.companies.length) {
        const url = new URL(location.href);
        await this.load(
          this.companies.find((c) => c.id === url.searchParams.get('company'))?.id ||
            this.companies[0].id,
        );
        const view = url.searchParams.get('tab');
        if (view && this.availableTabs.includes(view)) {
          this.tab = view;
          this.setup = false;
          if (view === 'Analytics' || view === 'Market Intelligence')
            this.report = await firstValueFrom(this.api.request('GET', this.path + '/analytics'));
        }
        const rival = url.searchParams.get('competitor');
        if (rival && this.data.competitors?.some((c) => c.id === rival)) {
          if (!this.config.competitors.includes(rival)) this.config.competitors.push(rival);
          this.setup = true;
          this.notice = 'Competitor selected. Review switching queries before searching.';
        }
        const run = url.searchParams.get('run');
        if (run) {
          this.results(
            await firstValueFrom(
              this.api.request<Run>('GET', this.path + '/runs/' + encodeURIComponent(run)),
            ),
            true,
          );
        }
        const lead = url.searchParams.get('lead');
        if (lead) {
          let item = this.data.leads.find((l) => l.id === lead);
          if (!item) {
            item = await firstValueFrom(
              this.api.request('GET', this.path + '/leads/' + encodeURIComponent(lead)),
            );
            this.data.leads.unshift(item);
          }
          this.openLead(item);
        }
      }
    });
  }
  async load(id: string) {
    clearTimeout(this.timer);
    this.topic = '';
    this.report = null;
    this.campaign = this.freshCampaign();
    this.tier = 'All';
    this.selectedIds = [];
    this.company = id;
    this.configBase = '';
    this.leadChanges.clear();
    this.searchEdits.saved();
    this.campaignEdits.saved();
    this.data = undefined;
    this.source = '';
    this.query = '';
    this.group = '';
    this.filter = '';
    this.selected = '';
    this.runIds = null;
    this.clearPreviews();
    this.community = this.phrase = this.linkInput = '';
    this.data = await firstValueFrom(this.api.request<Workspace>('GET', this.path));
    this.configBase = snapshot(this.config);
    this.tab = this.data.browser_only ? 'Explore Leads' : 'Lead Inbox';
    this.setup = !this.data.browser_only && !this.config.sources.length;
    this.sort = this.storage.read('oi-sort-' + id, true) || 'Score';
    const running = this.data.runs?.find((r) => ['Queued', 'Running'].includes(r.status));
    if (running) this.poll(running.id);
  }
  private readonly recommendations = viewChild(PostRecommendationsComponent);

  async change(id: string, control?: HTMLSelectElement) {
    const prompt = (id !== this.company && this.recommendations()?.confirmCompanySwitch(() => [
      this.company, this.companies.find(c => c.id === id), this.tab, this.selected, this.busy,
    ])) || this.reviewEdits.subtree(() => [this.company, this.tab, this.selected, this.busy]);
    if (prompt) {
      if (control) control.value = this.company;
      if (!await prompt) return;
      if (control) control.value = id;
    }
    this.work('Opening company', () => this.load(id));
  }
  show(tab: string, control?: HTMLSelectElement) {
    if (tab === this.tab) return;
    if (control) control.value = this.tab;
    const apply = () => {
      if (control) control.value = tab;
      this.setTab(tab);
      this.cd.markForCheck();
    };
    if (this.recommendations()?.edits.within(apply)) return;
    if (this.selectedIds.length && this.selectionEdits.within(() => {
      this.leadChanges.clear();
      apply();
    })) return;
    this.leaveReview(apply);
  }
  private setTab(tab: string) {
    if (tab === 'Explore Leads' && this.tab === tab) return;
    this.clearPreviews();
    this.topic = '';
    this.tab = tab;
    this.selected = '';
    this.filter = '';
    this.runIds = null;
    this.setup = false;
    this.tier = 'All';
    this.selectedIds = [];
    if (['Analytics', 'Market Intelligence'].includes(tab)) this.fetchReport();
  }
  remember() {
    this.storage.write('oi-sort-' + this.company, this.sort, true);
  }
  openLead(l: Lead) {
    this.leaveReview(() => {
      this.setTab(l.status === 'New' ? 'Lead Inbox' : 'Saved Leads');
      this.selected = l.id;
      this.focusReview(l.id);
    });
  }
  copy(text: string) {
    this.work('Copying', async () => {
      await navigator.clipboard.writeText(text);
      this.notice = 'Copied.';
    });
  }
  link(l: Lead) {
    this.copy(
      location.origin + '/opportunity-intelligence?company=' + this.company + '&lead=' + l.id,
    );
  }
  get queue() {
    return this.data.leads.filter(
      (l) => l.workflow.draft || l.workflow.sent || l.workflow.dispatching,
    );
  }
  get activeSenders() {
    return Object.keys(this.data.senders || {}).filter((s) => this.data.senders[s]);
  }
  get currentRun() {
    return this.data.runs?.find((r) => ['Queued', 'Running'].includes(r.status));
  }
  get stale() {
    return this.config.context_version && this.config.context_version !== this.data.context_version;
  }
  async more() {
    await this.work('Loading more leads', async () => {
      const next = await firstValueFrom(
        this.api.request<Workspace>('GET', this.path, undefined, {
          offset: this.data.leads.length,
        }),
      );
      this.data.leads.push(
        ...next.leads.filter((l) => !this.data.leads.some((r) => r.id === l.id)),
      );
      this.data.more = next.more;
    });
  }
  toggle(list: string[], value: string) {
    const i = list.indexOf(value);
    if (i < 0) list.push(value);
    else list.splice(i, 1);
  }
  add(list: Entry[], raw: string, origin: Entry['origin'] = 'Manual', reason = '') {
    const value = raw.trim();
    if (!value || list.some((s) => s.value.toLowerCase() === value.toLowerCase())) return;
    list.push({
      value,
      origin,
      reason,
      enabled: true,
      group: list === this.config.sources ? this.group : '',
    });
  }
  enableGroup(group: string) {
    for (const s of this.config.sources) s.enabled = !group || s.group === group;
  }
  switching() {
    for (const c of this.data.competitors.filter((c) => this.config.competitors.includes(c.id))) {
      for (const phrase of [
        'alternative to ' + c.name,
        c.name + ' pricing',
        c.name + ' support',
        'switching from ' + c.name,
      ]) {
        this.add(this.config.queries, phrase.slice(0, 150), 'Manual', 'Competitor · ' + c.name);
      }
    }
    this.show('Query Studio');
  }
  suggest() {
    this.work('Generating suggestions', async () => {
      const result = await firstValueFrom(
        this.api.request('POST', this.path + '/suggest', this.config),
      );
      for (const idea of result.ideas) {
        this.add(this.config.sources, idea.source, 'AI', idea.pain);
        this.add(this.config.queries, idea.query, 'AI', idea.pain);
      }
      this.notice =
        'Review suggestions in Source Watchlist and Query Studio. Save to keep changes.';
    });
  }
  async persist() {
    if (this.stale)
      throw new Error('Review the updated company context and acknowledge it before saving.');
    const sent = snapshot(this.config);
    const saved = await firstValueFrom(this.api.request<Config>('PUT', this.path, this.config));
    this.configBase = snapshot(saved);
    if (snapshot(this.config) === sent) this.data.config = saved;
    else this.config.revision = saved.revision;
  }
  save() {
    this.work('Saving', async () => {
      await this.persist();
      this.notice = 'Discovery settings saved.';
    });
  }
  run(source?: string) {
    this.work('Searching conversations', async () => {
      const window = timeWindow(this.period, new Date(), this.from, this.to);
      await this.persist();
      const result = await firstValueFrom(
        this.api.request<Run>(
          'POST',
          this.path + '/run',
          { ...window, revision: this.config.revision, source },
          { asynchronous: true },
        ),
      );
      this.show('Lead Inbox');
      this.track(result);
    });
  }
  track(r: Run) {
    this.data.runs = [r, ...this.data.runs.filter((x) => x.id !== r.id)];
    if (['Queued', 'Running'].includes(r.status)) this.poll(r.id);
  }
  poll(id: string) {
    clearTimeout(this.timer);
    const company = this.company;
    this.timer = setTimeout(async () => {
      if (!this.alive || company !== this.company) return;
      try {
        const r = await firstValueFrom(this.api.request<Run>('GET', this.path + '/runs/' + id));
        if (!this.alive || company !== this.company || !this.data) return;
        this.track(r);
        if (!['Queued', 'Running'].includes(r.status)) this.results(r, false);
      } catch {
        if (this.company === company)
          this.error = 'Progress unavailable. Reopen Automation to check this run.';
      }
      this.cd.markForCheck();
    }, 1800);
  }
  results(r: Run, open: boolean) {
    // A background run must not replace an open editor or its version while it is dirty.
    const editing = this.leadChanges.size ? this.active : undefined;
    const incoming = r.leads.map(lead => lead.id === editing?.id ? editing : lead);
    this.data.leads = [...incoming, ...this.data.leads.filter((l) => !r.ids.includes(l.id))];
    if (open) this.show('Lead Inbox');
    if (editing) this.selected = editing.id;
    if (this.tab === 'Lead Inbox' && (!editing || r.ids.includes(editing.id))) this.runIds = r.ids;
    this.warnings = r.warnings;
    this.notice = r.status + ' · ' + r.retrieved + ' retrieved · ' + r.ids.length + ' matched';
  }
  viewRun(r: Run) {
    this.work('Retrieving results', async () =>
      this.results(
        await firstValueFrom(this.api.request<Run>('GET', this.path + '/runs/' + r.id)),
        true,
      ),
    );
  }
  controlRun(r: Run, action: string) {
    this.work('Updating run', async () => {
      const result = await firstValueFrom(
        this.api.request<Run>('POST', this.path + '/runs/' + r.id + '/' + action),
      );
      if (action === 'cancel') clearTimeout(this.timer);
      this.track(result);
    });
  }
  editCampaign(c: Campaign) {
    this.campaign = { ...c };
    this.data.config = { ...structuredClone(c.config), revision: this.config.revision };
    this.setup = true;
    this.notice = 'Campaign settings loaded. Saving will also update discovery settings.';
  }
  saveCampaign() {
    this.work('Saving campaign', async () => {
      await this.persist();
      const { id, name, interval_minutes, lookback_hours, enabled, revision } = this.campaign;
      const c = await firstValueFrom(
        this.api.request<Campaign>('POST', this.path + '/campaigns', {
          id,
          name,
          interval_minutes,
          lookback_hours,
          enabled,
          revision,
        }),
      );
      this.data.campaigns = [c, ...this.data.campaigns.filter((row) => row.id !== c.id)];
      this.campaign = this.freshCampaign();
      this.campaignEdits.saved();
      this.notice = 'Campaign saved.';
    });
  }
  controlCampaign(c: Campaign, action: string) {
    this.work('Updating campaign', async () => {
      const result = await firstValueFrom(
        this.api.request('POST', this.path + '/campaigns/' + c.id + '/' + action),
      );
      if (action === 'run') this.track(result);
      else if (action === 'delete')
        this.data.campaigns = this.data.campaigns.filter((x) => x.id !== c.id);
      else this.data.campaigns = [result, ...this.data.campaigns.filter((x) => x.id !== result.id)];
    });
  }
  async update(l: Lead, status: string, notes: string, extra: Record<string, unknown> = {}) {
    const row = await firstValueFrom(
      this.api.request('PATCH', this.path + '/leads/' + l.id, {
        status,
        notes,
        version_id: l.version_id,
        ...extra,
      }),
    );
    Object.assign(l, row);
  }
  review(l: Lead, status: string, notes: string, extra: Record<string, unknown> = {}) {
    if (!this.data || this.active !== l) return;
    this.work('Saving review', async () => {
      const revision = this.revision;
      await this.update(l, status, notes, extra);
      if (revision === this.revision) this.reviewSaved(false);
      this.notice = 'Review saved.';
    });
  }
  bulk() {
    this.work('Saving selected leads', async () => {
      for (const l of this.leads.filter(
        (l) => this.selectedIds.includes(l.id) && l.status === 'New',
      ))
        await this.update(l, 'Saved', l.notes);
      this.selectedIds = [];
      this.notice = 'Selected leads saved.';
    });
  }
  draft(
    l: Lead,
    action: string,
    sender = 'Manual',
    tone = 'Professional',
    message = '',
    rules = false,
  ) {
    if (!this.data || this.active !== l) return;
    this.work('Updating outreach', async () => {
      const revision = this.revision;
      const row = await firstValueFrom(
        this.api.request('POST', this.path + '/leads/' + l.id + '/outreach', {
          action,
          sender,
          tone,
          message,
          rules_checked: rules,
          confirmation: l.workflow.draft?.confirmation || '',
        }),
      );
      Object.assign(l, row);
      if (revision === this.revision) this.reviewSaved(true);
      this.notice = action === 'publish' ? 'Response published.' : 'Outreach updated.';
    });
  }
  connect(sender: string, connected: boolean) {
    this.work('Checking account', async () => {
      this.data.senders = await firstValueFrom(
        this.api.request('POST', this.path + '/accounts', { sender, connected }),
      );
      if (!connected)
        for (const lead of this.data.leads)
          if (lead.workflow.draft?.sender === sender) lead.workflow.draft = null;
    });
  }
  fetchReport(download = false) {
    this.work('Preparing report', async () => {
      this.report = await firstValueFrom(
        this.api.request('GET', this.path + '/analytics', undefined, {
          days: this.days,
          export: download,
        }),
      );
      if (download) {
        const url = URL.createObjectURL(
          new Blob([JSON.stringify(this.report, null, 2)], { type: 'application/json' }),
        );
        const a = document.createElement('a');
        a.href = url;
        a.download = 'opportunities-' + this.days + 'd.json';
        a.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      }
    });
  }
}
