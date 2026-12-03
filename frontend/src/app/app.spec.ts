import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { App } from './app';

describe('App', () => {
  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [App],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    })
      .compileComponents();
  });

  it('should create the app', () => {
    const fixture = TestBed.createComponent(App);
    const app = fixture.componentInstance;
    expect(app).toBeTruthy();
  });

  it('should render the provisioned-account sign-in form', async () => {
    const fixture = TestBed.createComponent(App);
    await fixture.whenStable();
    const compiled = fixture.nativeElement as HTMLElement;
    expect(compiled.querySelector('h1')?.textContent).toContain('Welcome back');
    expect(compiled.querySelector('input[name="loginId"]')).toBeTruthy();
  });

  it('opens the simple Company Context form with only a required name', async () => {
    const fixture = TestBed.createComponent(App);
    fixture.componentInstance.token = 'test-session';
    fixture.componentInstance.createContext();
    fixture.detectChanges();
    const compiled = fixture.nativeElement as HTMLElement;
    expect(compiled.textContent).toContain('New Company Context');
    expect(compiled.querySelector('input[name="name"]')?.hasAttribute('required')).toBe(true);
    expect(compiled.querySelector('input[name="website"]')).toBeNull();
  });

  it('clears the loading state and shows an error after invalid login', () => {
    const fixture = TestBed.createComponent(App);
    const app = fixture.componentInstance;
    const http = TestBed.inject(HttpTestingController);
    app.loginId = 'bad-user';
    app.password = 'bad-password';
    app.login();
    expect(app.busy).toBe(true);
    http.expectOne('http://localhost:8000/api/v1/auth/login').flush(
      { detail: 'Invalid login ID or password' },
      { status: 401, statusText: 'Unauthorized' },
    );
    fixture.detectChanges();
    expect(app.busy).toBe(false);
    expect(fixture.nativeElement.textContent).toContain('Invalid login ID or password');
    http.verify();
  });

  it('uses the API revision field for restore confirmation and request', () => {
    const fixture = TestBed.createComponent(App);
    const app = fixture.componentInstance;
    const http = TestBed.inject(HttpTestingController);
    app.selected = { id: 'ctx-1', version: 9 };
    const revision = { id: 'rev-1', revision: 1 };
    app.restore(revision);
    expect(app.confirmMessage).toContain('Restore revision 1');
    app.performRestore(revision);
    const req = http.expectOne('http://localhost:8000/api/v1/company-contexts/ctx-1/restore');
    expect(req.request.body).toEqual({ source_revision: 1, expected_context_version: 9 });
    req.flush({ restored_from_revision: 1, new_revision: 10, context: { id: 'ctx-1' } });
    http.expectOne('http://localhost:8000/api/v1/company-contexts/ctx-1').flush({ id: 'ctx-1', version: 10 });
    http.match((r) => r.url.includes('/overview') || r.url.includes('/offerings') || r.url.includes('/audience-segments') || r.url.includes('/locations') || r.url.includes('/markets') || r.url.includes('/documents') || r.url.includes('/sources') || r.url.includes('/reader-suggestions') || r.url.includes('/revisions')).forEach((r) => r.flush([]));
    http.verify();
  });
});
