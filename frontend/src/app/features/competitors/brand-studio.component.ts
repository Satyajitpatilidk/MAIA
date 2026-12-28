import { viewChild } from '@angular/core';
import { editor, watchEdits } from '../../core/unsaved';
import { AccountStorage } from '../../core/account-storage';
import { injectConfirmation } from '../../shared/confirmation.component';
import { RequestStateComponent } from '../../shared/request-state.component';
import { requestMessage } from '../../core/request-message';
import { inject as injectAccess } from '@angular/core';
import { WorkspaceAccess } from '../../core/workspace-access';
import {
  Component,
  ElementRef,
  Input,
  inject,
  ChangeDetectorRef,
  OnChanges,
  OnDestroy,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { CommonModule } from '@angular/common';
import { firstValueFrom } from 'rxjs';
import { OurPostsComponent } from './our-posts.component';
import { ApiService } from '../../core/api.service';

@Component({
  selector: 'app-brand-studio',
  standalone: true,
  imports: [RequestStateComponent, FormsModule, CommonModule, OurPostsComponent],
  templateUrl: './brand-studio.component.html',
  styleUrls: [
    './explorer.component.scss',
    './post-recommendations.component.scss',
    './brand-studio.component.scss',
  ],
})
export class BrandStudioComponent implements OnChanges, OnDestroy {
  private guideEdits = editor('the company style guide', () => this.dirty && this.guideContext());
  private surveyEdits = watchEdits('the questionnaire', () => this.form, 'dialog.survey input,dialog.survey textarea');
  private nameEdits = watchEdits('the guide details', () => [this.guideName, this.guideDescription], '.guide-fields input');
  private sourceEdits = watchEdits('source materials', () => [this.paste,this.region,this.keep,this.chosen]);
  private briefEdits = watchEdits('the idea brief', () => [this.topic,this.format,this.platform,this.stage,
    this.count,this.objective,this.customObjective,this.usePerformance,this.support]);
  private completedFormats: Record<string,string> = {};
  private readonly formatEdits = editor('idea conversions', () => {
    const changes = Object.keys(this.targets).filter(id => (this.targets[id] || '') !== (this.completedFormats[id] || ''));
    return changes.length && changes.map(id => [id,this.targets[id]]);
  });
  private posts = viewChild(OurPostsComponent);
  changeTab(tab: string) {
    if (tab === this.tab) return;
    const leave = () => { this.tab = tab; this.cd.markForCheck(); };
    if (!this.posts()?.edits.within(leave)) leave();
  }
  renameGuide() {
    this.manageMode = 'rename';
    this.guideName = this.profile.name;
    this.guideDescription = this.profile.description || '';
    this.nameEdits.saved();
  }
  cancelName() {
    this.nameEdits.leave(() => { this.manageMode = ''; });
  }
  closeSurvey(dialog: HTMLDialogElement) {
    this.surveyEdits.leave(() => dialog.close());
  }
  discardMarkdown() {
    this.guideEdits.intercept(() => { this.markdown = this.original; });
  }
  private readonly requestConfirmation = injectConfirmation();
  readonly workspaceAccess = injectAccess(WorkspaceAccess);
  @Input() contextId!: string;
  @Input() sources: Record<string, any> = {};
  private storage = inject(AccountStorage);
  private api = inject(ApiService);
  private cd = inject(ChangeDetectorRef);
  private element: ElementRef<HTMLElement> = inject(ElementRef);
  private timer?: ReturnType<typeof setTimeout>;
  private epoch = 0;
  manageMode = '';
  guideName = '';
  guideDescription = '';
  usePerformance = false;
  linkedIdea: any;
  researchPosts(ids: string[]) {
    this.act(async () => {
      await this.reload();
      this.chosen = new Set(ids);
      this.showAnalysis = true;
      this.tab = 'Company Style Guide';
      this.message = ids.length
        ? 'Review selected source files before starting analysis.'
        : 'These files already exist. Select the sources to analyse.';
    });
  }
  creating = false;
  compareText = '';
  form: any;
  baseline: any;
  get surveyWarning() {
    const f = this.form;
    if (!f) return '';
    if (!f.name?.trim() || !f.industry?.trim())
      return 'Step 1 · Enter the brand name and industry.';
    if (!f.sections[1]?.trim()) return 'Step 2 · Describe the audience.';
    if (
      [...Object.values(f.tone), f.linkedin, f.instagram].some(
        (n: any) => !Number.isInteger(n) || n < 0 || n > 5,
      )
    )
      return 'Use whole numbers from 0 to 5 for tone and humour.';
    if (f.colors && f.colors.split(',').some((x: string) => !/^#[0-9a-f]{6}$/i.test(x.trim())))
      return 'Step 4 · Use comma-separated #RRGGBB colours.';
    if (!f.pillars.trim()) return 'Step 5 · Add a content pillar.';
    return '';
  }
  sourceLabel(value: any, initial: any) {
    if (!value) return 'Unknown';
    if (value !== initial || !this.version) return 'User-defined';
    return this.version.source_type === 'analysis'
      ? 'AI-suggested'
      : this.version.status === 'approved'
        ? 'Approved'
        : 'From draft';
  }
  changeStep(n: number, box: HTMLDialogElement) {
    this.step = n;
    box.scrollTop = 0;
    box.querySelector<HTMLElement>('h3')?.focus();
  }
  get comparison() {
    const parts = (s: string) => s.split(/(?=^## [0-9]+\.)/m);
    const before = parts(this.compareText),
      after = parts(this.markdown);
    return after
      .map((value, i) => ({ i, value, prior: before[i] }))
      .filter((v) => v.prior !== v.value);
  }
  takeSection(index: number) {
    const parts = this.markdown.split(/(?=^## [0-9]+\.)/m);
    const prior = this.compareText.split(/(?=^## [0-9]+\.)/m);
    if (prior[index]) {
      parts[index] = prior[index];
      this.markdown = parts.join('');
    }
  }
  step = 0;
  autosave = '';
  color = '#334455';
  steps = [
    'Identity',
    'Audience',
    'Voice',
    'Visual style',
    'Content',
    'Platforms',
    'Restrictions',
    'Review',
  ];
  sectionSteps = [0, 1, 2, 3, 3, 3, 3, 3, 3, 3, 4, 5, 5, 5, 5, 6, 6, 6, 6, 6, 4, 7, 7];
  fields = [
    ['name', 'industry'],
    [],
    [],
    ['colors'],
    ['pillars', 'cta', 'core', 'niche', 'local'],
    [],
    ['limits', 'never'],
    [],
  ];
  captions: Record<string, string> = {
    name: 'Company / brand name *',
    industry: 'Industry *',
    colors: 'Colours · #RRGGBB',
    pillars: 'Content pillars *',
    cta: 'Calls to action',
    core: 'Core hashtags',
    niche: 'Niche hashtags',
    local: 'Local hashtags',
    limits: 'Hard limits',
    never: 'Never do',
    formal_casual: 'Formal → casual',
    serious_playful: 'Serious → playful',
    technical_simple: 'Technical → simple',
    bold_modest: 'Bold → modest',
  };
  get activeGuides() {
    return this.brands.filter((b) => !b.archived);
  }
  get surveyKey() {
    return this.storage.key(
      'misa.style.' +
      this.contextId +
      '.' +
      (this.profile?.id || this.guideName) +
      '.' +
      (this.version?.id || 'new')
    );
  }
  guideContext() {
    return [
      this.epoch, this.contextId, this.tab, this.busy, this.manageMode,
      this.profile?.id, this.profile?.version, this.version?.id,
      this.guideName, this.guideDescription, this.markdown, this.original,
    ];
  }

  async startGuide() {
    if (this.dirty && !await this.requestConfirmation('Discard unsaved Markdown?', () => this.guideContext())) return;
    this.guideName = '';
    this.guideDescription = '';
    this.manageMode = 'new';
  }
  async manage(action: string) {
    if (action === 'new') {
      if (!this.guideName.trim()) return;
      this.reset();
      this.profile = null;
      this.creating = true;
      this.tab = 'Company Style Guide';
      this.manageMode = '';
      return;
    }
    if (
      ['delete', 'archive'].includes(action) &&
      !await this.requestConfirmation(
        action === 'delete'
          ? 'Permanently delete this unused guide and its draft files?'
          : 'Archive this guide? Its history will remain available.',
        () => this.guideContext(),
      )
    )
      return;
    this.act(async () => {
      const result = await this.request(this.base + '/manage', {
        action,
        name: this.guideName,
        description: this.guideDescription,
        expected_version: this.profile.version,
        version_id: this.version?.id,
      });
      this.reset();
      this.profile = null;
      await this.reload(result.deleted ? undefined : result.id);
      this.tab = 'Company Style Guide';
    });
  }
  research(dialog: HTMLDialogElement) {
    this.act(async () => {
      this.step = 0;
      this.autosave = '';
      const values = await this.request('/companies/' + this.contextId + '/style-questionnaire', {
        markdown: this.markdown,
      });
      this.baseline = structuredClone(values);
      this.form = values;
      if (!this.form.name) this.form.name = this.company;
      try {
        const saved = this.surveyKey && sessionStorage.getItem(this.surveyKey);
        if (saved) {
          const resume = await this.requestConfirmation('Resume the questionnaire from this browser session?', () => [
            ...this.guideContext(), this.surveyKey, this.form, sessionStorage.getItem(this.surveyKey),
          ]);
          if (resume === null) return;
          if (resume) this.form = JSON.parse(saved);
        }
      } catch {
        this.autosave = 'Session recovery unavailable.';
      }
      this.surveyEdits.saved();
      dialog.showModal();
    });
  }
  remember() {
    try {
      if (!this.surveyKey) { this.autosave = 'Session recovery unavailable.'; return; }
      sessionStorage.setItem(this.surveyKey, JSON.stringify(this.form));
      this.autosave = 'Saved for this browser session.';
    } catch {
      this.autosave = 'Session storage unavailable. Preview before leaving.';
    }
  }
  previewSurvey(dialog: HTMLDialogElement) {
    this.act(async () => {
      const result = await this.request('/companies/' + this.contextId + '/style-questionnaire', {
        markdown: this.markdown,
        values: this.form,
      });
      this.compareText = this.markdown;
      this.markdown = result.markdown;
      this.surveyEdits.saved();
      dialog.close();
      this.message = 'Review the proposed Markdown, then save a draft.';
    });
  }
  async compareGuide(id: string) {
    this.act(async () => {
      this.compareText = (await this.request(this.base + '/versions/' + id)).markdown;
    });
  }
  restoreGuide() {
    this.act(async () => {
      await this.request(this.base + '/versions', {
        expected_version: this.profile.version,
        markdown: this.markdown,
      });
      await this.reload();
    });
  }
  brands: any[] = [];
  profile: any;
  version: any;
  media: any[] = [];
  jobs: any[] = [];
  sets: any[] = [];
  moreSets = false;
  @Input() company = '';
  @Input() initialTopic = '';
  showAnalysis = false;
  tab = 'Company Style Guide';
  markdown = '';
  original = '';
  error = '';
  message = '';
  busy = false;
  activity = '';
  platform = 'linkedin';
  topic = '';
  count = 1;
  stage = 'concept';
  format = 'static';
  objective = 'Brand awareness';
  customObjective = '';
  objectives = [
    'Brand awareness',
    'Lead generation',
    'Engagement',
    'Product promotion',
    'Service promotion',
    'Educational content',
    'Website traffic',
    'Thought leadership',
    'Customer trust',
    'Recruitment',
    'Custom',
  ];
  formats: Record<string, string[]> = {
    linkedin: ['static', 'document_carousel', 'video', 'text', 'poll', 'case_snippet', 'mixed'],
    instagram: ['static', 'carousel', 'reel', 'story', 'mixed'],
  };
  formatNames: Record<string, string> = {
    static: 'Photo',
    carousel: 'Carousel',
    document_carousel: 'Document carousel',
    reel: 'Reel',
    video: 'Video',
    story: 'Story',
    text: 'Text post',
    poll: 'Poll',
    case_snippet: 'Case snippet',
    mixed: 'Mixed',
  };
  formatHint: Record<string, string> = {
    static: 'Single image',
    carousel: 'Swipe through slides',
    document_carousel: 'PDF slides',
    reel: 'Short video',
    video: 'Scene by scene',
    story: 'Story frames',
    text: 'Written insight',
    poll: 'Question and options',
    case_snippet: 'Problem and lesson',
    mixed: 'Choose for me',
  };
  comparing: any;
  targets: Record<string, string> = {};
  private pending?: { key: string; id: string };
  get refined() {
    return this.profile?.refinement_enabled !== false;
  }
  get goal() {
    return this.objective === 'Custom' ? this.customObjective.trim() : this.objective;
  }
  platformChanged(platform: string) {
    this.platform = platform;
    if (!this.formats[platform].includes(this.format)) this.format = 'static';
  }
  get actionLabel() {
    const site = this.platform === 'linkedin' ? 'LinkedIn' : 'Instagram';
    if (!this.refined) return 'Generate ' + site + ' ideas';
    const noun = this.stage === 'concept' ? 'concept' : 'draft';
    return (
      'Generate ' +
      site +
      ' · ' +
      this.count +
      ' ' +
      this.formatNames[this.format].toLowerCase() +
      ' ' +
      noun +
      (this.count > 1 ? 's' : '')
    );
  }
  paste = '';
  region = '';
  keep = false;
  inventory: any;
  chosen = new Set<string>();
  support = new Set<string>();
  get root() {
    return '/companies/' + this.contextId + '/brand-profiles';
  }
  get base() {
    return '/brand-profiles/' + this.profile.id;
  }
  get dirty() {
    return this.markdown !== this.original;
  }
  get approved() {
    if (this.profile?.archived) return undefined;
    return this.profile?.versions?.find((v: any) => v.id === this.profile.approved);
  }
  get active() {
    return this.jobs.some((j) => ['QUEUED', 'RUNNING'].includes(j.status));
  }
  ngOnChanges(changes: any) {
    if (changes.initialTopic) this.topic = this.initialTopic;
    if (changes.contextId) {
      this.epoch++;
      clearTimeout(this.timer);
      this.busy = false;
      this.profile = null;
      this.brands = [];

      this.tab = 'Company Style Guide';
      this.guideName = this.guideDescription = '';
      this.reset();
      this.loadInitial();
    }
  }
  loadFailed = false;
  private loadingInitial = false;
  loadInitial() {
    if (this.busy) return;
    this.loadingInitial = true;
    this.act(async () => {
      await this.reload();
      if (this.approved) this.tab = 'Generate ideas';
    }, 'Loading company style…');
  }
  ngOnDestroy() {
    this.epoch++;
    clearTimeout(this.timer);
  }
  reset() {
    this.nameEdits.saved();
    this.surveyEdits.saved();
    this.sourceEdits.saved();
    this.briefEdits.saved();
    clearTimeout(this.timer);
    this.usePerformance = false;
    this.linkedIdea = null;
    this.form = null;
    this.creating = false;
    this.manageMode = this.compareText = '';
    this.moreSets = false;
    this.element.nativeElement.querySelector<HTMLDialogElement>('dialog[open]')?.close();
    this.markdown = this.original = this.paste = this.region = this.topic = '';
    this.inventory = this.version = null;
    this.media = [];
    this.jobs = [];
    this.sets = [];
    this.comparing = undefined;
    this.completedFormats = {};
    this.targets = {};
    this.stage = 'concept';
    this.format = 'static';
    this.count = 1;
    this.objective = 'Brand awareness';
    this.customObjective = '';
    this.pending = undefined;
    this.chosen.clear();
    this.support.clear();
    this.keep = false;
    this.showAnalysis = false;
    this.topic = this.initialTopic;
  }
  // Ignore responses from a company the user has already left.
  async request(path: string, body?: any, method = body === undefined ? 'GET' : 'POST') {
    const epoch = this.epoch;
    const value = await firstValueFrom(this.api.request(method, path, body));
    if (epoch !== this.epoch) throw Error('Context changed');
    return value;
  }
  async act(fn: () => Promise<any>, activity = 'Updating workspace…') {
    if (this.busy) return;
    const epoch = this.epoch;
    this.activity = activity;
    this.busy = true;
    this.loadFailed = false;
    this.error = this.message = '';
    try {
      await fn();
    } catch (e: any) {
      if (epoch === this.epoch)
        this.error = requestMessage(e, 'Request failed. Check the input and reload saved work.');
    } finally {
      if (epoch === this.epoch) {
        this.loadFailed = this.loadingInitial && !!this.error;
        this.loadingInitial = false;
        this.busy = false;
        this.cd.markForCheck();
      }
    }
  }
  async reload(id = this.profile?.id) {
    this.brands = await this.request(this.root);
    if (!this.brands.length) {
      this.profile = null;
      return;
    }
    this.profile = await this.request(
      '/brand-profiles/' + (id || this.activeGuides[0]?.id || this.brands[0].id),
    );
    [this.media, this.jobs, this.sets] = await Promise.all(
      ['/sources', '/analysis', '/idea-sets'].map((s) => this.request(this.base + s)),
    );
    this.moreSets = this.sets.length === 20;
    if (!this.dirty) await this.open(this.profile.versions[0]?.id);
    this.poll();
  }
  // Poll job history without overwriting a reviewer's unsaved Markdown.
  poll() {
    clearTimeout(this.timer);
    if (this.active)
      this.timer = setTimeout(() => {
        if (this.busy) {
          this.poll();
          return;
        }
        this.act(async () => {
          this.jobs = await this.request(this.base + '/analysis');
          if (this.active) this.poll();
          else await this.reload();
        });
      }, 3000);
  }
  async open(id: string) {
    this.compareText = '';
    this.version = id ? await this.request(this.base + '/versions/' + id) : null;
    this.markdown = this.original = this.version?.markdown || '';
  }
  versionNumber(id: string) {
    return this.profile.versions.find((v: any) => v.id === id)?.version_number;
  }
  reuse(run: any) {
    this.topic = run.topic;
    this.platform = run.platform;
    this.count = run.requested_count || run.ideas.length || 1;
    this.stage = run.brief?.stage || 'draft';
    this.format = run.brief?.format || 'mixed';
    const goal = run.brief?.objective || 'Brand awareness';
    this.objective = this.objectives.includes(goal) ? goal : 'Custom';
    this.customObjective = this.objective === 'Custom' ? goal : '';
    this.support = new Set<string>(
      (run.brief?.sources || []).filter((key: string) => !!this.sources[key]),
    );
    this.usePerformance = !!run.brief?.use_performance;
    this.tab = 'Generate ideas';
    this.message = 'Review supporting evidence before generating again.';
  }
  refresh() {
    this.act(() => this.reload());
  }
  async choose(id: string) {
    if (this.dirty && !await this.requestConfirmation('Discard unsaved Markdown and change style?', () => [
      ...this.guideContext(), this.brands.find(brand => brand.id === id),
    ])) return;
    if (!this.dirty) {
      const prompt = this.guideEdits.subtree(() => this.guideContext());
      if (prompt && !await prompt) return;
    }
    const current = this.tab;
    this.act(async () => {
      this.reset();
      this.profile = null;
      await this.reload(id);
      this.tab = this.profile?.archived ? 'Company Style Guide' : current;
    });
  }
  // Create the company's guide only after an explicit save or source upload.
  private async ensureGuide() {
    if (this.profile) return;
    const profiles = await this.request(this.root);
    if (profiles.length && !this.creating) {
      this.error = 'A guide was added in another session. Reload before continuing.';
      return;
    }
    this.profile = await this.request(this.root, {
      name: this.creating ? this.guideName.trim() : this.company,
      ...(this.creating ? { description: this.guideDescription } : {}),
    });
    this.creating = false;
    this.profile.versions = [];
  }
  command(path: string, method = 'POST') {
    this.act(
      async () => {
        await this.request(path, {}, method);
        await this.reload();
        if (path.endsWith('/approve')) this.tab = 'Generate ideas';
      },
      path.endsWith('/approve') ? 'Approving style guide…' : 'Updating saved work…',
    );
  }
  view(id: string) {
    this.act(() => this.open(id));
  }
  save() {
    const surveyKey = this.surveyKey;
    this.act(async () => {
      await this.ensureGuide();
      if (!this.profile) return;
      const submitted = this.markdown;
      await this.request(this.base + '/versions', {
        expected_version: this.profile.version,
        markdown: this.markdown,
      });
      this.original = submitted;
      try {
        if (this.surveyKey) sessionStorage.removeItem(this.surveyKey);
        if (surveyKey) sessionStorage.removeItem(surveyKey);
      } catch {}
      await this.reload();
      this.message = 'Draft saved.';
    }, 'Saving draft…');
  }
  importFile(el: HTMLInputElement) {
    this.act(async () => {
      const f = el.files?.[0];
      if (!f) return;
      el.value = '';
      if (f.size > 800000 || !f.name.toLowerCase().endsWith('.md')) {
        this.error = 'Choose a company style guide .md file under 800 KB.';
        return;
      }
      const epoch = this.epoch;
      const text = await f.text();
      if (epoch !== this.epoch) return;
      this.markdown = text;
      el.value = '';
      this.message = 'Review the imported text and save a draft.';
    }, 'Reading Markdown…');
  }
  upload(el: HTMLInputElement) {
    this.act(async () => {
      if (!this.paste.trim() && !el.files?.length) {
        this.error = 'Choose a file or paste text first.';
        return;
      }
      await this.ensureGuide();
      if (!this.profile) return;
      const form = new FormData();
      for (const f of Array.from(el.files || [])) form.append('files', f);
      form.append('region', this.region);
      const data = this.paste.trim() ? { text: this.paste } : form;
      const result = await this.request(
        this.base + '/sources' + (data === form ? '' : '/text'),
        data,
      );
      result.source_ids.forEach((id: string) => this.chosen.add(id));
      if (data === form) el.value = '';
      else this.paste = '';
      this.sourceEdits.saved();
      await this.reload();
    }, 'Saving source material…');
  }
  toggle(set: Set<string>, id: string) {
    if (set.has(id)) set.delete(id);
    else set.add(id);
  }
  analyze() {
    this.act(async () => {
      const analysis = await this.request(this.base + '/analysis', {
        reuse: true,
        source_ids: [...this.chosen],
        keep_frames: this.keep,
        request_id: crypto.randomUUID(),
      });
      if (analysis.cached_version) {
        await this.open(analysis.cached_version);
        this.tab = 'Company Style Guide';
        this.message = 'Reopened the analysis of these same sources. No new AI call.';
        return;
      }
      this.tab = 'Analysis history';
      await this.reload();
    }, 'Starting analysis…');
  }
  evidence(id: string) {
    this.act(
      async () => (this.inventory = await this.request('/brand-analysis/' + id + '/evidence')),
    );
  }
  generate() {
    if (this.refined && !this.goal) {
      this.error = 'Enter a marketing objective.';
      return Promise.resolve();
    }
    return this.submitIdea({
      profile_version_id: this.profile.approved,
      platform: this.platform,
      topic: this.topic.trim(),
      ...(this.usePerformance ? { use_performance: true } : {}),
      count: this.count,
      supporting_source_ids: [...this.support],
      ...(this.refined ? { stage: this.stage, format: this.format, objective: this.goal } : {}),
    });
  }
  revise(run: any, i: any, action: string, section?: string, beat?: number) {
    if (run.profile_version_id !== this.profile.approved) {
      this.error = 'The guide has changed. Use brief again to create a new idea.';
      return Promise.resolve();
    }
    return this.submitIdea({
      ...(run.brief?.use_performance ? { use_performance: true } : {}),
      profile_version_id: run.profile_version_id,
      platform: run.platform,
      topic: run.topic,
      count: 1,
      supporting_source_ids: run.brief?.sources || [],
      objective: run.brief?.objective || '',
      format: action === 'convert' ? this.targets[i.id] : i.format,
      stage: action === 'expand' ? 'draft' : run.brief?.stage || 'draft',
      parent_id: i.id,
      action,
      section,
      beat,
    });
  }
  olderIdeas() {
    return this.act(async () => {
      const next = await this.request(this.base + '/idea-sets?offset=' + this.sets.length);
      this.moreSets = next.length === 20;
      const seen = new Set(this.sets.map((x) => x.idea_set_id));
      this.sets.push(...next.filter((x: any) => !seen.has(x.idea_set_id)));
    });
  }
  private submitIdea(body: any) {
    return this.act(
      async () => {
        const key = JSON.stringify(body);
        const epoch = this.epoch;
        const profileKey = 'misa.brand.pending.' + this.profile.id;
        const ownerKey = this.storage.key(profileKey);
        let storageKey = '';
        if (!ownerKey) {
          this.error = 'Reload your account before generating ideas.';
          return;
        }
        let request_id = this.pending?.key === key ? this.pending.id : crypto.randomUUID();
        try {
          const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(key));
          if (epoch !== this.epoch) return;
          const fingerprint = Array.from(new Uint8Array(digest)).join('-');
          if (ownerKey !== this.storage.key(profileKey)) return;
          // A second brief must not replace an unresolved request for the first.
          storageKey = profileKey + '/' + fingerprint;
          const saved = JSON.parse(this.storage.recoverPending(storageKey, value => {
            const old = JSON.parse(value);
            return typeof old?.id === 'string' && old.fingerprint === fingerprint;
          }, profileKey) || 'null');
          if (saved?.fingerprint === fingerprint && typeof saved.id === 'string')
            request_id = saved.id;
          this.storage.write(storageKey, JSON.stringify({ fingerprint, id: request_id }));
        } catch {
          /* In-memory recovery still works with storage disabled. */
        }
        if (epoch !== this.epoch || ownerKey !== this.storage.key(profileKey)) return;
        const clear = () => {
          this.pending = undefined;
          try {
            if (storageKey && ownerKey === this.storage.key(profileKey) &&
                JSON.parse(this.storage.read(storageKey) || 'null')?.id === request_id)
              this.storage.write(storageKey, null);
          } catch {}
        };

        this.pending = { key, id: request_id };
        let run: any;
        try {
          run = await this.request(this.base + '/idea-sets', { ...body, request_id });
        } catch (e: any) {
          if (e.status >= 400 && e.status < 500 && ![401, 408, 409].includes(e.status)) clear();
          throw e;
        }

        this.comparing = undefined;
        if (!body.parent_id) this.briefEdits.saved();
        if (body.action === 'convert') this.completedFormats[body.parent_id] = body.format;
        if (run?.idea_set_id) {
          this.sets = [run, ...this.sets.filter((old) => old.idea_set_id !== run.idea_set_id)];
        } else {
          this.sets = await this.request(this.base + '/idea-sets');
        }
        this.moreSets = this.sets.length >= 20;
        if (run?.status !== 'RUNNING') clear();
        this.tab = 'Saved ideas';
        requestAnimationFrame(() => {
          if (this.epoch === epoch && this.tab === 'Saved ideas') {
            const heading = this.element.nativeElement.querySelector<HTMLElement>('.saved-heading');
            heading?.focus({ preventScroll: true });
            heading?.scrollIntoView?.({ block: 'center' });
          }
        });
        if (run?.status === 'RUNNING')
          this.message = 'This request is still running. Refresh saved ideas to check it.';
        else if (run?.status === 'FAILED')
          this.error = 'Generation failed. Review the brief before retrying.';
        else this.message = 'Saved. Review the result before using it.';
      },
      body.action === 'section'
        ? 'Updating the selected section…'
        : 'Creating and checking your recommendation…',
    );
  }
  compare(run: any, i: any) {
    if (this.comparing?.id === i.id) {
      this.comparing = undefined;
      return;
    }
    this.act(async () => {
      const original =
        this.sets.find((s) => s.idea_set_id === run.brief.parent_set) ||
        (await this.request('/brand-idea-sets/' + run.brief.parent_set));
      const item = original.ideas.find((x: any) => x.id === run.brief.parent);
      if (!item) {
        this.error = 'The earlier version is unavailable.';
        return;
      }
      this.comparing = { id: i.id, run: original, item };
    });
  }
  retryScore(i: any) {
    this.act(async () => {
      i.quality = await this.request('/brand-ideas/' + i.id + '/score', {});
      if (i.quality.score == null)
        this.message = 'Score still unavailable. Your saved content is unchanged.';
    }, 'Checking quality without rewriting the idea…');
  }
  feedback(i: any, verdict: string) {
    this.act(async () => {
      await this.request('/brand-ideas/' + i.id + '/feedback', { verdict });
      i.feedback = verdict;
    });
  }
  copy(i: any, field: string) {
    this.act(async () => {
      const result = await this.request('/brand-ideas/' + i.id + '/copy', { approve: true });
      i.approved_at = true;
      const value = field === 'caption' ? i.caption : result[field];
      await navigator.clipboard.writeText(
        typeof value === 'string' ? value : JSON.stringify(value, null, 2),
      );
      this.message = 'Approved and copied.';
    });
  }
  download(value: any, name: string) {
    const a = document.createElement('a');
    a.download = name;
    a.href = URL.createObjectURL(
      new Blob([typeof value === 'string' ? value : JSON.stringify(value, null, 2)], {
        type: 'text/plain;charset=utf-8',
      }),
    );
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }
  exportSet(id: string, fmt: string) {
    this.act(async () =>
      this.download(
        await this.request('/brand-idea-sets/' + id + '/export?format=' + fmt),
        'ideas.' + fmt,
      ),
    );
  }
}
