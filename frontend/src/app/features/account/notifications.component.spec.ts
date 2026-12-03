import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { NotificationsComponent } from './notifications.component';

describe('NotificationsComponent', () => {
  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [NotificationsComponent],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    }).compileComponents();
  });

  it('loads private notifications and applies filters', async () => {
    const fixture = TestBed.createComponent(NotificationsComponent);
    const http = TestBed.inject(HttpTestingController);
    fixture.detectChanges();
    const request = http.expectOne((req) =>
      req.url === 'http://localhost:8000/api/v1/notifications',
    );
    expect(request.request.params.get('unread_only')).toBe('false');
    request.flush([{ id: 'n1', title: 'Research complete', category: 'research_update', created_at: '2026-12-01T00:00:00Z', read_at: null }]);
    await fixture.whenStable();
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('Research complete');
    http.verify();
  });
});
