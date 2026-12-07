import { ChangeDetectorRef, Component, OnInit, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { forkJoin } from 'rxjs';

import { ApiService, ResearchAgentStatus } from '../../core/api.service';
import { INDIA_STATE_CITIES } from '../../core/india-geography';
import { isPublicWebsiteUrl, normalizeWebsiteUrl } from '../../core/public-website';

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
  geographicTier: 'CITY' | 'STATE' | 'NATIONAL' = 'NATIONAL';
  companyName = '';
  companyWebsite = '';
  companyProductsText = '';
  instagramUsername = '';
  instagramAccountMode: 'company' | 'competitor' = 'company';
  country = 'India';
  state = '';
  city = '';
  readonly indiaStates = INDIA_STATE_CITIES;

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
        this.setDefaultFocus();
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

  get usesInstagram(): boolean {
    return this.selectedAgentName === 'instagram' || this.selectedAgentName === 'social_post_analyst';
  }

  get visibleSources(): any[] {
    return (this.options.sources || []).filter(
      (source: any) => source.company_context_id === this.companyContextId,
    );
  }

  get companyProducts(): string[] {
    return Array.from(
      new Set(this.companyProductsText.split(/\r?\n/).map((value) => value.trim()).filter(Boolean)),
    );
  }

  get normalizedCompanyWebsite(): string {
    return normalizeWebsiteUrl(this.companyWebsite);
  }

  get isCompanyWebsiteValid(): boolean {
    return isPublicWebsiteUrl(this.normalizedCompanyWebsite);
  }

  get availableCities(): string[] {
    return this.indiaStates.find((item) => item.name === this.state)?.cities || [];
  }

  get canSubmit(): boolean {
    const agent = this.selectedAgent;
    if (!agent?.available || !agent.independent_run_supported || this.submitting) return false;
    if (this.usesInstagram) {
      return !!this.companyContextId && (this.instagramAccountMode === 'company'
        || /^[a-zA-Z0-9._]{1,30}$/.test(this.instagramUsername.trim().replace(/^@/, '')));
    }
    if (this.selectedFocus.size === 0) return false;
    if (agent.name === 'discover') {
      return Boolean(
        this.companyName.trim()
        && this.isCompanyWebsiteValid
        && this.companyProducts.length
        && (!this.city || this.availableCities.includes(this.city)),
      );
    }
    if (this.objective.trim().length < 8) return false;
    if (!this.companyContextId && !this.selectedCompetitorIds.size && !this.selectedSourceIds.size) return false;
    if (agent.name === 'crawler' && (!this.companyContextId || !this.selectedSourceIds.size)) return false;
    return true;
  }

  selectAgent(name: string): void {
    this.selectedAgentName = name;
    this.setDefaultFocus();
  }

  changeState(state: string): void {
    this.state = state;
    this.city = '';
  }

  normalizeCompanyWebsite(): void {
    if (this.isCompanyWebsiteValid) {
      this.companyWebsite = this.normalizedCompanyWebsite;
    }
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
    this.api.runResearchAgent(this.usesInstagram ? 'instagram' : agent.name, {
      objective: this.usesInstagram
        ? 'Fetch recent Instagram posts for review and selection.'
        : agent.name === 'discover'
        ? `Find potential competitors of ${this.companyName.trim()} based on its website and products.`
        : this.objective.trim(),
      company_context_id: agent.name === 'discover' ? null : this.companyContextId || null,
      company_snapshot: agent.name === 'discover'
        ? {
          name: this.companyName.trim(),
          website: this.normalizedCompanyWebsite,
          products: this.companyProducts,
        }
        : undefined,
      instagram_username: this.usesInstagram && this.instagramAccountMode === 'competitor'
        ? this.instagramUsername.trim().replace(/^@/, '')
        : undefined,
      competitor_ids: this.usesInstagram ? [] : Array.from(this.selectedCompetitorIds),
      source_ids: this.usesInstagram ? [] : Array.from(this.selectedSourceIds),
      geographic_scope: agent.name === 'discover'
        ? {
          tier: this.city ? 'CITY' : this.state ? 'STATE' : 'NATIONAL',
          country: 'India',
          state: this.state || null,
          city: this.city || null,
        }
        : {
          tier: this.geographicTier,
          country: null,
          state: null,
          city: null,
        },
      research_focus: this.usesInstagram ? ['Social media strategy', 'Content patterns'] : Array.from(this.selectedFocus),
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

  private setDefaultFocus(): void {
    const defaults = this.usesInstagram
      ? ['Social media strategy', 'Content patterns']
      : this.selectedAgentName === 'discover'
        ? ['Company overview', 'Products and Services', 'Market positioning']
        : (this.options.research_focus || []).slice(0, 2).map((focus: any) => focus.key);
    this.selectedFocus = new Set(
      defaults.filter((key: string) => (this.options.research_focus || []).some((focus: any) => focus.key === key)),
    );
  }

}
