import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { of } from 'rxjs';

import { ApiService } from '../../core/api.service';
import { CompetitorDirectoryComponent } from './competitor-directory.component';

describe('CompetitorDirectoryComponent', () => {
  const createCompetitor = vi.fn().mockReturnValue(of({ id: 'competitor-1' }));
  const updateCompetitor = vi.fn().mockReturnValue(of({ id: 'competitor-1' }));
  let directoryResponse: any;
  const api = {
    listContexts: () => of([]),
    listCompetitorDirectory: () => of(directoryResponse),
    createCompetitor,
    updateCompetitor,
  };

  beforeEach(async () => {
    createCompetitor.mockClear();
    updateCompetitor.mockClear();
    directoryResponse = { items: [], total: 0, page: 1, total_pages: 1 };
    await TestBed.configureTestingModule({
      imports: [CompetitorDirectoryComponent],
      providers: [
        provideRouter([]),
        { provide: ApiService, useValue: api },
      ],
    }).compileComponents();
  });

  it('keeps the original page title while showing the matching brand', () => {
    const c = TestBed.createComponent(CompetitorDirectoryComponent).componentInstance;
    const item = {name:'Kinetic ERP | Production Management | Epicor',website:'https://www.epicor.com/en/products/'};
    expect(c.displayName(item)).toBe('Epicor');
    expect(item.name).toContain('Kinetic ERP');
    expect(c.displayName({name:'Example Solutions'})).toBe('Example Solutions');
  });

  it('accepts a bare website domain and submits it with HTTPS', () => {
    const fixture = TestBed.createComponent(CompetitorDirectoryComponent);
    const component = fixture.componentInstance;
    fixture.detectChanges();
    component.openCreateModal();
    component.form.name = 'Acme Systems';
    component.form.website = 'acme.example';
    component.form.instagram_username = '@Acme_ERP';

    component.saveCompetitor();

    expect(createCompetitor).toHaveBeenCalledWith(expect.objectContaining({
      name: 'Acme Systems',
      website: 'https://acme.example',
      profile: { instagram_username: 'Acme_ERP' },
    }));
  });

  it('loads and saves a competitor Instagram handle in its profile', () => {
    const fixture = TestBed.createComponent(CompetitorDirectoryComponent);
    const component = fixture.componentInstance;
    fixture.detectChanges();
    component.openEditModal({
      id: 'competitor-7', name: 'Northwind', profile: { instagram_username: 'northwind_co' },
    });

    expect(component.form.instagram_username).toBe('northwind_co');
    component.saveCompetitor();

    expect(updateCompetitor).toHaveBeenCalledWith('competitor-7', expect.objectContaining({
      profile: { instagram_username: 'northwind_co' },
    }));
  });

  it('shows competitor-specific Instagram, Crawler, and LinkedIn links in the directory', () => {
    directoryResponse = {
      items: [{
        id: 'competitor-7', name: 'Northwind', classification: 'DIRECT',
        geographic_tier: 'GLOBAL', website: 'https://northwind.example',
        location: null, industry: 'Software', product_service_overlap: [],
        created_at: '2026-12-07T00:00:00Z', last_researched_at: null,
      }],
      total: 1, page: 1, total_pages: 1,
    };
    const fixture = TestBed.createComponent(CompetitorDirectoryComponent);
    fixture.detectChanges();

    const links = Array.from((fixture.nativeElement as HTMLElement).querySelectorAll('a[aria-label]'));
    expect(links.map((link) => link.getAttribute('aria-label'))).toContain('Open Instagram agent for Northwind');
    expect(links.map((link) => link.getAttribute('aria-label'))).toContain('Run Web Crawler for Northwind');
    expect(links.map((link) => link.getAttribute('aria-label'))).toContain('Analyze LinkedIn screenshots for Northwind');
    expect(links.some((link) => link.getAttribute('href')?.includes('agent=instagram'))).toBe(true);
    expect(links.some((link) => link.getAttribute('href')?.includes('/competitors/competitor-7/website-intelligence'))).toBe(true);
    expect(links.some((link) => link.getAttribute('href')?.includes('/competitors/competitor-7/linkedin'))).toBe(true);

    fixture.componentInstance.viewMode = 'cards';
    fixture.detectChanges();
    const cardActions = Array.from((fixture.nativeElement as HTMLElement).querySelectorAll('a[aria-label]'));
    expect(cardActions.map((link) => link.getAttribute('aria-label'))).toContain('Open Instagram agent for Northwind');
    expect(cardActions.map((link) => link.getAttribute('aria-label'))).toContain('Run Web Crawler for Northwind');
    expect(cardActions.map((link) => link.getAttribute('aria-label'))).toContain('Analyze LinkedIn screenshots for Northwind');
  });
});
