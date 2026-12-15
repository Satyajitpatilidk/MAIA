import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, provideRouter, convertToParamMap } from '@angular/router';
import { of } from 'rxjs';
import { ApiService } from '../../core/api.service';
import { ExplorerComponent } from './explorer.component';

describe('Website Explorer', () => {
  const home = 'https://example.com/';
  const request = vi.fn();
  beforeEach(async () => {
    request.mockReset();
    request.mockReturnValue(of({website:home, pages:[], approved:[], reports:[], history:[]}));
    await TestBed.configureTestingModule({
      imports:[ExplorerComponent],
      providers:[provideRouter([]), {provide:ActivatedRoute,useValue:{snapshot:{paramMap:convertToParamMap({id:'c1'})}}},
        {provide:ApiService,useValue:{request}}]
    }).compileComponents();
  });
  it('waits for explicit landing page approval', () => {
    const fixture = TestBed.createComponent(ExplorerComponent);
    fixture.detectChanges();
    expect(request).toHaveBeenCalledTimes(1);
    fixture.nativeElement.querySelector('.primary').click();
    expect(request).toHaveBeenCalledWith('POST','/competitors/c1/website-intelligence/batches',
      {urls:[home],approve:true,refresh:false,safe_http:false});
  });
  it('restores the tree, collapses branches and approves only selected links', () => {
    const root = {label:'Home',url:home,parents:[] as string[],depth:0,status:'Collected',versions:[{id:'first'}]};
    const child = {...root,label:'Pricing',url:home+'pricing',depth:1,parents:[home],status:'Discovered',versions:[] as typeof root.versions};
    request.mockReturnValue(of({website:home,pages:[root,child],reports:[],history:[],approved:[]}));
    const fixture = TestBed.createComponent(ExplorerComponent);
    const component = fixture.componentInstance;
    fixture.detectChanges();
    expect(component.visible.length).toBe(2);
    component.toggle(component.collapsed,home);
    expect(component.visible.length).toBe(1);
    component.tree=false;
    component.search='pricing';
    component.pick();
    expect(request).toHaveBeenCalledTimes(1);
    component.crawl();
    expect(request).toHaveBeenCalledWith('POST',expect.any(String),expect.objectContaining({urls:[child.url]}));
  });
  it('shows changed versions and only schedules a page on request', () => {
    const page = {label:'Pricing',url:home,parents:[] as string[],depth:0,status:'Collected',category:'Pricing',
      zone:'body',error:'',versions:[{id:'v2',delta:{added:['New offer'],removed:['Old offer']},headings:['Pricing']}]};
    request.mockReturnValue(of({website:home,pages:[page],reports:[],history:[],approved:[home]}));
    const fixture = TestBed.createComponent(ExplorerComponent);
    fixture.detectChanges();
    const component = fixture.componentInstance;
    component.showChanges = true;
    component.open(page);
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('New offer');
    expect(fixture.nativeElement.textContent).toContain('Old offer');
    expect(request).toHaveBeenCalledTimes(2);
    component.schedule(page,'7');
    expect(request).toHaveBeenCalledWith('POST','/competitors/c1/website-intelligence/schedule',{url:home,days:7});
    component.schedule(page,'0');
    expect(request).toHaveBeenCalledWith('POST','/competitors/c1/website-intelligence/schedule',{url:home,days:0});
  });
  it('uses the own company workflow and reviews a missing field without a crawl', () => {
    TestBed.inject(ActivatedRoute).snapshot.data = {ownCompany:true};
    request.mockReturnValue(of({website:home, pages:[{url:home+'pricing',label:'Pricing',parents:[],depth:1,versions:[]}],
      coverage:{percent:0,total:13,missing:['pricing']},approved:[],reports:[],history:[]}));
    const fixture = TestBed.createComponent(ExplorerComponent);
    fixture.detectChanges();
    const c = fixture.componentInstance;
    expect(request).toHaveBeenCalledWith('GET','/company-contexts/c1/website-intelligence');
    expect(fixture.nativeElement.textContent).toContain('OUR COMPANY');
    fixture.nativeElement.querySelectorAll('nav button')[3].click();
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('1 of 13 fields need evidence');
    c.analyzeGaps();
    expect(request).toHaveBeenCalledWith('POST','/company-contexts/c1/website-intelligence/research',
      {mode:'gaps',goal:c.goal,urls:[home+'pricing']});
    expect(c.tab).toBe('AI insights');
    expect(c.canSave({field:'pricing'})).toBe(false);
  });

  it('keeps stale evidence out of profile actions', () => {
    request.mockReturnValue(of({website:home,pages:[],history:[],approved:[],reports:[{
      id:'r',mode:'analyze',items:[{field:'mission',url:home,quote:'Old mission statement',stale:true}]}]}));
    const fixture = TestBed.createComponent(ExplorerComponent);
    fixture.detectChanges();
    fixture.nativeElement.querySelectorAll('nav button')[2].click();
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('Source changed');
    expect(fixture.nativeElement.textContent).not.toContain('Accept as evidence');
  });
});
