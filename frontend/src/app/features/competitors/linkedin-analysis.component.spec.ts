import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, convertToParamMap, provideRouter } from '@angular/router';
import { of, throwError } from 'rxjs';
import { ApiService } from '../../core/api.service';
import { LinkedInAnalysisComponent } from './linkedin-analysis.component';

describe('LinkedIn screenshot intake', () => {
  const api = {
    getCompetitorProfile: () => of({competitor:{name:'Example'}}),
    listLinkedInAnalyses: vi.fn(),
    createLinkedInAnalysis: vi.fn(),
  };
  beforeEach(async () => {
    api.listLinkedInAnalyses.mockReset().mockReturnValue(of([]));
    api.createLinkedInAnalysis.mockReset().mockReturnValue(of({id:'test',status:'QUEUED'}));
    await TestBed.configureTestingModule({imports:[LinkedInAnalysisComponent],
      providers:[provideRouter([]),{provide:ApiService,useValue:api},
        {provide:ActivatedRoute,useValue:{snapshot:{paramMap:convertToParamMap({id:'rival'})}}}]}).compileComponents();
  });
  it('sends the file bytes in chosen order, independently of the local preview URLs',async () => {
    const fixture=TestBed.createComponent(LinkedInAnalysisComponent);
    fixture.detectChanges();
    const c=fixture.componentInstance;
    c.screenshots=['one','two'].map(t=>({file:new File([t],t+'.png',{type:'image/png'}),preview:'blob:'+t}));
    c.moveScreenshot(1,-1);
    await c.submitAnalysis();
    expect(api.createLinkedInAnalysis.mock.calls[0][1].images.map((i:any)=>i.data_base64)).toEqual(['dHdv','b25l']);
    c.screenshots=[];
  });
  it('shows the retention window even before the first screenshot',()=>{
    api.listLinkedInAnalyses.mockReturnValue(of({items:[],retention_days:7}));
    const fixture=TestBed.createComponent(LinkedInAnalysisComponent);
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('expire after 7 days');
    expect(fixture.nativeElement.querySelector('input[type=file]')).toBeTruthy();
  });
  it('opens the matched company profile and posts in new tabs',()=>{
    vi.spyOn(api,'getCompetitorProfile').mockReturnValueOnce(of({competitor:{name:'Example'},
      social_media:{linkedin_company:{url:'https://www.linkedin.com/company/example/',source:'domain'}}}));
    const fixture=TestBed.createComponent(LinkedInAnalysisComponent);
    fixture.detectChanges();
    const links=fixture.nativeElement.querySelectorAll('.profile-link a');
    expect(links[0].href).toBe('https://www.linkedin.com/company/example/');
    expect(links[1].href).toBe('https://www.linkedin.com/company/example/posts/');
    expect(links[1].target).toBe('_blank');
  });
  it('explains unavailable storage before upload',()=>{
    api.listLinkedInAnalyses.mockReturnValue(throwError(()=>({status:503,error:{detail:'Screenshot storage unavailable'}})));
    const fixture=TestBed.createComponent(LinkedInAnalysisComponent);
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('Screenshot storage unavailable');
    expect(fixture.nativeElement.querySelector('input[type=file]')).toBeNull();
  });
});
