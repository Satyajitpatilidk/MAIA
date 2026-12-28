import { watchEdits } from '../../core/unsaved';
import { RequestStateComponent } from '../../shared/request-state.component';
import { requestMessage } from '../../core/request-message';
import { inject as injectAccess } from '@angular/core';
import { WorkspaceAccess } from '../../core/workspace-access';
import { ChangeDetectorRef, Component, OnInit, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { forkJoin } from 'rxjs';

import { ApiService, ResearchAgentStatus } from '../../core/api.service';
import { INDIA_STATE_CITIES } from '../../core/india-geography';
import { isPublicWebsiteUrl, normalizeWebsiteUrl } from '../../core/public-website';

@Component({
  selector: 'app-agents',
  standalone: true,
  imports: [RequestStateComponent, CommonModule, FormsModule, RouterLink],
  templateUrl: './agents.component.html',
  styleUrl: './agents.component.scss',
})
export class AgentsComponent implements OnInit {
  private readonly brief = watchEdits('the agent brief', () => [
    this.objective,this.companyName,this.companyWebsite,this.companyProductsText,this.city,this.country,this.state,
    this.geographicTier,this.selectedCompetitorIds,this.instagramAccountMode,
  ]);
  private readonly handleEdits = watchEdits('the Instagram username', () => this.instagramUsername);
  private readonly focusEdits = watchEdits('the agent focus', () => this.selectedFocus, 'input[type=checkbox]');
  private readonly sources = watchEdits('agent sources', () => this.selectedSourceIds, 'input[type=checkbox]');
  switchAgent(name: string) {
    if (name !== this.selectedAgentName) this.focusEdits.leave(() => this.selectAgent(name));
  }
  switchCompany(id: string, picker: HTMLSelectElement) {
    picker.value = this.companyContextId;
    this.sources.leave(() => {
      picker.value = this.companyContextId = id;
      this.changeCompanyContext();
      this.cdr.markForCheck();
    });
  }
  readonly workspaceAccess = injectAccess(WorkspaceAccess);
  private readonly api = inject(ApiService);
  private readonly cdr = inject(ChangeDetectorRef);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);

  loading = true;
  submitting = false;
  loadFailed = false;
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
  instagramCompetitorId = '';
  instagramCompetitorName = '';
  instagramSuggestions: any[] = [];
  instagramSearching = false;
  instagramSearchError = '';
  instagramManualEntry = false;
  instagramAccountSaving = false;
  instagramAccountNotice = '';
  country = 'India';
  state = '';
  city = '';
  readonly indiaStates = INDIA_STATE_CITIES;

  ngOnInit(): void { this.loadAgents(); }

  loadAgents(): void {
    this.loadFailed = false;
    this.loading = true;
    this.error = '';
    forkJoin({
      agents: this.api.listResearchAgents(),
      options: this.api.getResearchOptions(),
    }).subscribe({
      next: ({ agents, options }) => {
        this.agents = agents || [];
        this.options = options || this.options;
        const requestedAgent = this.route.snapshot.queryParamMap.get('agent');
        const requestedCompetitorId = this.route.snapshot.queryParamMap.get('competitorId');
        this.selectedAgentName = this.agents.find(
          (agent) => agent.name === requestedAgent && agent.independent_run_supported,
        )?.name || this.agents.find(
          (agent) => agent.available && agent.independent_run_supported,
        )?.name || this.agents[0]?.name || '';
        const selectedCompetitor = (this.options.competitors || []).find(
          (competitor: any) => competitor.id === requestedCompetitorId,
        );
        if (selectedCompetitor) {
          this.selectedCompetitorIds.add(selectedCompetitor.id);
          this.companyContextId = selectedCompetitor.company_context_id || '';
          this.objective = `Review ${selectedCompetitor.name} using its approved competitor information.`;
          if (requestedAgent === 'instagram') {
            this.instagramAccountMode = 'competitor';
            this.instagramUsername = selectedCompetitor.instagram_username || '';
            this.instagramCompetitorId = selectedCompetitor.id;
            this.instagramCompetitorName = selectedCompetitor.name;
            this.instagramManualEntry = false;
          }
        }
        this.setDefaultFocus();
        this.loading = false;
        this.cdr.detectChanges();
        if (this.instagramCompetitorId && !this.instagramUsername) {
          this.findInstagramSuggestions();
        }
      },
      error: (error) => {
        this.loading = false;
        this.loadFailed = true;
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
      if (this.instagramCompetitorId && (this.instagramManualEntry || !this.instagramUsername)) return false;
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
    if (agent.name === 'crawler' && this.selectedCompetitorIds.size) {
      const selected = (this.options.competitors || []).filter((item: any) => this.selectedCompetitorIds.has(item.id));
      return selected.length === this.selectedCompetitorIds.size
        && selected.every((item: any) => (item.approved_crawl_urls || []).length > 0);
    }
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

  findInstagramSuggestions(): void {
    if (!this.instagramCompetitorId || this.instagramSearching) return;
    this.instagramSearching = true;
    this.instagramSearchError = '';
    this.instagramAccountNotice = '';
    this.instagramSuggestions = [];
    this.instagramManualEntry = false;
    this.api.suggestCompetitorInstagramAccounts(this.instagramCompetitorId).subscribe({
      next: (response) => {
        this.instagramSuggestions = response?.items || [];
        this.instagramSearching = false;
        if (!this.instagramSuggestions.length) this.instagramManualEntry = true;
        this.cdr.detectChanges();
      },
      error: (error) => {
        this.instagramSearching = false;
        this.instagramSearchError = this.readError(error);
        this.instagramManualEntry = true;
        this.cdr.detectChanges();
      },
    });
  }

  rejectInstagramSuggestion(username: string): void {
    this.instagramSuggestions = this.instagramSuggestions.filter((item) => item.username !== username);
    this.instagramUsername = '';
    this.instagramManualEntry = true;
    this.cdr.detectChanges();
  }

  approveInstagramSuggestion(suggestion: any): void {
    this.saveInstagramUsername(suggestion.username, `Instagram account @${suggestion.username} approved.`);
  }

  saveManualInstagramUsername(): void {
    const username = this.instagramUsername.trim().replace(/^@/, '');
    if (!/^[A-Za-z0-9._]{1,30}$/.test(username)) {
      this.instagramSearchError = 'Enter a valid Instagram username.';
      return;
    }
    this.saveInstagramUsername(username, `Instagram account @${username} saved.`);
  }

  private saveInstagramUsername(username: string, notice: string): void {
    if (!this.instagramCompetitorId || this.instagramAccountSaving) return;
    this.instagramAccountSaving = true;
    this.instagramSearchError = '';
    this.api.updateCompetitor(this.instagramCompetitorId, {
      profile: { instagram_username: username },
    }).subscribe({
      next: (competitor) => {
        this.instagramUsername = competitor?.profile?.instagram_username || username;
        this.instagramSuggestions = [];
        this.instagramManualEntry = false;
        this.handleEdits.saved();
        this.instagramAccountNotice = notice;
        this.instagramAccountSaving = false;
        this.cdr.detectChanges();
      },
      error: (error) => {
        this.instagramAccountSaving = false;
        this.instagramSearchError = this.readError(error);
        this.cdr.detectChanges();
      },
    });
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
        this.handleEdits.saved();
        this.brief.saved();
        this.focusEdits.saved();
        this.sources.saved();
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
    return requestMessage(error, 'Agent request failed.');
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
