import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { of } from 'rxjs';

import { ApiService } from '../../core/api.service';
import { DiscoveryLandingComponent } from './discovery-landing.component';

describe('DiscoveryLandingComponent', () => {
  const createDiscoverySession = vi.fn().mockReturnValue(of({ id: 'session-1' }));
  const api = {
    getDiscoveryProviderStatus: () => of({ research_focus_options: [] }),
    listContexts: () => of([]),
    listDiscoverySessions: () => of([]),
    getAvailableDiscoverySources: () => of({
      websites: [],
      documents: [],
      instagram_accounts: [],
      approved_competitors: [],
    }),
    createDiscoverySession,
  };

  beforeEach(async () => {
    createDiscoverySession.mockClear();
    await TestBed.configureTestingModule({
      imports: [DiscoveryLandingComponent],
      providers: [
        provideRouter([]),
        { provide: ApiService, useValue: api },
      ],
    }).compileComponents();
  });

  it('defaults to India and clears a city when its state changes', () => {
    const fixture = TestBed.createComponent(DiscoveryLandingComponent);
    const component = fixture.componentInstance;
    fixture.detectChanges();

    expect(component.country).toBe('India');
    component.state = 'Maharashtra';
    component.city = 'Pune';

    component.changeState('Gujarat');

    expect(component.city).toBe('');
    expect(component.availableCities).toContain('Ahmedabad');
    expect(component.availableCities).not.toContain('Pune');
  });

  it('normalizes and includes the primary and additional websites in a discovery request', () => {
    const fixture = TestBed.createComponent(DiscoveryLandingComponent);
    const component = fixture.componentInstance;
    fixture.detectChanges();
    component.entryMode = 'independent';
    component.seedCompanyName = 'Acme Systems';
    component.seedWebsite = 'acme.example';
    component.state = 'Maharashtra';
    component.city = 'Pune';
    component.customUrlInput = 'acme.example/products';
    component.addCustomUrl();
    const configToggle = Array.from(
      (fixture.nativeElement as HTMLElement).querySelectorAll('button'),
    ).find((button) => button.textContent?.includes('New Discovery'));
    expect(configToggle).toBeDefined();
    configToggle?.click();
    fixture.detectChanges();

    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Primary company website:');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('https://acme.example');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Additional approved websites');

    const router = TestBed.inject(Router);
    const navigate = vi.spyOn(router, 'navigate').mockResolvedValue(true);
    component.createSession(false);

    expect(createDiscoverySession).toHaveBeenCalledWith(expect.objectContaining({
      seed_website: 'https://acme.example',
      geography: {
        city: 'Pune',
        state: 'Maharashtra',
        country: 'India',
      },
      permitted_sources: expect.objectContaining({
        categories: ['websites'],
        approved_urls: ['https://acme.example', 'https://acme.example/products'],
      }),
      run_immediately: false,
    }));
    expect(navigate).toHaveBeenCalledWith(['/competitor-discovery', 'session-1']);
  });
});
