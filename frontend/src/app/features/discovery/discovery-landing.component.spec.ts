import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { of, throwError } from 'rxjs';

import { ApiService } from '../../core/api.service';
import { DiscoveryLandingComponent } from './discovery-landing.component';

describe('DiscoveryLandingComponent', () => {
  const createDiscoverySession = vi.fn().mockReturnValue(of({ id: 'session-1' }));
  const api = {
    getDiscoveryProviderStatus: () => of({ research_focus_options: [] }),
    listContexts: vi.fn(() => of([])),
    listDiscoverySessions: () => of([]),
    getAvailableDiscoverySources: () => of({
      websites: [],
      documents: [],
      instagram_accounts: [],
      approved_competitors: [],
    }),
    listCompanyOfferings: vi.fn(() => of([])),
    createDiscoverySession,
  };

  beforeEach(async () => {
    createDiscoverySession.mockClear();
    api.listContexts.mockReset().mockReturnValue(of([]));
    api.listCompanyOfferings.mockReset().mockReturnValue(of([]));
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

  it('submits selected registered context products for product-wise discovery', () => {
    const product = { id: 'product-1', name: 'PatSeva', description: 'Cooperative banking software' };
    api.listContexts.mockReturnValue(of([{ id: 'context-1', name: 'Compserv Consultancy' }]));
    api.listCompanyOfferings.mockReturnValue(of([product]));

    const fixture = TestBed.createComponent(DiscoveryLandingComponent);
    const component = fixture.componentInstance;
    fixture.detectChanges();

    expect(component.availableSources.products).toEqual([product]);
    component.setDiscoveryMode('product');
    const router = TestBed.inject(Router);
    vi.spyOn(router, 'navigate').mockResolvedValue(true);
    component.createSession(false);

    expect(createDiscoverySession).toHaveBeenCalledWith(expect.objectContaining({
      company_context_id: 'context-1',
      selected_product_ids: ['product-1'],
      run_immediately: false,
    }));
  });

  it('formats structured API validation errors instead of showing object placeholders', () => {
    const product = { id: 'product-1', name: 'PatSeva', description: '' };
    api.listContexts.mockReturnValue(of([{ id: 'context-1', name: 'Compserv Consultancy' }]));
    api.listCompanyOfferings.mockReturnValue(of([product]));
    createDiscoverySession.mockReturnValue(throwError(() => ({
      error: {
        detail: [{ loc: ['body', 'selected_product_ids', 0], msg: 'Input should be a valid UUID' }],
      },
    })));

    const fixture = TestBed.createComponent(DiscoveryLandingComponent);
    const component = fixture.componentInstance;
    fixture.detectChanges();
    component.setDiscoveryMode('product');
    component.createSession(false);

    expect(component.error).toContain('selected_product_ids.0: Input should be a valid UUID');
    expect(component.error).not.toContain('[object Object]');
  });
});
