import { ThemePickerComponent, Aesthetic } from './shared/theme-picker.component';
import { Unsaved, editor, snapshot } from './core/unsaved';
import { AccountStorage } from './core/account-storage';
import { CommandPaletteComponent } from './shared/command-palette.component';
import { RequestStateComponent } from './shared/request-state.component';
import { requestMessage } from './core/request-message';
import { WorkspaceAccess } from './core/workspace-access';
import { DialogDirective } from './shared/dialog.directive';
import { AfterViewChecked, ChangeDetectorRef, Component, ElementRef, HostListener, inject, ViewChild } from '@angular/core';
import { CommonModule } from '@angular/common';
import { HttpClient, HttpHeaders } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { NavigationEnd, Router, RouterOutlet } from '@angular/router';
import type * as L from 'leaflet';
import { EMPTY, catchError, defer, filter, of, retry, throwError, timer } from 'rxjs';
import { ThemeMode } from './core/api.service';

type Row = any;
function readNavCollapsed() {
  try { return localStorage.getItem('misa.device.nav') === '1'; } catch { return false; }
}

@Component({
  selector: 'app-root', standalone: true, imports: [ThemePickerComponent, CommandPaletteComponent, RequestStateComponent, DialogDirective, CommonModule, FormsModule, RouterOutlet],
  templateUrl: './app.html', styleUrls: ['./app.scss', './company-contexts.scss']
})
export class App implements AfterViewChecked {
  private http = inject(HttpClient);
  private changeDetector = inject(ChangeDetectorRef);
  private router = inject(Router, { optional: true });
  @ViewChild('mapHost') mapHost?: ElementRef<HTMLDivElement>;
  private map?: L.Map;
  private mapModuleLoading = false;
  api = (globalThis as any).__MISA_API_URL__ || 'http://localhost:8000/api/v1';
  get apiOrigin(){ return new URL(this.api).origin; }
  token = sessionStorage.getItem('misa_token') || '';
  loginId = ''; password = ''; error = ''; notice = ''; busy = false;
  private readonly edits = inject(Unsaved);
  private formBase = '';
  private formSnapshot() {
    // ngModel writes an empty string or null when a previously absent field is cleared.
    return snapshot(Object.entries(this.formData).filter(([, v]) => v != null && v !== ''));
  }
  private formEdits = editor('company details', () =>
    this.formKind && this.formSnapshot() !== this.formBase &&
      [this.selected?.id, this.formKind, this.formRecordId, this.formData]);
  private decisionEdits = editor('the reader decision', () =>
    this.reviewItem && this.replaceExisting && [this.reviewItem.id, this.reviewDecision]);
  private bulkEdits = editor('the reader review', () =>
    this.bulkOpen && this.bulkItems.some(s => s.replace_existing || s.decision !== (s.conflict ? 'REJECT' : 'ACCEPT'))
      && this.bulkItems.map(s => [s.id, s.decision, s.replace_existing]));
  private signInEdits = editor('sign-in details', () => !this.token &&
    (this.setupToken ? !!(this.setupPassword || this.confirmPassword) : !!(this.loginId || this.password)));
  dismissForm() { if (!this.formEdits.intercept(() => this.closeForm())) this.closeForm(); }
  dismissDecision() { if (!this.decisionEdits.intercept(() => this.reviewItem = null)) this.reviewItem = null; }
  dismissBulk() { if (!this.bulkEdits.intercept(() => this.bulkOpen = false)) this.bulkOpen = false; }
  dismissSetup() { if (!this.signInEdits.intercept(() => this.clearSetup())) this.clearSetup(); }
  private information = editor('Company Information', () => {
    if (!this.editing || !this.selected) return false;
    const fields = (r: Row) => [r.name,r.website,r.industry,r.description,...this.profileFields.map(k => r.profile?.[k])].map(v=>v??'');
    const next = fields(this.edit);
    return snapshot(next) !== snapshot(fields(this.selected)) && [this.selected.id, next];
  });
  private growth = editor('Growth Profile', () => this.selected && this.growthEditing &&
    snapshot(this.growthDraft) !== snapshot(this.growthToDraft(this.selected.profile?.growth)) &&
    [this.selected.id, this.growthDraft]);

  requestCancelInfo() {
    if (!this.information.intercept(() => this.cancelInformation())) this.cancelInformation();
  }
  requestCancelGrowth() {
    if (!this.growth.intercept(() => this.cancelGrowth())) this.cancelGrowth();
  }
  private leaveCompany(action: () => void) {
    const proceed = () => {
      if (this.selected && this.editing) this.cancelInformation();
      if (this.growthEditing) this.cancelGrowth();
      action();
      this.changeDetector.markForCheck();
    };
    if (!this.edits.intercept(proceed)) proceed();
  }
  allCompanies() {
    this.leaveCompany(() => { this.tabTo('Overview'); this.selected = null; });
  }
  changeSection(tab: string, picker?: HTMLSelectElement) {
    if (picker) picker.value = this.tab;
    if (tab !== this.tab) this.leaveCompany(() => {
      this.tabTo(tab);
      if (picker) picker.value = tab;
    });
  }
  private readonly storage = inject(AccountStorage);
  awaitingProfile = false;
  profileFailed = false;
  private permissionVersion = 0;
  private preferredPage = '';
  theme: ThemeMode = 'light';
  activeSection: 'contexts' | 'geo' | 'posts' | 'opportunities' | 'discovery' | 'competitors' | 'chat' | 'research' | 'agents' | 'reports' | 'files' | 'admin' | 'notifications' | 'profile' = 'contexts';
  currentRole = '';
  readonly workspaceAccess = inject(WorkspaceAccess);
  @HostListener('window:focus')
  refreshPermissions() {
    if (!this.token || this.awaitingProfile || !this.workspaceAccess.ready) return;
    const version = ++this.permissionVersion;
    this.workspaceRead('/accounts/security-permissions').subscribe({
      next: result => {
        if (version !== this.permissionVersion || !Array.isArray(result.capabilities)) return;
        this.applyPermissions(result.capabilities, version, false);
      },
      error: () => { /* Keep the last verified permissions on a failed refresh. */ }
    });
  }
  contextActions = new Set<string>();
  canContext(action: string) {
    return this.contextActions.has(action);
  }
  notificationOpen = false;
  accountOpen = false;

  closeAccountOnLeave(event: FocusEvent) {
    if (!(event.currentTarget as HTMLElement).contains(event.relatedTarget as Node | null)) {
      this.accountOpen = false;
    }
  }
  notifications: Row[] = [];
  unreadNotifications = 0;
  mobileNavOpen = false;
  @ViewChild('navToggle') private navToggle?: ElementRef<HTMLButtonElement>;
  @ViewChild('closeDrawer') private closeDrawer?: ElementRef<HTMLButtonElement>;
  @ViewChild('sidebar') private sidebar?: ElementRef<HTMLElement>;

  paletteOpen = false;

  @HostListener('document:keydown', ['$event'])
  jumpShortcut(event: KeyboardEvent) {
    if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== 'k' || !this.sidebar) return;
    event.preventDefault();
    if (!event.repeat) this.openPalette();
  }

  openPalette() {
    if (this.paletteOpen || document.querySelector('dialog[open], [role="dialog"]:not([hidden])')) return;
    this.accountOpen = this.notificationOpen = false;
    if (this.mobileNavOpen) this.closeNavigation();
    this.paletteOpen = true;
  }

  openNavigation() {
    this.accountOpen = this.notificationOpen = false;
    this.mobileNavOpen = true;
    this.changeDetector.detectChanges();
    if (this.sidebar) this.sidebar.nativeElement.scrollTop = 0;
    this.closeDrawer?.nativeElement.focus();
  }

  closeNavigation() {
    if (!this.mobileNavOpen) return;
    this.mobileNavOpen = false;
    this.changeDetector.detectChanges();
    this.navToggle?.nativeElement.focus({ preventScroll: true });
  }

  @HostListener('window:resize')
  onViewportResize() {
    if (this.mobileNavOpen && !this.navToggle?.nativeElement.offsetWidth) {
      this.mobileNavOpen = false;
      this.sidebar?.nativeElement.querySelector<HTMLElement>('[aria-current], .nav-item')?.focus();
    }
  }
  contexts: Row[] = []; search = ''; selected: Row | null = null; overview: Row | null = null;
  activeId = ''; tab = 'Overview'; editing = false; edit: Row = {};
  viewMode:'cards'|'table'='cards';
  formKind=''; formData:Row={}; formRecordId=''; confirmMessage=''; confirmTask=''; confirmRecord:Row=null;
  reviewItem:Row=null; reviewDecision:'ACCEPT'|'REJECT'='ACCEPT'; replaceExisting=false;
  bulkOpen=false; bulkItems:Row[]=[]; bulkPreview:Row=null;
  offerings: Row[] = []; audiences: Row[] = []; locations: Row[] = []; markets: Row[] = [];
  documents: Row[] = []; sources: Row[] = []; suggestions: Row[] = []; revisions: Row[] = [];
  growthDraft: Row = {}; growthEditing = false;
  proofKinds: Row = {case_study:'Case study',testimonial:'Testimonial',customer_reference:'Customer reference',customer_logo:'Customer logo',certification:'Certification',award:'Award',other:'Other'};
  channelNames: Row = {linkedin:'LinkedIn',website_seo:'Website / SEO',whatsapp:'WhatsApp',webinar:'Webinars',referral:'Referrals',paid_ads:'Paid ads',youtube:'YouTube',facebook:'Facebook',instagram:'Instagram',events:'Events',partners:'Partners',other:'Other'};
  platformNames: Row = {linkedin:'LinkedIn',youtube:'YouTube',facebook:'Facebook',instagram:'Instagram',x:'X (Twitter)',whatsapp:'WhatsApp'};
  growthListFields = ['target_industries','target_regions','buyer_roles','customer_problems','why_we_win','words_to_avoid','offers'];
  growthListLabels: Row = {target_industries:'Target industries',target_regions:'Target regions (states / cities)',buyer_roles:'Buyer roles',customer_problems:'Customer problems we solve',why_we_win:'Why customers choose us',words_to_avoid:'Words and claims to avoid',offers:'Lead offers (demo, webinar, checklist)'};
  profileFields = ['business_description','mission','vision','background','founded_year','market_positioning','differentiators'];
  profileLabels: Record<string,string> = {business_description:'Business description',mission:'Mission',vision:'Vision',background:'Background',founded_year:'Founded year',market_positioning:'Market positioning',differentiators:'Differentiators'};
  constructor(){
    if (!this.token && sessionStorage.getItem('misa_session_ended')) {
      this.signInMessage='Your session ended. Sign in again to continue.';
    }
    sessionStorage.removeItem('misa_session_ended');
    this.restoreAppearance();
    document.documentElement.dataset['light']=this.lightStyle;
    document.documentElement.dataset['dark']=this.darkStyle;
    this.syncSectionFromUrl(this.router?.url || '/company-contexts');
    this.router?.events.pipe(filter((e): e is NavigationEnd => e instanceof NavigationEnd)).subscribe((ev)=>{
      if (this.activeSection === 'contexts' && !this.companyExplorer &&
          ev.urlAfterRedirects.split('?')[0] !== '/company-contexts') {
        this.closeForm();
        this.reviewItem = null;
        this.bulkOpen = false;
        if (this.selected && this.editing) this.cancelInformation();
        if (this.growthEditing) this.cancelGrowth();
      }
      this.syncSectionFromUrl(ev.urlAfterRedirects);
      this.closeNavigation();
      this.changeDetector.detectChanges();
    });
    if(this.token){this.loadAccountShell();}
  }
  companyExplorer = false;
  postRecommendations(id:string) {
    this.router?.navigate(['/post-recommendations'], {queryParams:{company:id}});
  }
  exploreCompany(id:string) {
    this.router?.navigate(['/company-contexts', id, 'website-intelligence']);
  }
  syncSectionFromUrl(url: string){
    const returning = this.companyExplorer;
    this.companyExplorer = url.startsWith('/company-contexts/') && url.includes('/website-intelligence');
    if (returning && this.workspaceAccess.canOpen('/company-contexts') && !this.companyExplorer && url.startsWith('/company-contexts') && this.token) {
      const id = this.router?.parseUrl(url).queryParams['context'] || this.selected?.id;
      if (id) this.open(id);
    }
    if(url.startsWith('/reports')) this.activeSection = 'reports';
    else if(url.startsWith('/files')) this.activeSection = 'files';
    else if(url.startsWith('/admin')) this.activeSection = 'admin';
    else if(url.startsWith('/notifications')) this.activeSection = 'notifications';
    else if(url.startsWith('/profile')) this.activeSection = 'profile';
    else if(url.startsWith('/geo-locator')) this.activeSection = 'geo';
    else if(url.startsWith('/agents')) this.activeSection = 'agents';
    else if(url.startsWith('/research')) this.activeSection = 'research';
    else if(url.startsWith('/chat')) this.activeSection = 'chat';
    else if(url.startsWith('/post-recommendations')) this.activeSection = 'posts';
    else if(url.startsWith('/opportunity-intelligence')) this.activeSection = 'opportunities';
    else if(url.startsWith('/competitor-discovery')) this.activeSection = 'discovery';
    else if(url.startsWith('/competitors')) this.activeSection = 'competitors';
    else this.activeSection = 'contexts';
  }
  setTheme(mode: ThemeMode){
    this.theme = mode;
    this.storage.write('misa_theme', mode, true);
    this.applyTheme(mode);
    this.rememberAppearance();
  }
  applyTheme(mode: ThemeMode){
    if(typeof document !== 'undefined'){
      document.documentElement.setAttribute('data-theme', mode);
    }
  }
  lightStyle = 'classic';
  darkStyle = 'midnight';
  // Saved in this browser only, so the profile API's theme values stay unchanged.
  setStyle(mode: 'light' | 'dark', style: string) {
    if (mode === 'light') this.lightStyle = style; else this.darkStyle = style;
    this.storage.write(`misa_${mode}_style`, style, true);
    document.documentElement.dataset[mode] = style;
    this.rememberAppearance();
  }

  navCollapsed = readNavCollapsed();
  toggleSidebar() {
    this.navCollapsed = !this.navCollapsed;
    try { localStorage.setItem('misa.device.nav', this.navCollapsed ? '1' : '0'); } catch { /* Optional. */ }
  }
  pickAesthetic(a: Aesthetic) {
    this.setStyle(a.mode, a.style);
    this.setTheme(a.mode);
  }

  go(event: MouseEvent, section: Parameters<App['navigateTo']>[0]) {
    // Let the browser handle open-in-new-tab clicks.
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.button !== 0) return;
    event.preventDefault();
    this.navigateTo(section);
  }

  navigateTo(section: 'contexts' | 'geo' | 'posts' | 'opportunities' | 'discovery' | 'competitors' | 'chat' | 'research' | 'agents' | 'reports' | 'files' | 'admin' | 'notifications' | 'profile'){
    if (!this.router) this.activeSection = section;
    this.closeNavigation();
    if (section === 'posts') {
      if (this.router?.url.startsWith('/post-recommendations')) return;
      const id = this.selected?.id || this.activeId;
      if (id) this.postRecommendations(id);
      else this.router?.navigate(['/post-recommendations']);
      return;
    }
    const target = section === 'research' ? '/research'
      : section === 'geo' ? '/geo-locator'
      : section === 'agents' ? '/agents'
      : section === 'chat' ? '/chat'
      : section === 'opportunities' ? '/opportunity-intelligence'
      : section === 'discovery' ? '/competitor-discovery'
      : section === 'competitors' ? '/competitors'
      : section === 'reports' ? '/reports'
      : section === 'files' ? '/files'
      : section === 'admin' ? '/admin'
      : section === 'notifications' ? '/notifications'
      : section === 'profile' ? '/profile'
      : '/company-contexts';
    this.router?.navigate([target]);
  }
  get opportunitiesVisible() { return this.workspaceAccess.canOpen('/opportunity-intelligence'); }

  private get currentPath() {
    const url = this.router?.url || '/';
    return '/' + url.split(/[?#;]/)[0].split('/')[1];
  }

  get currentPageAllowed() {
    return this.workspaceAccess.canOpen(this.currentPath);
  }
  // Retry only workspace reads. Never replay a mutation or apply a previous login's response.
  private workspaceRead(path: string, query = '') {
    const session = this.token;
    return defer(() => this.token === session ? this.call('GET', path, undefined, query) : EMPTY).pipe(
      retry({
        count: 1,
        delay: error => error.status === 503 ? timer(750) : throwError(() => error),
      }),
      filter(() => this.token === session),
      catchError(error => this.token === session ? throwError(() => error) : EMPTY),
    );
  }

  private rememberAppearance() {
    try {
      localStorage.setItem('misa.device.appearance', JSON.stringify([this.theme, this.lightStyle, this.darkStyle]));
    } catch { /* Optional sign-in appearance. */ }
  }

  private restoreAppearance(preferred?: ThemeMode) {
    const changed = preferred && preferred !== this.storage.read('misa_profile_theme', true);
    this.theme = (changed ? preferred : this.storage.read('misa_theme', true) as ThemeMode) || preferred || 'light';
    if (preferred) this.storage.write('misa_profile_theme', preferred, true);
    this.lightStyle = this.storage.read('misa_light_style', true) || 'classic';
    this.darkStyle = this.storage.read('misa_dark_style', true) || 'midnight';
    if (!this.storage.ready && !this.token) {
      try {
        const copy = JSON.parse(localStorage.getItem('misa.device.appearance') || 'null');
        if (Array.isArray(copy) && ['light','dark','system'].includes(copy[0]) &&
            ['classic','sand','mint'].includes(copy[1]) && ['midnight','graphite','black'].includes(copy[2]))
          [this.theme, this.lightStyle, this.darkStyle] = copy;
      } catch { /* Use defaults. */ }
    } else if (this.storage.ready) this.rememberAppearance();
    this.applyTheme(this.theme);
    document.documentElement.dataset['light'] = this.lightStyle;
    document.documentElement.dataset['dark'] = this.darkStyle;
    if (preferred) this.storage.write('misa_theme', this.theme, true);
  }

  loadAccountShell() {
    const version = ++this.permissionVersion;
    this.awaitingProfile = true;
    this.profileFailed = false;
    this.error = '';
    this.workspaceRead('/me/profile').subscribe({
      next: profile => {
        if (version !== this.permissionVersion) return;
        if (!profile.user_id || !Array.isArray(profile.capabilities)) {
          this.profileFailed = true;
          this.awaitingProfile = false;
          this.error = 'Unable to verify account permissions.';
          this.changeDetector.detectChanges();
          return;
        }
        this.storage.identify(profile.user_id);
        this.restoreAppearance(profile.preferences?.theme);
        this.currentRole = profile.user_role;
        this.preferredPage = profile.preferences?.default_landing_page || '';
        this.applyPermissions(profile.capabilities, version, true);
      },
      error: error => {
        if (version !== this.permissionVersion) return;
        this.awaitingProfile = false;
        this.profileFailed = true;
        this.fail(error);
      },
    });
  }

  private applyPermissions(keys: string[], version: number, initial: boolean) {
    const canReadCompanies = keys.includes('company_context:read');
    const opportunities = canReadCompanies && keys.includes('opportunities:read')
      ? this.workspaceRead('/opportunities/access').pipe(catchError(() => of({ read: false })))
      : of({ read: false });
    opportunities.subscribe(result => {
      if (version !== this.permissionVersion) return;
      const access = this.workspaceAccess;
      const hadCompanies = access.canOpen('/company-contexts');
      const hadNotifications = access.canOpen('/notifications');
      access.update(keys, this.currentRole, result.read === true);
      this.contextActions = new Set(keys.filter(k => k.startsWith('company_context:')).map(k => k.split(':')[1]));
      this.awaitingProfile = false;
      // A fast profile response can arrive before a lazy direct URL finishes loading.
      const pending = this.router?.currentNavigation()?.extractedUrl.root.children['primary'];
      const path = pending?.segments.length ? '/' + pending.segments[0].path : this.currentPath;
      const landing = path === '/admin' && !access.canOpen('/admin')
        ? '/profile' : access.landing(this.preferredPage);
      if (landing && (!access.canOpen(path) || (initial && path === '/company-contexts')) &&
          path !== landing) {
        this.router?.navigateByUrl(landing, { replaceUrl: true });
      }
      if (canReadCompanies && !hadCompanies) this.refresh(true);
      if (!canReadCompanies && hadCompanies) {
        this.libraryRequest++;
        this.detailRequest++;
        this.contexts = [];
        this.selected = null;
        this.clearCompanyState();
      }
      if (!access.canOpen('/notifications')) {
        this.notificationOpen = false;
        this.unreadNotifications = 0;
        this.notifications = [];
      } else if (!hadNotifications) {
        this.workspaceRead('/notifications/unread-count').subscribe({
          next: r => {
            if (access.canOpen('/notifications')) this.unreadNotifications = r.unread_count || 0;
            this.changeDetector.markForCheck();
          },
          error: e => this.fail(e),
        });
      }
      this.changeDetector.detectChanges();
    });
  }
  toggleNotifications(){
    if (!this.workspaceAccess.canOpen('/notifications')) return;
    this.notificationOpen=!this.notificationOpen;
    if(this.notificationOpen)this.call('GET','/notifications',undefined,'?limit=8').subscribe({next:r=>{this.notifications=r;this.changeDetector.detectChanges();},error:e=>this.fail(e)});
  }
  openNotification(item:Row){
    if (!this.workspaceAccess.canOpen('/notifications')) return;
    if(!item.read_at && !this.workspaceAccess.denied('notifications:message.mark_read'))this.call('POST',`/notifications/${item.id}/read`,{}).subscribe({next:()=>{item.read_at=new Date().toISOString();this.unreadNotifications=Math.max(0,this.unreadNotifications-1);},error:e=>this.fail(e)});
    this.notificationOpen=false;
    if(this.opportunitiesVisible && ['opportunity_lead','opportunity_run'].includes(item.related_entity_type)&&item.related_entity_id){
      this.call('GET','/opportunities/links/'+item.related_entity_type+'/'+item.related_entity_id).subscribe({
        next:params=>this.router?.navigate(['/opportunity-intelligence'],{queryParams:params}),
        error:e=>this.fail(e)
      });
      return;
    }
    this.navigateTo('notifications');
  }
  headers(){ return new HttpHeaders({Authorization:`Bearer ${this.token}`}); }
  call(method:string,path:string,body?:any,query=''){ const session = this.token;
    return this.http.request<any>(method,`${this.api}${path}${query}`,{headers:this.headers(),body}).pipe(
      filter(() => session === this.token),
      catchError(error => session === this.token ? throwError(() => error) : EMPTY),
    ); }
  msg(text:string){ this.notice=text; this.changeDetector.detectChanges(); setTimeout(()=>{this.notice='';this.changeDetector.detectChanges();},3500); }
  fail(e: any) { this.error = requestMessage(e); this.changeDetector.detectChanges(); }
  setupToken='';
  setupName='';
  setupPassword='';
  confirmPassword='';
  showSetup=false;
  signInMessage='';
  clearSetup(){
    this.setupToken=this.setupName=this.setupPassword=this.confirmPassword=this.error='';
    this.showSetup=false;
  }
  get setupLength(){return Array.from(this.setupPassword.normalize("NFC")).length}
  get setupHint(){
    if(this.setupLength<15)return "Use 15–128 characters. Try a unique passphrase.";
    if(this.setupLength>128)return "Use at most 128 characters.";
    if(new Set(this.setupPassword).size<5)return "Too repetitive. Try unrelated words.";
    return this.setupLength>=20?"Long passphrase. Avoid common phrases.":"Minimum length reached. More words can help.";
  }
  finishSetup(){
    if(this.busy)return;
    if(this.setupLength<15||this.setupLength>128){this.error=this.setupHint;return;}
    if(this.setupPassword!==this.confirmPassword){this.error='Passwords must match.';return;}
    this.busy=true;
    this.http.post(this.api+'/auth/password-setup',{setup_token:this.setupToken,password:this.setupPassword,confirmation:this.confirmPassword}).subscribe({
      next:()=>{this.busy=false;this.clearSetup();this.signInMessage='Password saved. Sign in with your personal password.';this.changeDetector.markForCheck();},
      error:e=>{this.busy=false;if(e.status===401)this.clearSetup();this.error=requestMessage(e, 'Unable to save your password.');this.changeDetector.markForCheck();}
    });
  }
  login(){if(this.busy)return;this.signInMessage='';this.busy=true;this.error='';this.http.post<any>(`${this.api}/auth/login`,{login_id:this.loginId,password:this.password}).subscribe({next:r=>{this.password='';if(r.setup_token){this.setupToken=r.setup_token;this.setupName=r.username;this.busy=false;this.changeDetector.markForCheck();return;}this.token=r.access_token;sessionStorage.setItem('misa_token',this.token);this.password='';this.awaitingProfile=true;this.changeDetector.detectChanges();this.loadAccountShell();},error:e=>{this.busy=false;this.fail(e);},complete:()=>{this.busy=false;this.changeDetector.detectChanges();}});}
  private clearCompanyState() {
    this.edit = {};
    this.growthDraft = {};
    this.editing = this.growthEditing = false;
    this.closeForm();
    this.reviewItem = this.bulkPreview = this.confirmRecord = this.overview = null;
    this.bulkOpen = this.replaceExisting = false;
    this.reviewDecision = 'ACCEPT';
    this.tab = 'Overview';
    this.confirmTask = this.confirmMessage = this.activeId = this.search = '';
    this.bulkItems = [];
    this.offerings = [];
    this.audiences = [];
    this.locations = [];
    this.markets = [];
    this.documents = [];
    this.sources = [];
    this.suggestions = [];
    this.revisions = [];
    this.map?.remove();
    this.map = undefined;
  }

  requestLogout() {
    if (!this.edits.intercept(() => this.logout())) this.logout();
  }

  logout(){
    this.storage.signOut();
    this.awaitingProfile = false;
    this.clearCompanyState();
    this.loginId = this.password = '';
    this.paletteOpen=false;if(this.token)this.http.post(this.api+'/auth/logout',{}, {headers:{Authorization:'Bearer '+this.token}}).subscribe({error:()=>{}});this.clearSetup();this.libraryRequest++;this.detailRequest++;this.loadingCompanies=false;this.mobileNavOpen=false;this.error='';this.notice='';this.permissionVersion++;this.profileFailed=false;this.preferredPage='';this.token='';this.currentRole='';this.contextActions.clear();this.workspaceAccess.update();this.unreadNotifications=0;this.notifications=[];sessionStorage.removeItem('misa_token');this.restoreAppearance();this.contexts=[];this.selected=null;}
  readonly companySections = [
    'Overview', 'Information', 'Growth Profile', 'Products & Services', 'Target Audience',
    'Markets & Locations', 'Documents & Sources', 'Reader Insights', 'History'
  ];
  readonly setupSections: Record<string, string> = {
    basics: 'Information', offerings: 'Products & Services', audience: 'Target Audience',
    sources: 'Documents & Sources', documents: 'Documents & Sources', reader: 'Reader Insights',
    markets: 'Markets & Locations', growth_target: 'Growth Profile', growth_message: 'Growth Profile',
    growth_proof: 'Growth Profile', growth_baseline: 'Growth Profile'
  };
  growthSection = 'growth_target';
  loadingCompanies = false;
  libraryMessage = '';
  overviewError = false;
  private libraryRequest = 0;
  private detailRequest = 0;

  refresh(restoreActive = false) {
    const request = ++this.libraryRequest;
    const detailAtStart = this.detailRequest;
    this.loadingCompanies = true;
    this.libraryMessage = '';
    const query = this.search ? '?search=' + encodeURIComponent(this.search) : '';
    this.workspaceRead('/company-contexts', query).subscribe({
      next: rows => {
        if (request !== this.libraryRequest) return;
        this.contexts = rows;
        this.loadingCompanies = false;
        this.changeDetector.detectChanges();
        this.workspaceRead('/me/preferences').subscribe({
          next: preferences => {
            if (request !== this.libraryRequest) return;
            this.activeId = preferences.active_company_context_id || '';
            // Only restore on entry. Searching or saving should keep the current view.
            if (restoreActive && this.activeId && !this.selected && detailAtStart === this.detailRequest) this.open(this.activeId);
            this.changeDetector.detectChanges();
          },
          error: e => { if (request === this.libraryRequest) this.fail(e); }
        });
      },
      error: e => {
        if (request !== this.libraryRequest) return;
        this.loadingCompanies = false;
        this.libraryMessage = requestMessage(e, 'Companies could not be loaded.');
        this.changeDetector.detectChanges();
      }
    });
  }

  cancelInformation() {
    this.edit = { ...this.selected, profile: { ...this.selected.profile } };
    this.editing = false;
  }

  setupTask(key: string) {
    if (this.editing || this.growthEditing) this.leaveCompany(() => this.openTask(key));
    else this.openTask(key);
  }

  private openTask(key: string) {
    const section = this.setupSections[key];
    if (!section) return;
    if (section === 'Information') this.editing = true;
    if (section === 'Growth Profile') {
      this.growthEditing = true;
      this.growthSection = key;
    }
    this.tabTo(section);
    this.changeDetector.detectChanges();
    const target = document.getElementById('setup-' + key) ?? document.getElementById('company-section');
    target?.focus();
    target?.scrollIntoView?.({ block: 'start' });
  }

  createContext(){this.openForm('context');}
  openForm(kind:string,record:Row={}){this.formKind=kind;this.formRecordId=record.id||'';this.formData={...record};this.formBase=this.formSnapshot();}
  closeForm(){this.formKind='';this.formData={};this.formBase='';this.formRecordId='';}
  submitForm(){const kind=this.formKind,c=this.selected,id=c?.id;let path='',method='POST',payload:Row={...this.formData};if(kind==='context'){path='/company-contexts';payload={name:payload.name};}
    else if(kind==='source'){path=`/company-contexts/${id}/sources`;payload={source_url:payload.source_url,expected_context_version:c.version};}
    else {const routes:Record<string,string>={offering:'offerings',audience:'audience-segments',location:'locations',market:'markets'};path=`/company-contexts/${id}/${routes[kind]}`;method=this.formRecordId?'PATCH':'POST';if(this.formRecordId)path+=`/${this.formRecordId}`;payload={expected_context_version:c.version};const keys:Record<string,string[]>={offering:['offering_type','name','description','attributes'],audience:['name','customer_type','industry','country','state','city','needs','buying_factors','target_roles'],location:['country','state','city','notes','latitude','longitude'],market:['name','country','state','city','notes','latitude','longitude']};for(const key of keys[kind])payload[key]=this.formData[key];if(kind==='offering')payload.attributes=payload.attributes||{};if(kind==='audience'){payload.buying_factors=(payload.buying_factors||'').toString().split(',').map((x:string)=>x.trim()).filter(Boolean);payload.target_roles=(payload.target_roles||'').toString().split(',').map((x:string)=>x.trim()).filter(Boolean);}for(const key of ['latitude','longitude'])if(payload[key]==='')payload[key]=null;else if(payload[key]!=null)payload[key]=Number(payload[key]);}
    this.call(method,path,payload).subscribe({next:r=>{this.closeForm();this.msg(kind==='context'?'Company Context created':'Changes saved');if(!c){this.refresh();this.open(r.id);}else this.open(id);},error:e=>this.fail(e)});}
  open(id: string) {
    if (this.selected && (this.editing || this.growthEditing)) {
      this.leaveCompany(() => this.loadCompany(id));
      return;
    }
    this.loadCompany(id);
  }
  private loadCompany(id: string) {
    const request = ++this.detailRequest;
    this.call('GET', '/company-contexts/' + id).subscribe({
      next: company => {
        if (request !== this.detailRequest) return;
        if (this.selected?.id !== id) {
          this.tab = 'Overview';
          this.editing = false;
          this.growthSection = 'growth_target';
          this.overview = null;
          this.offerings = [];
          this.audiences = [];
          this.locations = [];
          this.markets = [];
          this.documents = [];
          this.sources = [];
          this.suggestions = [];
          this.revisions = [];
        }
        this.selected = company;
        this.edit = { ...company, profile: { ...company.profile } };
        this.growthDraft = this.growthToDraft(company.profile?.growth);
        this.growthEditing = false;
        this.loadDetail();
        this.changeDetector.detectChanges();
      },
      error: e => { if (request === this.detailRequest) this.fail(e); }
    });
  }
  setActive(id:string){this.call('PATCH','/me/preferences',{active_company_context_id:id}).subscribe({next:()=>{this.activeId=id;this.msg('Active Company Context saved');},error:e=>this.fail(e)});}
  loadDetail() {
    if (!this.selected) return;
    const id = this.selected.id;
    const request = ++this.detailRequest;
    const current = () => request === this.detailRequest && this.selected?.id === id;
    this.overviewError = false;
    const load = (key: 'overview' | 'offerings' | 'audiences' | 'locations' | 'markets' |
      'documents' | 'sources' | 'suggestions' | 'revisions', path: string) => {
      const lists: Record<string,string> = { offerings:'offering', audiences:'audience', locations:'location',
        markets:'market', documents:'document', sources:'source', suggestions:'suggestion', revisions:'revision' };
      if (key !== 'overview' && this.workspaceAccess.denied('company_context:' + lists[key] + '.list')) {
        this[key] = [];
        return;
      }
      this.call('GET', '/company-contexts/' + id + '/' + path).subscribe({
        next: data => {
          if (!current()) return;
          this[key] = data;
          this.changeDetector.detectChanges();
          if (key === 'locations' || key === 'markets') this.deferMapDraw();
        },
        error: e => {
          if (!current()) return;
          if (key === 'overview') this.overviewError = true;
          this.fail(e);
        }
      });
    };
    load('overview', 'overview');
    load('offerings', 'offerings');
    load('audiences', 'audience-segments');
    load('locations', 'locations');
    load('markets', 'markets');
    load('documents', 'documents');
    load('sources', 'sources');
    load('suggestions', 'reader-suggestions');
    load('revisions', 'revisions');
  }
  ngAfterViewChecked(){if(this.tab==='Markets & Locations'&&this.mapHost&&!this.map)this.drawMap();}
  deferMapDraw(){if(this.map){this.map.remove();this.map=undefined;}setTimeout(()=>this.drawMap(),0);}
  drawMap(){if(!this.mapHost||this.map||this.mapModuleLoading)return;const host=this.mapHost.nativeElement;this.mapModuleLoading=true;import('leaflet').then(L=>{this.mapModuleLoading=false;if(!this.mapHost||this.mapHost.nativeElement!==host||this.tab!=='Markets & Locations')return;const points=[...this.locations.map((p:any)=>({...p,label:'Operating location'})),...this.markets.map((p:any)=>({...p,label:'Target market'}))].filter(p=>p.latitude!=null&&p.longitude!=null);if(!points.length)return;this.map=L.map(host,{scrollWheelZoom:false}).setView([points[0].latitude,points[0].longitude],points.length===1?11:5);L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'&copy; OpenStreetMap contributors'}).addTo(this.map);const bounds:L.LatLngExpression[]=[];for(const p of points){const point:L.LatLngExpression=[p.latitude,p.longitude];bounds.push(point);const popup = document.createElement('span');
      popup.textContent = `${p.label}: ${p.name || this.joinParts([p.city, p.state, p.country])}`;
      L.circleMarker(point, {radius: 8, color: p.label === 'Target market' ? '#3978e8' : '#7057d9', fillOpacity: .85})
        .addTo(this.map).bindPopup(popup);}if(points.length>1)this.map.fitBounds(L.latLngBounds(bounds),{padding:[24,24]});setTimeout(()=>this.map?.invalidateSize(),0);}).catch(error=>{this.mapModuleLoading=false;this.fail(error);});}
  saveInfo(){
    if(!this.selected)return;
    const target = this.selected, submitted = snapshot(this.edit);
    this.call('PATCH',`/company-contexts/${this.selected.id}`,{version:this.selected.version,name:this.edit.name,website:this.edit.website,industry:this.edit.industry,description:this.edit.description,profile:this.infoProfilePayload()}).subscribe({next:r=>{
      if (this.selected !== target) return;
      this.selected=r;
      if (snapshot(this.edit) === submitted) this.cancelInformation();
      this.loadDetail();this.refresh();this.msg('Company information saved as a new revision');},error:e=>this.fail(e)});}
  infoProfilePayload(){const out:Row={};for(const f of this.profileFields)out[f]=this.edit.profile?.[f]??null;return out;}
  growthToDraft(g:Row|undefined):Row{g=g||{};const d:Row={ideal_customer:g.ideal_customer||'',company_size:g.company_size||'',brand_voice:g.brand_voice||'',
    proof:(g.proof||[]).map((p:Row)=>({kind:p.kind,title:p.title,detail:p.detail||'',url:p.url||'',permission_granted:!!p.permission_granted})),
    social_accounts:(g.social_accounts||[]).map((a:Row)=>({platform:a.platform,url:a.url})),
    results:{demos_per_month:g.current_results?.demos_per_month??null,close_rate_percent:g.current_results?.close_rate_percent??null,average_deal_value_inr:g.current_results?.average_deal_value_inr??null,sales_cycle_days:g.current_results?.sales_cycle_days??null,
      channels:(g.current_results?.channels||[]).map((c:Row)=>({channel:c.channel,leads_per_month:c.leads_per_month??null,qualified_leads_per_month:c.qualified_leads_per_month??null,notes:c.notes||''}))}};
    for(const f of this.growthListFields)d[f]=(g[f]||[]).join('\n');return d;}
  growthPayload():Row{const d=this.growthDraft;const num=(v:any)=>v===''||v===null||v===undefined?null:Number(v);const text=(v:any)=>(v??'').toString().trim()||null;
    const lines=(v:string)=>(v||'').split(/\r?\n/).map(x=>x.trim()).filter(x=>!!x);
    const out:Row={ideal_customer:text(d.ideal_customer),company_size:text(d.company_size),brand_voice:text(d.brand_voice)};
    for(const f of this.growthListFields)out[f]=lines(d[f]);
    out['proof']=d.proof.filter((p:Row)=>(p.title||'').trim()).map((p:Row)=>({kind:p.kind,title:p.title.trim(),detail:text(p.detail),url:text(p.url),permission_granted:!!p.permission_granted}));
    out['social_accounts']=d.social_accounts.filter((a:Row)=>(a.url||'').trim()).map((a:Row)=>({platform:a.platform,url:a.url.trim()}));
    const r=d.results;const channels=r.channels.filter((c:Row)=>c.channel).map((c:Row)=>({channel:c.channel,leads_per_month:num(c.leads_per_month),qualified_leads_per_month:num(c.qualified_leads_per_month),notes:text(c.notes)}));
    const anyResult=channels.length||[r.demos_per_month,r.close_rate_percent,r.average_deal_value_inr,r.sales_cycle_days].some((v:any)=>v!==null&&v!==''&&v!==undefined);
    out['current_results']=anyResult?{channels,demos_per_month:num(r.demos_per_month),close_rate_percent:num(r.close_rate_percent),average_deal_value_inr:num(r.average_deal_value_inr),sales_cycle_days:num(r.sales_cycle_days)}:null;
    return out;}
  saveGrowth(){
    if(!this.selected)return;
    const target = this.selected, submitted = snapshot(this.growthDraft);
    this.call('PATCH',`/company-contexts/${this.selected.id}`,{version:this.selected.version,profile:{growth:this.growthPayload()}}).subscribe({next:r=>{
      if (this.selected !== target) return;
      this.selected=r;
      if (!this.editing) this.edit={...r,profile:{...(r.profile||{})}};
      if (snapshot(this.growthDraft) === submitted) this.cancelGrowth();
      this.loadDetail();this.refresh();this.msg('Growth profile saved as a new revision');},error:e=>this.fail(e)});}
  cancelGrowth(){this.growthDraft=this.growthToDraft(this.selected?.profile?.growth);this.growthEditing=false;}
  addProof(){this.growthDraft.proof.push({kind:'case_study',title:'',detail:'',url:'',permission_granted:false});}
  addChannel(){this.growthDraft.results.channels.push({channel:'linkedin',leads_per_month:null,qualified_leads_per_month:null,notes:''});}
  addAccount(){this.growthDraft.social_accounts.push({platform:'linkedin',url:''});}
  removeAt(list:any[],i:number){list.splice(i,1);}
  gapLabel(sev:string){return sev==='high'?'Fix first':sev==='medium'?'Should add':'Nice to have';}
  addOffering(type:'PRODUCT'|'SERVICE'){this.openForm('offering',{offering_type:type,attributes:{}});}
  editOffering(o:Row){this.openForm('offering',o);}
  remove(path:string,id:string){this.confirmTask='delete';this.confirmRecord={path,id};this.confirmMessage='Remove this item from the Company Context?';}
  confirm(){const task=this.confirmTask,record=this.confirmRecord;this.confirmTask='';this.confirmMessage='';if(task==='delete'){this.call('DELETE',`/company-contexts/${this.selected.id}/${record.path}/${record.id}`,undefined,`?expected_context_version=${this.selected.version}`).subscribe({next:()=>{this.msg('Removed');this.open(this.selected!.id);},error:e=>this.fail(e)});}else if(task==='restore')this.performRestore(record);}
  addAudience(){this.openForm('audience',{buying_factors:'',target_roles:''});}
  editAudience(a:Row){this.openForm('audience',{...a,buying_factors:(a.buying_factors||[]).join(', '),target_roles:(a.target_roles||[]).join(', ')});}
  addLocation(){this.openForm('location');}
  editLocation(l:Row){this.openForm('location',l);}
  addMarket(){this.openForm('market');}
  editMarket(m:Row){this.openForm('market',m);}
  upload(ev:Event){const file=(ev.target as HTMLInputElement).files?.[0];if(!file||!this.selected)return;const data=new FormData();data.append('file',file);this.http.post<any>(`${this.api}/company-contexts/${this.selected.id}/documents?expected_context_version=${this.selected.version}`,data,{headers:this.headers()}).subscribe({next:()=>{this.msg('Document uploaded');this.open(this.selected!.id);},error:e=>this.fail(e)});}
  download(d:Row){this.http.get(`${this.apiOrigin}${d.download_url}`,{headers:this.headers(),responseType:'blob'}).subscribe({next:b=>{const link=document.createElement('a');link.href=URL.createObjectURL(b);link.download=d.filename;link.click();URL.revokeObjectURL(link.href);},error:e=>this.fail(e)});}
  addSource(){this.openForm('source');}
  checkSource(s:Row){this.call('POST',`/sources/${s.id}/check`,{expected_context_version:this.selected.version}).subscribe({next:r=>{this.msg(`Website check: ${r.status}`);this.open(this.selected!.id);},error:e=>this.fail(e)});}
  runReader(d:Row){this.call('POST',`/documents/${d.file_asset_id}/reader-runs`).subscribe({next:r=>{this.msg(`Mock Reader created ${r.suggestion_count} suggestions`);this.open(this.selected!.id);},error:e=>this.fail(e)});}
  readSource(s:Row){this.call('POST',`/sources/${s.id}/reader-runs`,{expected_context_version:this.selected.version}).subscribe({next:r=>{this.msg(`Mock Reader created ${r.suggestion_count} suggestions`);this.open(this.selected!.id);},error:e=>this.fail(e)});}
  decision(s:Row,decision:'ACCEPT'|'REJECT'){this.reviewItem=s;this.reviewDecision=decision;this.replaceExisting=false;}
  submitDecision(){const s=this.reviewItem;this.call('POST',`/reader-suggestions/${s.id}/decision`,{expected_context_version:this.selected.version,decision:this.reviewDecision,replace_existing:this.replaceExisting}).subscribe({next:()=>{this.reviewItem=null;this.msg(`Suggestion ${this.reviewDecision.toLowerCase()}ed`);this.open(this.selected!.id);},error:e=>this.fail(e)});}
  bulkReview(){this.bulkItems=this.suggestions.filter(s=>s.status==='PENDING').map(s=>({...s,decision:s.conflict?'REJECT':'ACCEPT',replace_existing:false}));this.bulkPreview=null;this.bulkOpen=this.bulkItems.length>0;}
  previewBulk() {
    const { id, version } = this.selected;
    const items = this.bulkItems;
    const decisions = items.map(s => ({
      suggestion_id: s.id, decision: s.decision, replace_existing: s.replace_existing,
    }));
    const current = () => this.bulkOpen && this.bulkItems === items &&
      this.selected?.id === id && this.selected?.version === version &&
      items.length === decisions.length && items.every((s, i) =>
        s.id === decisions[i].suggestion_id && s.decision === decisions[i].decision &&
        s.replace_existing === decisions[i].replace_existing);
    this.call('POST', `/company-contexts/${id}/reader-suggestions/bulk-preview`, {
      expected_context_version: version, decisions,
    }).subscribe({
      next: result => {
        if (!current()) return;
        this.bulkPreview = result;
        this.changeDetector.markForCheck();
      },
      error: error => { if (current()) this.fail(error); },
    });
  }
  submitBulk(){const decisions=this.bulkItems.map(s=>({suggestion_id:s.id,decision:s.decision,replace_existing:s.replace_existing}));this.call('POST',`/company-contexts/${this.selected.id}/reader-suggestions/bulk-decision`,{expected_context_version:this.selected.version,decisions}).subscribe({next:r=>{this.bulkOpen=false;this.msg(`Reviewed ${r.accepted} accepted, ${r.rejected} rejected`);this.open(this.selected!.id);},error:e=>this.fail(e)});}
  restore(r:Row){this.confirmTask='restore';this.confirmRecord=r;this.confirmMessage=`Restore revision ${r.revision} as a new revision? Previous revisions will remain available.`;}
  performRestore(r:Row){this.call('POST',`/company-contexts/${this.selected.id}/restore`,{source_revision:r.revision,expected_context_version:this.selected.version}).subscribe({next:()=>{this.msg('Restored as a new revision');this.open(this.selected!.id);},error:e=>this.fail(e)});}
  tabTo(name:string){if(this.tab==='Markets & Locations'&&name!=='Markets & Locations'&&this.map){this.map.remove();this.map=undefined;}this.tab=name;setTimeout(()=>this.drawMap(),0);}
  joinParts(values:any[]){return values.filter((value:any)=>!!value).join(', ');}
  hasMapPoints(){return [...this.locations,...this.markets].some((item:any)=>item.latitude!=null&&item.longitude!=null);}
  itemsOf(type:'PRODUCT'|'SERVICE'){return this.offerings.filter(item=>item.offering_type===type);}
}
