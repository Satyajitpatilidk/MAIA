import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { of } from 'rxjs';

import { ApiService } from '../../core/api.service';
import { CompetitorDirectoryComponent } from './competitor-directory.component';

describe('CompetitorDirectoryComponent', () => {
  const createCompetitor = vi.fn().mockReturnValue(of({ id: 'competitor-1' }));
  const api = {
    listContexts: () => of([]),
    listCompetitorDirectory: () => of({ items: [], total: 0, page: 1, total_pages: 1 }),
    createCompetitor,
  };

  beforeEach(async () => {
    createCompetitor.mockClear();
    await TestBed.configureTestingModule({
      imports: [CompetitorDirectoryComponent],
      providers: [
        provideRouter([]),
        { provide: ApiService, useValue: api },
      ],
    }).compileComponents();
  });

  it('accepts a bare website domain and submits it with HTTPS', () => {
    const fixture = TestBed.createComponent(CompetitorDirectoryComponent);
    const component = fixture.componentInstance;
    fixture.detectChanges();
    component.openCreateModal();
    component.form.name = 'Acme Systems';
    component.form.website = 'acme.example';

    component.saveCompetitor();

    expect(createCompetitor).toHaveBeenCalledWith(expect.objectContaining({
      name: 'Acme Systems',
      website: 'https://acme.example',
    }));
  });
});
