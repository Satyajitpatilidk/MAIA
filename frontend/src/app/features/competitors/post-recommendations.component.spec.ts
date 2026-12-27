import { AccountStorage } from '../../core/account-storage';
import { TestBed } from '@angular/core/testing';
import { of, throwError } from 'rxjs';
import { ApiService } from '../../core/api.service';
import { PostRecommendationsComponent } from './post-recommendations.component';

it('sends only selected sources after deliberate generation and renders the cited brief', async () => {
  const path='/company-contexts/ours/website-intelligence/posts';
  const request=vi.fn().mockReturnValueOnce(of({
    sources:{a:{group:'Company profile',label:'Industry',text:'ERP',own:true,private:true},
      b:{group:'Competitor evidence',label:'Example',text:'Services',own:false,private:false}},
    notes:[],runs:[]
  })).mockReturnValueOnce(of({id:'1',platform:'Instagram',at:100,items:[
    {title:'Inventory checklist', claims:[{field:'caption',status:'VERIFIED',source_id:'a',quote:'ERP',text:'Try this process.',reason:'Test evidence'}],
      corrections:[{field:'hook',status:'PARTIAL',reason:'Missing context',replacement:'One question'}],source_ids:['a','b'],caption:'Try this process.',hook:'One question',cta:'Tell us',rationale:'Internal rationale'}]}));
  await TestBed.configureTestingModule({imports:[PostRecommendationsComponent],
    providers:[{provide:ApiService,useValue:{request}}]}).compileComponents();
  TestBed.inject(AccountStorage).identify('qa-user');
  const fixture=TestBed.createComponent(PostRecommendationsComponent);
  fixture.componentInstance.brandMode=false; // Exercise the existing evidence-only flow.
  fixture.componentRef.setInput('contextId','ours');
  fixture.componentRef.setInput('company','Us');
  fixture.detectChanges();
  const c=fixture.componentInstance;
  expect(request).toHaveBeenCalledWith('GET',path);
  c.goal = 'ERP services';
  c.suggest();
  expect(c.suggestions?.map(item=>item.id)).toEqual(['a','b']);
  expect([...c.selected]).toEqual(['b']);
  c.generate();
  expect(request).toHaveBeenCalledTimes(1);
  c.platform='Instagram';
  c.toggle(['a'],true);
  c.generate();
  expect(request).toHaveBeenCalledWith('POST',path,{request_id:expect.any(String),platform:'Instagram',goal:c.goal,source_ids:['b','a']});
  fixture.detectChanges();
  expect(fixture.nativeElement.textContent).toContain('Inventory checklist');
  expect(fixture.nativeElement.textContent).toContain('Supporting sources (2)');
  expect(fixture.nativeElement.textContent).toContain('Approve and copy');
  expect(fixture.nativeElement.textContent).toContain('Partially supported');
  expect(fixture.nativeElement.textContent).toContain('Verified');
  const writeText=vi.fn().mockResolvedValue(undefined);
  vi.stubGlobal('navigator',{clipboard:{writeText}});
  try {
    const idea=c.active!.items[0];
    request.mockReturnValueOnce(of({verdict:'useful'}));
    c.feedback(idea,'useful');
    expect(idea.feedback).toBe('useful');
    expect(request).toHaveBeenLastCalledWith('POST',path+'/1/items/0/feedback',{verdict:'useful'});
    request.mockReturnValueOnce(throwError(()=>({status:503})));
    await c.copy(idea);
    expect(writeText).not.toHaveBeenCalled();
    expect(c.error).toContain('Nothing copied');
    request.mockReturnValueOnce(of({text:'One question\n\nTry this process.\n\nTell us'}));
    await c.copy(idea);
    expect(request).toHaveBeenLastCalledWith('POST',path+'/1/items/0/copy',{approve:true});
    expect(writeText).toHaveBeenCalledWith('One question\n\nTry this process.\n\nTell us');
    request.mockReturnValueOnce(throwError(()=>({status:409,error:{detail:'Permission withdrawn'}})));
    await c.copy(idea);
    expect(writeText).toHaveBeenCalledTimes(1);
    expect(c.issue(idea)).toBe('Permission withdrawn');
  } finally { vi.unstubAllGlobals(); }
});

it('respects source choices across reloads and flags unavailable draft references', async () => {
  const source={group:'Website checks',label:'Site',text:'ERP',own:true,private:false};
  const request=vi.fn().mockReturnValueOnce(of({sources:{a:source,b:source},notes:[],runs:[]}))
    .mockReturnValueOnce(of({sources:{a:source,c:source},notes:[],runs:[
      {id:'old',platform:'LinkedIn',at:100,items:[{title:'Check',source_ids:['b'],caption:'Old'}]}]}));
  await TestBed.configureTestingModule({imports:[PostRecommendationsComponent],
    providers:[{provide:ApiService,useValue:{request}}]}).compileComponents();
  TestBed.inject(AccountStorage).identify('qa-user');
  const fixture=TestBed.createComponent(PostRecommendationsComponent);
  fixture.componentInstance.brandMode=false; // Exercise the existing evidence-only flow.
  fixture.componentRef.setInput('contextId','ours');
  fixture.componentRef.setInput('company','Us');
  fixture.detectChanges();
  const c=fixture.componentInstance;
  c.toggle(['a'],false);
  c.load();
  fixture.detectChanges();
  expect([...c.selected]).toEqual([]);
  expect(fixture.nativeElement.querySelector('aside button').disabled).toBe(true);
});

it('recovers an interrupted request without submitting another generation', async () => {
  const id='saved-request';
  sessionStorage.setItem('misa-post-request/ours',id);
  const request=vi.fn().mockReturnValueOnce(of({sources:{},notes:[],pending:[id],runs:[]}))
    .mockReturnValueOnce(of({sources:{},notes:[],pending:[],runs:[{id,items:[],platform:'LinkedIn'}]}));
  await TestBed.configureTestingModule({imports:[PostRecommendationsComponent],
    providers:[{provide:ApiService,useValue:{request}}]}).compileComponents();
  TestBed.inject(AccountStorage).identify('qa-user');
  const fixture=TestBed.createComponent(PostRecommendationsComponent);
  fixture.componentInstance.brandMode=false; // Exercise the existing evidence-only flow.
  fixture.componentRef.setInput('contextId','ours');
  fixture.componentRef.setInput('company','Us');
  fixture.detectChanges();
  const c=fixture.componentInstance;
  expect(c.recovering).toBe(true);
  expect(sessionStorage.getItem('misa.account/qa-user/misa-post-request/ours')).toBe(id);
  c.load();
  expect(c.active?.id).toBe(id);
  expect(c.recovering).toBe(false);
  expect(sessionStorage.getItem('misa-post-request/ours')).toBeNull();
  expect(sessionStorage.getItem('misa.account/qa-user/misa-post-request/ours')).toBeNull();
  expect(request.mock.calls.map(x=>x[0])).toEqual(['GET','GET']);
});
