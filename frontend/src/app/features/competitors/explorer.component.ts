import { editor, watchEdits } from '../../core/unsaved';
import { RequestStateComponent } from '../../shared/request-state.component';
import { requestMessage } from '../../core/request-message';
import { inject as injectAccess } from '@angular/core';
import { WorkspaceAccess } from '../../core/workspace-access';
import { ChangeDetectorRef, Component, inject, DestroyRef, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { FormsModule } from '@angular/forms';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { PostRecommendationsComponent } from './post-recommendations.component';
import { ApiService } from '../../core/api.service';

interface Page {
  url: string; label: string; parents: string[]; depth: number; zone: string;
  monitor?: {days:number; next:number; last_success?:number; retries?:number}; category: string; status: string; error: string; versions: any[];
}

@Component({
  standalone: true, imports: [RequestStateComponent, CommonModule, FormsModule, RouterLink, PostRecommendationsComponent],
  templateUrl: './explorer.component.html', styleUrl: './explorer.component.scss'
})
export class ExplorerComponent implements OnInit {
  private readonly nestedEdits = watchEdits('website recommendations', () => this.selected, 'input[type=checkbox]');
  private readonly websiteEdits = watchEdits('the starting URL', () => this.startUrl, 'input');
  private readonly crawlEdits = watchEdits('the crawl request', () => [this.manual,this.direct], 'input');
  private readonly analysisEdits = watchEdits('website analysis', () => [this.goal,this.comparing], 'input');
  private readonly posts = editor('website recommendations', () => false);
  readonly workspaceAccess = injectAccess(WorkspaceAccess);
  private api = inject(ApiService);
  private cdr = inject(ChangeDetectorRef);
  private destroy = inject(DestroyRef);
  id = inject(ActivatedRoute).snapshot.paramMap.get('id')!;
  own = !!inject(ActivatedRoute).snapshot.data?.['ownCompany'];
  rivals: {id:string; name:string}[] = [];
  comparing = new Set<string>();
  private base = (this.own ? '/company-contexts/' : '/competitors/') + this.id + '/website-intelligence';
  private timer?: ReturnType<typeof setTimeout>;
  state: any;
  pages: Page[] = [];
  selected = new Set<string>();
  collapsed = new Set<string>();
  skipped = new Set<string>();
  modes = ['Explorer','Collected data','AI insights','Research gaps',...(this.own ? ['Compare','Post Recommendations'] : []),'History'];
  private initialTab = inject(ActivatedRoute).snapshot.queryParamMap?.get('tab');
  tab = this.own && this.initialTab === 'posts' ? 'Post Recommendations' : 'Explorer';
  tree = true;
  startUrl = '';
  manual = '';
  search = '';
  category = '';
  status = '';
  depth = '';
  order = '';
  showChanges = false;
  error = '';
  notice = '';
  busy = false;
  direct = false;
  goal = this.own
    ? 'Explain our offerings, customers, differentiators and how clearly we communicate our value.'
    : 'Identify competitor products, pricing, buyers, positioning and acquisition tactics.';
  preview?: Page;
  version = '';
  content = '';
  recommended = new Map<string,string>();

  ngOnInit() {
    this.destroy.onDestroy(() => clearTimeout(this.timer));
    this.load();
  }

  load() {
    clearTimeout(this.timer);
    this.api.request('GET', this.base).pipe(takeUntilDestroyed(this.destroy)).subscribe({
      next: state => {
        this.state = state;
        this.pages = state.pages;
        if (this.preview) this.preview = this.pages.find(p => p.url === this.preview?.url);
        this.startUrl ||= this.normalize(state.website || '');
        this.recommended.clear();
        const ranking = state.reports.find((r:any) => r.mode === 'recommend');
        for (const item of ranking?.items || []) this.recommended.set(item.url,item.reason);
        if (state.active) this.timer = setTimeout(() => this.load(), 1800);
        this.cdr.markForCheck();
      }, error: e => this.fail(e)
    });
  }

  normalize(value:string) {
    try {
      const u = new URL(value);
      u.hash = '';
      for (const key of Array.from(u.searchParams.keys())) {
        if (/^(utm_|fbclid$|gclid$)/i.test(key)) u.searchParams.delete(key);
      }
      return u.href;
    } catch { return value; }
  }

  homepage() { this.websiteEdits.begin(); this.startUrl = new URL('/', this.state.website).href; }
  get selection() { return [...this.selected]; }
  get rivalIds() { return [...this.comparing]; }
  get collected() { return this.pages.filter(p => p.versions.length); }
  get categories() { return Array.from(new Set(this.pages.map(p => p.category))); }
  get failed() { return this.pages.filter(p => p.status === 'Failed').length; }
  get visible(): Page[] {
    const pages = this.pages.filter(p => (this.tab !== 'Collected data' || p.versions.length)
      && (!this.showChanges || p.versions[0]?.delta)
      && (!this.category || p.category === this.category)
      && (!this.depth || p.depth === +this.depth)
      && (this.status === 'Skipped' ? this.skipped.has(p.url) :
        !this.skipped.has(p.url) && (!this.status || p.status === this.status))
      && (p.label + ' ' + p.url).toLowerCase().includes(this.search.toLowerCase()));
    if (this.order === 'priority') {
      pages.sort((a,b) => Number(this.recommended.has(b.url)) - Number(this.recommended.has(a.url)));
    } else if (this.order === 'name') {
      pages.sort((a,b) => a.label.localeCompare(b.label));
    } else if (this.order === 'recent') {
      pages.sort((a,b) => (b.versions[0]?.at || 0) - (a.versions[0]?.at || 0));
    }
    if (!this.tree || this.tab !== 'Explorer') return pages;
    const byUrl = new Map(pages.map(p => [p.url,p]));
    const groups = new Map<string,Page[]>();
    for (const p of pages) {
      const parent = p.parents.find(url => (byUrl.get(url)?.depth ?? 5) < p.depth) || '';
      if (!groups.has(parent)) groups.set(parent,[]);
      groups.get(parent)!.push(p);
    }
    const walk = (url:string):Page[] => (groups.get(url) || []).flatMap(p =>
      this.collapsed.has(p.url) ? [p] : [p,...walk(p.url)]);
    return walk('');
  }

  toggle(set:Set<string>,url:string) { if (!set.delete(url)) set.add(url); }
  pick(recommended=false) {
    this.nestedEdits.begin();
    this.selected.clear();
    for (const p of this.visible) {
      if (this.tab === 'Explorer' && p.versions.length) continue;
      if (!recommended || this.recommended.has(p.url)) this.selected.add(p.url);
      if (this.selected.size === (this.tab === 'Explorer' ? 10 : 100)) break;
    }
  }
  switchTab(tab:string) {
    if (this.tab === 'Post Recommendations' && tab !== this.tab &&
        this.posts.within(() => this.setTab(tab))) return;
    this.nestedEdits.leave(() => this.setTab(tab));
  }
  private setTab(tab:string) {
    this.tab = tab;
    if (tab === 'Compare') {
      this.api.request('GET',this.base+'/comparison-options').pipe(takeUntilDestroyed(this.destroy)).subscribe({
        next: rows => { this.rivals = rows; this.cdr.markForCheck(); }, error: e => this.fail(e)
      });
    }
    this.showChanges = false;
    this.selected.clear();
    this.search = this.category = this.status = this.depth = '';
    this.preview = undefined;
  }

  fail(e:any) {
    this.busy = false;
    this.error = requestMessage(e, 'Request failed. Check the connection and try again.');
    this.cdr.markForCheck();
  }

  post(path:string, body:any, message:string) {
    if (this.busy) return;
    this.busy = true;
    this.error = this.notice = '';
    this.api.request('POST',this.base + path,body).pipe(takeUntilDestroyed(this.destroy)).subscribe({
      next: () => {
        this.busy = false;
        this.notice = message;
        if (body.mode === 'recommend') this.order = 'priority';
        this.selected.clear();
        this.nestedEdits.saved();
        this.manual = '';
        if (path === '/batches') this.crawlEdits.saved();
        if (path === '/research' || path === '/compare') this.analysisEdits.saved();
        if ((body.mode && body.mode !== 'recommend') || path === '/compare') this.switchTab('AI insights');
        this.load();
      }, error: e => this.fail(e)
    });
  }

  crawl(urls = [...this.selected], refresh=false) {
    this.post('/batches',{urls: urls.map(u => this.normalize(u)),approve:true,refresh,safe_http:this.direct},
      'Batch approved. Follow individual pages in History.');
  }

  research(recommend=false) {
    const urls = recommend ? this.visible.filter(p => !p.versions.length).slice(0,100).map(p=>p.url)
      : [...this.selected];
    if (!urls.length) { this.error = 'No eligible pages in this view.'; return; }
    this.post('/research',{mode:recommend?'recommend':'analyze',goal:this.goal,urls},
      recommend?'Recommendations saved. Review the highlighted pages.':'Analysis saved.');
  }

  open(p:Page, version=p.versions[0]?.id) {
    this.preview = p;
    requestAnimationFrame(() => document.getElementById('page-preview')?.scrollIntoView({block:'nearest'}));
    this.version = version;
    this.content = '';
    if (!version) return;
    this.api.request('GET',this.base+'/versions/'+version).pipe(takeUntilDestroyed(this.destroy)).subscribe({
      next:r => { if (version === this.version) this.content = r.content; this.cdr.markForCheck(); },
      error:e => this.fail(e)
    });
  }

  schedule(page:Page, days:string) {
    this.post('/schedule',{url:page.url,days:Number(days)},+days?'Monitoring scheduled.':'Monitoring stopped.');
  }

  analyzeGaps() {
    const urls = this.pages.filter(p => !p.versions.length && !this.skipped.has(p.url)).slice(0,100).map(p => p.url);
    if (!urls.length) { this.error = 'No uncollected links available. Explore more pages first.'; return; }
    this.post('/research',{mode:'gaps',urls,goal:this.goal},'Review suggested pages before collecting them.');
  }

  inspectLink(url:string) {
    this.switchTab('Explorer');
    this.search = url;
    this.skipped.delete(url);
  }

  canSave(item:any) {
    return (['mission','vision','background','market_positioning','differentiators','business_description'].includes(item.field)
      && !this.state.profile?.[item.field]) ||
      (!this.own && ['pricing','target_audience','marketing','customer_proof','social_media'].includes(item.field)) ||
      (['product','service'].includes(item.field) && !!item.name);
  }

  saveWebsite() {
    if (this.own) {
      try {
        const url = new URL(this.startUrl);
        if (!['https:', 'http:'].includes(url.protocol) || url.username || url.password) throw new Error();
      } catch { this.error = 'Enter a complete public website URL including https://'; return; }
      this.api.request('PATCH','/company-contexts/'+this.id,{website:this.normalize(this.startUrl),version:this.state.version})
        .pipe(takeUntilDestroyed(this.destroy)).subscribe({
          next:()=>{this.websiteEdits.saved();this.startUrl='';this.load();},error:e=>this.fail(e)
        });
      return;
    }
    this.api.updateCompetitor(this.id,{website:this.startUrl}).subscribe({
      next:()=>{this.websiteEdits.saved();this.startUrl='';this.load();},error:e=>this.fail(e)
    });
  }
}
