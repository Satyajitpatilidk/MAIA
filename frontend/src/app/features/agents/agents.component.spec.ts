import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { of } from 'rxjs';

import { ApiService } from '../../core/api.service';
import { AgentsComponent } from './agents.component';

describe('AgentsComponent', () => {
  const runResearchAgent = vi.fn().mockReturnValue(of({ id: 'job-1' }));
  const api = {
    listResearchAgents: () => of([{
      name: 'reader',
      responsibility: 'Read selected approved research sources.',
      available: true,
      optional: false,
      dependencies: [],
      timeout_seconds: 30,
      max_retries: 1,
      independent_run_supported: true,
    }]),
    getResearchOptions: () => of({
      company_contexts: [{ id: 'context-1', name: 'Acme' }],
      sources: [],
      competitors: [{ id: 'competitor-1', name: 'Northwind' }],
      research_focus: [{ key: 'Market positioning', label: 'Market positioning' }],
    }),
    runResearchAgent,
  };

  beforeEach(async () => {
    runResearchAgent.mockClear();
    await TestBed.configureTestingModule({
      imports: [AgentsComponent],
      providers: [
        provideRouter([]),
        { provide: ApiService, useValue: api },
      ],
    }).compileComponents();
  });

  it('shows registered agents and allows supported agents to be selected', () => {
    const fixture = TestBed.createComponent(AgentsComponent);
    fixture.detectChanges();

    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Research Agents');
    expect((fixture.nativeElement as HTMLElement).textContent).toContain('Run agent independently');
  });

  it('submits the selected scope and opens the standalone run in Research Center', () => {
    const fixture = TestBed.createComponent(AgentsComponent);
    const component = fixture.componentInstance;
    fixture.detectChanges();
    component.objective = 'Review the approved competitor profile';
    component.selectedCompetitorIds.add('competitor-1');
    component.selectedFocus.add('Market positioning');
    const router = TestBed.inject(Router);
    const navigate = vi.spyOn(router, 'navigate').mockResolvedValue(true);

    component.runAgent();

    expect(runResearchAgent).toHaveBeenCalledWith('reader', expect.objectContaining({
      objective: 'Review the approved competitor profile',
      competitor_ids: ['competitor-1'],
      research_focus: ['Market positioning'],
    }));
    expect(navigate).toHaveBeenCalledWith(['/research', 'job-1']);
  });
});
