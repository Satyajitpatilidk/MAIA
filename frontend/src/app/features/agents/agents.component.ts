import { ChangeDetectorRef, Component, OnInit, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { forkJoin } from 'rxjs';

import { ApiService, ResearchAgentStatus } from '../../core/api.service';

@Component({
  selector: 'app-agents',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './agents.component.html',
  styleUrl: './agents.component.scss',
})
export class AgentsComponent implements OnInit {
  private readonly api = inject(ApiService);
  private readonly cdr = inject(ChangeDetectorRef);
  private readonly router = inject(Router);

  loading = true;
  submitting = false;
  error = '';
  agents: ResearchAgentStatus[] = [];
  options: any = { company_contexts: [], sources: [], competitors: [], research_focus: [] };
  selectedAgentName = '';
  objective = '';
  companyContextId = '';
  selectedCompetitorIds = new Set<string>();
  selectedSourceIds = new Set<string>();
  selectedFocus = new Set<string>();
  geographicTier: 'LOCAL' | 'CITY' | 'STATE' | 'NATIONAL' | 'GLOBAL' = 'NATIONAL';
  country = '';
  state = '';
  city = '';

  ngOnInit(): void {
    forkJoin({
      agents: this.api.listResearchAgents(),
      options: this.api.getResearchOptions(),
    }).subscribe({
      next: ({ agents, options }) => {
        this.agents = agents || [];
        this.options = options || this.options;
        this.selectedAgentName = this.agents.find(
          (agent) => agent.available && agent.independent_run_supported,
        )?.name || this.agents[0]?.name || '';
        for (const focus of (this.options.research_focus || []).slice(0, 2)) {
          this.selectedFocus.add(focus.key);
        }
        this.loading = false;
        this.cdr.detectChanges();
      },
      error: (error) => {
        this.loading = false;
        this.error = this.readError(error);
        this.cdr.detectChanges();
      },
    });
  }

  get selectedAgent(): ResearchAgentStatus | undefined {
    return this.agents.find((agent) => agent.name === this.selectedAgentName);
  }

  get visibleSources(): any[] {
    return (this.options.sources || []).filter(
      (source: any) => source.company_context_id === this.companyContextId,
    );
  }

  get canSubmit(): boolean {
    const agent = this.selectedAgent;
    if (!agent?.available || !agent.independent_run_supported || this.submitting) return false;
    if (this.objective.trim().length < 8 || this.selectedFocus.size === 0) return false;
    if (!this.companyContextId && !this.selectedCompetitorIds.size && !this.selectedSourceIds.size) return false;
    if (agent.name === 'crawler' && (!this.companyContextId || !this.selectedSourceIds.size)) return false;
    if (agent.name === 'discover' && (!this.companyContextId || !this.geographicTier)) return false;
    if (agent.name === 'instagram' && !this.companyContextId) return false;
    return true;
  }

  toggleSelection(target: Set<string>, id: string): void {
    if (target.has(id)) target.delete(id);
    else target.add(id);
  }

  changeCompanyContext(): void {
    this.selectedSourceIds.clear();
  }

  runAgent(): void {
    const agent = this.selectedAgent;
    if (!agent || !this.canSubmit) {
      this.error = 'Complete the required objective, focus, and approved scope before running the agent.';
      return;
    }
    this.error = '';
    this.submitting = true;
    this.api.runResearchAgent(agent.name, {
      objective: this.objective.trim(),
      company_context_id: this.companyContextId || null,
      competitor_ids: Array.from(this.selectedCompetitorIds),
      source_ids: Array.from(this.selectedSourceIds),
      geographic_scope: {
        tier: this.geographicTier,
        country: this.country.trim() || null,
        state: this.state.trim() || null,
        city: this.city.trim() || null,
      },
      research_focus: Array.from(this.selectedFocus),
      user_constraints: [],
      require_approval: false,
    }).subscribe({
      next: (job) => {
        this.submitting = false;
        this.router.navigate(['/research', job.id]);
        this.cdr.detectChanges();
      },
      error: (error) => {
        this.submitting = false;
        this.error = this.readError(error);
        this.cdr.detectChanges();
      },
    });
  }

  private readError(error: any): string {
    const detail = error?.error?.detail;
    if (typeof detail === 'string') return detail;
    if (detail?.message) return detail.message;
    return error?.message || 'Agent request failed.';
  }
}
