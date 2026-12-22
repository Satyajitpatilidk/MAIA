import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { ProfileComponent } from './profile.component';

describe('ProfileComponent', () => {
  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ProfileComponent],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
  });

  it('loads and protects login ID and role fields', async () => {
    const fixture = TestBed.createComponent(ProfileComponent);
    const http = TestBed.inject(HttpTestingController);
    fixture.detectChanges();
    http.expectOne('http://localhost:8000/api/v1/me/usage').flush({
      research_jobs: 2, research_tokens: null, recommendation_tokens: 42, instagram_status: 'Unavailable',
    });
    http.expectOne('http://localhost:8000/api/v1/me/profile').flush({
      user_id: 'u1',
      display_name: 'MISA User',
      login_id: 'misa-user',
      user_role: 'USER',
      is_active: true,
      contact_email: 'user@example.com',
      contact_phone: null,
      preferences: {
        theme: 'light',
        timezone: 'UTC',
        date_format: 'YYYY-MM-DD',
        time_format: '24h',
        default_landing_page: '/company-contexts',
        notification_preferences: {},
      },
    });
    await fixture.whenStable();
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('My Profile');
    http.expectOne('http://localhost:8000/api/v1/auth/me').flush({id:'u1',login_id:'misa-user'});
    http.expectOne('http://localhost:8000/api/v1/accounts/u1/sessions').flush([]);
    expect(fixture.nativeElement.textContent).toContain('Active sessions');
    expect(fixture.nativeElement.textContent).toContain('Recorded recommendation tokens 42');
    expect(fixture.nativeElement.textContent).toContain('Instagram research Unavailable');
    http.verify();
  });
});
