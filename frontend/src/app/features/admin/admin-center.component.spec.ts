import { SecurityComponent } from './security.component';
import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { ActivatedRoute, convertToParamMap } from '@angular/router';
import { AdminCenterComponent } from './admin-center.component';

describe('AdminCenterComponent', () => {
  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [AdminCenterComponent],
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        {
          provide: ActivatedRoute,
          useValue: { snapshot: { queryParamMap: convertToParamMap({}) } },
        },
      ],
    }).compileComponents();
  });

  it('loads profile role and starts the account section', () => {
    const fixture = TestBed.createComponent(AdminCenterComponent);
    const http = TestBed.inject(HttpTestingController);
    fixture.detectChanges();
    const profile = http.expectOne('http://localhost:8000/api/v1/me/profile');
    profile.flush({ user_id: 'u1', user_role: 'SUPER_ADMIN', login_id: 'root' });
    fixture.detectChanges();
    const accounts = http.expectOne((req) =>
      req.url === 'http://localhost:8000/api/v1/accounts/security'
      && req.method === 'GET',
    );
    accounts.flush({items:[],total:0,page:1,counts:{}});
    fixture.detectChanges();
    expect(fixture.componentInstance.role).toBe('SUPER_ADMIN');
    expect(fixture.nativeElement.textContent).toContain('User management');
    http.verify();
  });

  it('tests the server Graph token without sending a credential from the browser', () => {
    const fixture = TestBed.createComponent(AdminCenterComponent);
    const http = TestBed.inject(HttpTestingController);
    fixture.detectChanges();
    http.expectOne('http://localhost:8000/api/v1/me/profile')
      .flush({ user_id: 'u1', user_role: 'SUPER_ADMIN' });
    fixture.detectChanges();
    http.expectOne(req=>req.url.endsWith('/accounts/security')).flush({items:[],total:0,page:1,counts:{}});
    fixture.componentInstance.selectTab('integrations');
    http.expectOne('http://localhost:8000/api/v1/admin/integrations').flush([]);
    const path = 'http://localhost:8000/api/v1/admin/integrations/instagram/graph-token';
    http.expectOne(path).flush({ missing_settings: [], active_source: 'environment' });
    fixture.componentInstance.testGraphToken();
    const test = http.expectOne(path + '/test');
    expect(test.request.method).toBe('POST');
    expect(test.request.body).toEqual({});
    test.flush({ outcome: 'SUCCEEDED', message: 'Meta authorized @misa_business.' });
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('Instagram Graph API access token');
    expect(fixture.nativeElement.textContent).toContain('Meta authorized @misa_business.');
    http.verify();
  });

  it('renders structured validation errors as readable field messages', () => {
    const fixture = TestBed.createComponent(AdminCenterComponent);
    fixture.componentInstance['fail']({ error: { detail: [
      { loc: ['body', 'login_id'], msg: 'Already exists', type: 'value_error' },
      { loc: ['body', 'initial_password'], msg: 'Too short', type: 'value_error' },
    ] } });
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('login_id: Already exists; initial_password: Too short');
    expect(fixture.nativeElement.textContent).not.toContain('[object Object]');
  });

  it('renders object shaped API error details without coercing them to object text', () => {
    const fixture = TestBed.createComponent(AdminCenterComponent);
    fixture.componentInstance['fail']({ error: { detail: { message: 'Account service is unavailable' } } });
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('Account service is unavailable');
    expect(fixture.nativeElement.textContent).not.toContain('[object Object]');
  });

  it.each(['ADMIN','USER'])('requests server credentials for %s and clears them on close', role=>{
    const fixture=TestBed.createComponent(SecurityComponent);
    const component=fixture.componentInstance;
    const http=TestBed.inject(HttpTestingController);
    component.role='SUPER_ADMIN';
    component.draft={username:'New account',login_id:'new-account',user_role:role,hours:24};
    component.create();
    const req=http.expectOne('http://localhost:8000/api/v1/accounts');
    expect(req.request.method).toBe('POST');
    expect(req.request.body).toEqual({username:'New account',login_id:'new-account',user_role:role,hours:24});
    req.flush({login_id:'new-account',temporary_password:'test-only-value'});
    expect(component.panel).toBe('issued');
    expect(component.reveal).toBe(false);
    component.saved=true;
    component.close();
    expect(component.issued).toBeNull();
    http.expectOne(r=>r.url.endsWith('/accounts/security')).flush({items:[],total:0,page:1,counts:{}});
    http.verify();
  });
});
