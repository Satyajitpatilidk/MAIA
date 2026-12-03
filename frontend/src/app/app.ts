import { AfterViewChecked, ChangeDetectorRef, Component, ElementRef, inject, ViewChild } from '@angular/core';
import { CommonModule } from '@angular/common';
import { HttpClient, HttpHeaders } from '@angular/common/http';
import { FormsModule } from '@angular/forms';
import { NavigationEnd, Router, RouterOutlet } from '@angular/router';
import type * as L from 'leaflet';
import { filter } from 'rxjs';
import { ThemeMode } from './core/api.service';

type Row = any;
@Component({
  selector: 'app-root', standalone: true, imports: [CommonModule, FormsModule, RouterOutlet],
  templateUrl: './app.html', styleUrl: './app.scss'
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
  theme: ThemeMode = (localStorage.getItem('misa_theme') as ThemeMode) || 'light';
  activeSection: 'contexts' | 'discovery' | 'competitors' | 'chat' | 'research' | 'agents' | 'reports' | 'files' | 'admin' | 'notifications' | 'profile' = 'contexts';
  currentRole = '';
  notificationOpen = false;
  notifications: Row[] = [];
  unreadNotifications = 0;
  mobileNavOpen = false;
  contexts: Row[] = []; search = ''; selected: Row | null = null; overview: Row | null = null;
  activeId = ''; tab = 'Overview'; editing = false; edit: Row = {};
  viewMode:'cards'|'table'='cards';
  formKind=''; formData:Row={}; formRecordId=''; confirmMessage=''; confirmTask=''; confirmRecord:Row=null;
  reviewItem:Row=null; reviewDecision:'ACCEPT'|'REJECT'='ACCEPT'; replaceExisting=false;
  bulkOpen=false; bulkItems:Row[]=[]; bulkPreview:Row=null;
  offerings: Row[] = []; audiences: Row[] = []; locations: Row[] = []; markets: Row[] = [];
  documents: Row[] = []; sources: Row[] = []; suggestions: Row[] = []; revisions: Row[] = [];
  profileFields = ['business_description','mission','vision','background','founded_year','market_positioning','differentiators'];
  profileLabels: Record<string,string> = {business_description:'Business description',mission:'Mission',vision:'Vision',background:'Background',founded_year:'Founded year',market_positioning:'Market positioning',differentiators:'Differentiators'};
  constructor(){
    this.applyTheme(this.theme);
    this.syncSectionFromUrl(this.router?.url || '/company-contexts');
    this.router?.events.pipe(filter((e): e is NavigationEnd => e instanceof NavigationEnd)).subscribe((ev)=>{
      this.syncSectionFromUrl(ev.urlAfterRedirects);
      this.mobileNavOpen = false;
      this.changeDetector.detectChanges();
    });
    if(this.token){this.loadAccountShell();this.refresh();}
  }
  syncSectionFromUrl(url: string){
    if(url.startsWith('/reports')) this.activeSection = 'reports';
    else if(url.startsWith('/files')) this.activeSection = 'files';
    else if(url.startsWith('/admin')) this.activeSection = 'admin';
    else if(url.startsWith('/notifications')) this.activeSection = 'notifications';
    else if(url.startsWith('/profile')) this.activeSection = 'profile';
    else if(url.startsWith('/agents')) this.activeSection = 'agents';
    else if(url.startsWith('/research')) this.activeSection = 'research';
    else if(url.startsWith('/chat')) this.activeSection = 'chat';
    else if(url.startsWith('/competitor-discovery')) this.activeSection = 'discovery';
    else if(url.startsWith('/competitors')) this.activeSection = 'competitors';
    else this.activeSection = 'contexts';
  }
  setTheme(mode: ThemeMode){
    this.theme = mode;
    localStorage.setItem('misa_theme', mode);
    this.applyTheme(mode);
  }
  applyTheme(mode: ThemeMode){
    if(typeof document !== 'undefined'){
      document.documentElement.setAttribute('data-theme', mode);
    }
  }
  navigateTo(section: 'contexts' | 'discovery' | 'competitors' | 'chat' | 'research' | 'agents' | 'reports' | 'files' | 'admin' | 'notifications' | 'profile'){
    this.activeSection = section;
    this.mobileNavOpen = false;
    const target = section === 'research' ? '/research'
      : section === 'agents' ? '/agents'
      : section === 'chat' ? '/chat'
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
  loadAccountShell(){
    this.call('GET','/me/profile').subscribe({next:p=>{this.currentRole=p.user_role;if(p.preferences?.theme){this.theme=p.preferences.theme;localStorage.setItem('misa_theme',this.theme);this.applyTheme(this.theme);}const landing=p.preferences?.default_landing_page;const url=this.router?.url||'/';if(landing&&landing!=='/company-contexts'&&(url==='/'||url==='/company-contexts'))this.router?.navigateByUrl(landing);this.changeDetector.detectChanges();},error:e=>this.fail(e)});
    this.call('GET','/notifications/unread-count').subscribe({next:r=>{this.unreadNotifications=r.unread_count||0;},error:e=>this.fail(e)});
  }
  toggleNotifications(){
    this.notificationOpen=!this.notificationOpen;
    if(this.notificationOpen)this.call('GET','/notifications',undefined,'?limit=8').subscribe({next:r=>{this.notifications=r;this.changeDetector.detectChanges();},error:e=>this.fail(e)});
  }
  openNotification(item:Row){
    if(!item.read_at)this.call('POST',`/notifications/${item.id}/read`,{}).subscribe({next:()=>{item.read_at=new Date().toISOString();this.unreadNotifications=Math.max(0,this.unreadNotifications-1);},error:e=>this.fail(e)});
    this.notificationOpen=false;
    this.navigateTo('notifications');
  }
  headers(){ return new HttpHeaders({Authorization:`Bearer ${this.token}`}); }
  call(method:string,path:string,body?:any,query=''){ return this.http.request<any>(method,`${this.api}${path}${query}`,{headers:this.headers(),body}); }
  msg(text:string){ this.notice=text; this.changeDetector.detectChanges(); setTimeout(()=>{this.notice='';this.changeDetector.detectChanges();},3500); }
  fail(e:any){ this.error=e?.error?.detail?.message || e?.error?.detail || e?.message || 'Request failed'; this.changeDetector.detectChanges(); setTimeout(()=>{this.error='';this.changeDetector.detectChanges();},6000); }
  login(){this.busy=true;this.error='';this.http.post<any>(`${this.api}/auth/login`,{login_id:this.loginId,password:this.password}).subscribe({next:r=>{this.token=r.access_token;sessionStorage.setItem('misa_token',this.token);this.password='';this.changeDetector.detectChanges();this.loadAccountShell();this.refresh();},error:e=>{this.busy=false;this.fail(e);},complete:()=>{this.busy=false;this.changeDetector.detectChanges();}});}
  logout(){this.token='';this.currentRole='';this.unreadNotifications=0;this.notifications=[];sessionStorage.removeItem('misa_token');this.contexts=[];this.selected=null;}
  refresh(){this.call('GET','/company-contexts',undefined,this.search?`?search=${encodeURIComponent(this.search)}`:'').subscribe({next:r=>{this.contexts=r;this.changeDetector.detectChanges();this.call('GET','/me/preferences').subscribe({next:p=>{this.activeId=p.active_company_context_id||'';if(this.activeId)this.open(this.activeId);this.changeDetector.detectChanges();},error:e=>this.fail(e)});},error:e=>this.fail(e)});}
  createContext(){this.openForm('context');}
  openForm(kind:string,record:Row={}){this.formKind=kind;this.formRecordId=record.id||'';this.formData={...record};}
  closeForm(){this.formKind='';this.formData={};this.formRecordId='';}
  submitForm(){const kind=this.formKind,c=this.selected,id=c?.id;let path='',method='POST',payload:Row={...this.formData};if(kind==='context'){path='/company-contexts';payload={name:payload.name};}
    else if(kind==='source'){path=`/company-contexts/${id}/sources`;payload={source_url:payload.source_url,expected_context_version:c.version};}
    else {const routes:Record<string,string>={offering:'offerings',audience:'audience-segments',location:'locations',market:'markets'};path=`/company-contexts/${id}/${routes[kind]}`;method=this.formRecordId?'PATCH':'POST';if(this.formRecordId)path+=`/${this.formRecordId}`;payload={expected_context_version:c.version};const keys:Record<string,string[]>={offering:['offering_type','name','description','attributes'],audience:['name','customer_type','industry','country','state','city','needs','buying_factors','target_roles'],location:['country','state','city','notes','latitude','longitude'],market:['name','country','state','city','notes','latitude','longitude']};for(const key of keys[kind])payload[key]=this.formData[key];if(kind==='offering')payload.attributes=payload.attributes||{};if(kind==='audience'){payload.buying_factors=(payload.buying_factors||'').toString().split(',').map((x:string)=>x.trim()).filter(Boolean);payload.target_roles=(payload.target_roles||'').toString().split(',').map((x:string)=>x.trim()).filter(Boolean);}for(const key of ['latitude','longitude'])if(payload[key]==='')payload[key]=null;else if(payload[key]!=null)payload[key]=Number(payload[key]);}
    this.call(method,path,payload).subscribe({next:r=>{this.closeForm();this.msg(kind==='context'?'Company Context created':'Changes saved');if(!c){this.refresh();this.open(r.id);}else this.open(id);},error:e=>this.fail(e)});}
  open(id:string){this.call('GET',`/company-contexts/${id}`).subscribe({next:r=>{if(this.selected?.id!==id)this.tab='Overview';this.selected=r;this.edit={...r,profile:{...(r.profile||{})}};this.changeDetector.detectChanges();this.loadDetail();},error:e=>this.fail(e)});}
  setActive(id:string){this.call('PATCH','/me/preferences',{active_company_context_id:id}).subscribe({next:()=>{this.activeId=id;this.msg('Active Company Context saved');},error:e=>this.fail(e)});}
  loadDetail(){if(!this.selected)return;const id=this.selected.id;this.call('GET',`/company-contexts/${id}/overview`).subscribe({next:r=>this.overview=r,error:e=>this.fail(e)});
    this.call('GET',`/company-contexts/${id}/offerings`).subscribe({next:r=>{this.offerings=r;this.changeDetector.detectChanges();},error:e=>this.fail(e)});
    this.call('GET',`/company-contexts/${id}/audience-segments`).subscribe({next:r=>{this.audiences=r;this.changeDetector.detectChanges();},error:e=>this.fail(e)});
    this.call('GET',`/company-contexts/${id}/locations`).subscribe({next:r=>{this.locations=r;this.changeDetector.detectChanges();this.deferMapDraw();},error:e=>this.fail(e)});
    this.call('GET',`/company-contexts/${id}/markets`).subscribe({next:r=>{this.markets=r;this.changeDetector.detectChanges();this.deferMapDraw();},error:e=>this.fail(e)});
    const load=(key:string,path:string)=>this.call('GET',`/company-contexts/${id}/${path}`).subscribe({next:r=>{(this as any)[key]=r;this.changeDetector.detectChanges();},error:e=>this.fail(e)});
    load('documents','documents');load('sources','sources');load('suggestions','reader-suggestions');load('revisions','revisions');}
  ngAfterViewChecked(){if(this.tab==='Markets & Locations'&&this.mapHost&&!this.map)this.drawMap();}
  deferMapDraw(){if(this.map){this.map.remove();this.map=undefined;}setTimeout(()=>this.drawMap(),0);}
  drawMap(){if(!this.mapHost||this.map||this.mapModuleLoading)return;const host=this.mapHost.nativeElement;this.mapModuleLoading=true;import('leaflet').then(L=>{this.mapModuleLoading=false;if(!this.mapHost||this.mapHost.nativeElement!==host||this.tab!=='Markets & Locations')return;const points=[...this.locations.map((p:any)=>({...p,label:'Operating location'})),...this.markets.map((p:any)=>({...p,label:'Target market'}))].filter(p=>p.latitude!=null&&p.longitude!=null);if(!points.length)return;this.map=L.map(host,{scrollWheelZoom:false}).setView([points[0].latitude,points[0].longitude],points.length===1?11:5);L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'&copy; OpenStreetMap contributors'}).addTo(this.map);const bounds:L.LatLngExpression[]=[];for(const p of points){const point:L.LatLngExpression=[p.latitude,p.longitude];bounds.push(point);const popup = document.createElement('span');
      popup.textContent = `${p.label}: ${p.name || this.joinParts([p.city, p.state, p.country])}`;
      L.circleMarker(point, {radius: 8, color: p.label === 'Target market' ? '#3978e8' : '#7057d9', fillOpacity: .85})
        .addTo(this.map).bindPopup(popup);}if(points.length>1)this.map.fitBounds(L.latLngBounds(bounds),{padding:[24,24]});setTimeout(()=>this.map?.invalidateSize(),0);}).catch(error=>{this.mapModuleLoading=false;this.fail(error);});}
  saveInfo(){if(!this.selected)return;this.call('PATCH',`/company-contexts/${this.selected.id}`,{version:this.selected.version,name:this.edit.name,website:this.edit.website,industry:this.edit.industry,description:this.edit.description,profile:this.edit.profile}).subscribe({next:r=>{this.selected=r;this.editing=false;this.loadDetail();this.refresh();this.msg('Company information saved as a new revision');},error:e=>this.fail(e)});}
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
  previewBulk(){const decisions=this.bulkItems.map(s=>({suggestion_id:s.id,decision:s.decision,replace_existing:s.replace_existing}));this.call('POST',`/company-contexts/${this.selected.id}/reader-suggestions/bulk-preview`,{expected_context_version:this.selected.version,decisions}).subscribe({next:r=>this.bulkPreview=r,error:e=>this.fail(e)});}
  submitBulk(){const decisions=this.bulkItems.map(s=>({suggestion_id:s.id,decision:s.decision,replace_existing:s.replace_existing}));this.call('POST',`/company-contexts/${this.selected.id}/reader-suggestions/bulk-decision`,{expected_context_version:this.selected.version,decisions}).subscribe({next:r=>{this.bulkOpen=false;this.msg(`Reviewed ${r.accepted} accepted, ${r.rejected} rejected`);this.open(this.selected!.id);},error:e=>this.fail(e)});}
  restore(r:Row){this.confirmTask='restore';this.confirmRecord=r;this.confirmMessage=`Restore revision ${r.revision} as a new revision? Previous revisions will remain available.`;}
  performRestore(r:Row){this.call('POST',`/company-contexts/${this.selected.id}/restore`,{source_revision:r.revision,expected_context_version:this.selected.version}).subscribe({next:()=>{this.msg('Restored as a new revision');this.open(this.selected!.id);},error:e=>this.fail(e)});}
  tabTo(name:string){if(this.tab==='Markets & Locations'&&name!=='Markets & Locations'&&this.map){this.map.remove();this.map=undefined;}this.tab=name;setTimeout(()=>this.drawMap(),0);}
  joinParts(values:any[]){return values.filter((value:any)=>!!value).join(', ');}
  hasMapPoints(){return [...this.locations,...this.markets].some((item:any)=>item.latitude!=null&&item.longitude!=null);}
  itemsOf(type:'PRODUCT'|'SERVICE'){return this.offerings.filter(item=>item.offering_type===type);}
}
