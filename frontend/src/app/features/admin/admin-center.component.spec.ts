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
    const accounts = http.expectOne((req) =>
      req.url === 'http://localhost:8000/api/v1/accounts'
      && req.method === 'GET',
    );
    accounts.flush([]);
    fixture.detectChanges();
    expect(fixture.componentInstance.role).toBe('SUPER_ADMIN');
    expect(fixture.nativeElement.textContent).toContain('User management');
    http.verify();
  });
});
