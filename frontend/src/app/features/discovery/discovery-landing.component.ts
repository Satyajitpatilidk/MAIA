import { ChangeDetectorRef, Component, OnInit, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';

import { ApiService } from '../../core/api.service';
import { INDIA_STATE_CITIES } from '../../core/india-geography';
import { isPublicWebsiteUrl, normalizeWebsiteUrl } from '../../core/public-website';

@Component({
  selector: 'app-discovery-landing',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterLink],
  templateUrl: './discovery-landing.component.html',
  styleUrl: './discovery-landing.component.scss',
})
export class DiscoveryLandingComponent implements OnInit {
  private api = inject(ApiService);
  private cdr = inject(ChangeDetectorRef);
  private router = inject(Router);

  loading = true;
  submitting = false;
  error = '';
  notice = '';

  showConfig = false;
  providerStatus: any = null;
  sessions: any[] = [];
  contexts: any[] = [];
  availableSources: any = { websites: [], documents: [], instagram_accounts: [], approved_competitors: [] };

  // Configuration form state
  entryMode: 'context' | 'independent' = 'context';
  companyContextId = '';
  seedCompanyName = '';
  seedWebsite = '';
  industry = '';
  description = '';
  city = '';
  state = '';
  country = 'India';
  readonly indiaStates = INDIA_STATE_CITIES;

  tiers: Record<string, boolean> = {
    LOCAL: true,
    CITY: true,
    STATE: false,
    NATIONAL: false,
  };
  readonly tierOrder = ['LOCAL', 'CITY', 'STATE', 'NATIONAL'];

  selectedTargetIds = new Set<string>();
  sourceCategories: Record<'websites' | 'instagram' | 'documents', boolean> = {
    websites: true,
    instagram: false,
    documents: false,
  };
  selectedWebsiteSourceIds = new Set<string>();
  selectedDocumentIds = new Set<string>();
  customUrlInput = '';
  customApprovedUrls: string[] = [];
  customUrlError = '';
  instagramHandleInput = '';
  instagramHandles: string[] = [];

  focusOptions: Array<{ key: string; label: string; description: string }> = [];
  selectedFocus = new Set<string>(['Company overview', 'Products and Services', 'Market positioning']);

  ngOnInit(): void {
    this.loadInitial();
  }

  loadInitial(): void {
    this.loading = true;
    this.api.getDiscoveryProviderStatus().subscribe({
      next: (status) => {
        this.providerStatus = status;
        this.focusOptions = status.research_focus_options || [];
        this.cdr.detectChanges();
      },
      error: () => {},
    });

    this.api.listContexts().subscribe({
      next: (rows) => {
        this.contexts = rows || [];
        if (this.contexts.length && !this.companyContextId) {
          this.companyContextId = this.contexts[0].id;
          this.onContextChange();
        } else {
          if (!this.contexts.length) {
            this.entryMode = 'independent';
          }
          this.loadAvailableSources();
        }
        this.cdr.detectChanges();
      },
      error: () => {},
    });

    this.loadSessions();
  }

  loadSessions(): void {
    this.api.listDiscoverySessions().subscribe({
      next: (rows) => {
        this.sessions = rows || [];
        this.loading = false;
        this.cdr.detectChanges();
      },
      error: (err) => {
        this.loading = false;
        this.error = this.readError(err);
        this.cdr.detectChanges();
      },
    });
  }

  onEntryModeChange(mode: 'context' | 'independent'): void {
    this.entryMode = mode;
    this.selectedWebsiteSourceIds.clear();
    this.selectedDocumentIds.clear();
    if (mode === 'independent') {
      this.loadAvailableSources(undefined);
    } else if (this.companyContextId) {
      this.loadAvailableSources(this.companyContextId);
    }
  }

  onContextChange(): void {
    this.selectedWebsiteSourceIds.clear();
    this.selectedDocumentIds.clear();
    this.loadAvailableSources(this.companyContextId || undefined);
  }

  loadAvailableSources(contextId?: string): void {
    this.api.getAvailableDiscoverySources(contextId).subscribe({
      next: (res) => {
        this.availableSources = res || { websites: [], documents: [], instagram_accounts: [], approved_competitors: [] };
        this.cdr.detectChanges();
      },
      error: () => {},
    });
  }

  toggleSet(target: Set<string>, id: string): void {
    if (target.has(id)) target.delete(id);
    else target.add(id);
  }

  selectAllApprovedCompetitors(): void {
    this.selectedTargetIds = new Set((this.availableSources.approved_competitors || []).map((c: any) => c.id));
  }

  clearApprovedCompetitors(): void {
    this.selectedTargetIds.clear();
  }

  get availableCities(): string[] {
    return this.indiaStates.find((item) => item.name === this.state)?.cities || [];
  }

  get primaryWebsite(): string {
    if (this.entryMode === 'independent') {
      return normalizeWebsiteUrl(this.seedWebsite);
    }
    const contextWebsite = this.contexts.find((item) => item.id === this.companyContextId)?.website;
    return typeof contextWebsite === 'string' ? normalizeWebsiteUrl(contextWebsite) : '';
  }

  changeState(state: string): void {
    this.state = state;
    this.city = '';
  }

  addCustomUrl(): void {
    this.customUrlError = '';
    const val = normalizeWebsiteUrl(this.customUrlInput);
    if (!val) return;
    if (!isPublicWebsiteUrl(val)) {
      this.customUrlError = 'Enter a valid public website, such as example.com.';
      return;
    }
    if (val !== this.primaryWebsite && !this.customApprovedUrls.includes(val)) {
      this.customApprovedUrls.push(val);
    }
    this.customUrlInput = '';
  }

  removeCustomUrl(url: string): void {
    this.customApprovedUrls = this.customApprovedUrls.filter((u) => u !== url);
  }

  addInstagramHandle(): void {
    const val = this.instagramHandleInput.trim().replace(/^@+/, '');
    if (!val) return;
    if (!this.instagramHandles.includes(val)) {
      this.instagramHandles.push(val);
    }
    this.instagramHandleInput = '';
  }

  removeInstagramHandle(handle: string): void {
    this.instagramHandles = this.instagramHandles.filter((h) => h !== handle);
  }

  selectAllFocus(): void {
    this.selectedFocus = new Set(this.focusOptions.map((item) => item.key));
  }

  clearFocus(): void {
    this.selectedFocus.clear();
  }

  createSession(runImmediately: boolean): void {
    this.error = '';
    const chosenTiers = this.tierOrder.filter((t) => this.tiers[t]);
    if (!chosenTiers.length) {
      this.error = 'Select at least one geographic tier.';
      return;
    }
    if (this.entryMode === 'context' && !this.companyContextId) {
      this.error = 'Select a saved Company Context or switch to Independent Company Entry.';
      return;
    }
    if (this.entryMode === 'independent' && !this.seedCompanyName.trim()) {
      this.error = 'Company name is required for independent discovery.';
      return;
    }
    if (
      this.entryMode === 'independent'
      && this.seedWebsite.trim()
      && !isPublicWebsiteUrl(this.seedWebsite)
    ) {
      this.error = 'Enter a valid public company website, such as example.com.';
      return;
    }
    if (this.customApprovedUrls.some((url) => !isPublicWebsiteUrl(url))) {
      this.error = 'Remove or correct invalid approved website URLs before continuing.';
      return;
    }

    const categories = (Object.keys(this.sourceCategories) as Array<'websites' | 'instagram' | 'documents'>).filter(
      (key) => this.sourceCategories[key],
    );
    const approvedUrls = [...this.customApprovedUrls];
    if (categories.includes('websites') && this.entryMode === 'independent' && this.seedWebsite.trim()) {
      const primaryWebsite = normalizeWebsiteUrl(this.seedWebsite);
      if (!approvedUrls.includes(primaryWebsite)) approvedUrls.unshift(primaryWebsite);
    }

    const payload: any = {
      company_context_id: this.entryMode === 'context' ? this.companyContextId : null,
      seed_company_name: this.entryMode === 'independent' ? this.seedCompanyName.trim() : null,
      seed_website: this.entryMode === 'independent' ? normalizeWebsiteUrl(this.seedWebsite) || null : null,
      industry: this.industry.trim() || null,
      description: this.description.trim() || null,
      geography: {
        city: this.city.trim() || null,
        state: this.state.trim() || null,
        country: this.country.trim() || null,
      },
      geographic_tiers: chosenTiers,
      permitted_sources: {
        categories,
        website_source_ids: Array.from(this.selectedWebsiteSourceIds),
        approved_urls: categories.includes('websites') ? approvedUrls : [],
        instagram_handles: this.instagramHandles,
        document_ids: Array.from(this.selectedDocumentIds),
      },
      selected_research_focus: Array.from(this.selectedFocus),
      selected_target_competitor_ids: Array.from(this.selectedTargetIds),
      run_immediately: runImmediately,
    };

    this.submitting = true;
    this.api.createDiscoverySession(payload).subscribe({
      next: (session) => {
        this.submitting = false;
        this.router.navigate(['/competitor-discovery', session.id]);
      },
      error: (err) => {
        this.submitting = false;
        this.error = this.readError(err);
        this.cdr.detectChanges();
      },
    });
  }

  openSession(id: string): void {
    this.router.navigate(['/competitor-discovery', id]);
  }

  private readError(err: any): string {
    return err?.error?.detail?.message || err?.error?.detail || err?.message || 'Request failed';
  }
}
