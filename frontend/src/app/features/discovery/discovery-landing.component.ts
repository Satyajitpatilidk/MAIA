import { watchEdits } from '../../core/unsaved';
import { RequestStateComponent } from '../../shared/request-state.component';
import { requestMessage } from '../../core/request-message';
import { inject as injectAccess } from '@angular/core';
import { WorkspaceAccess } from '../../core/workspace-access';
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
  imports: [RequestStateComponent, CommonModule, FormsModule, RouterLink],
  templateUrl: './discovery-landing.component.html',
  styleUrl: './discovery-landing.component.scss',
})
export class DiscoveryLandingComponent implements OnInit {
  private readonly brief = watchEdits('the discovery brief', () => [
    this.seedCompanyName,this.seedWebsite,this.industry,this.description,this.city,this.state,this.country,
    this.resultLimit,this.useGemini,this.exaQueryTemplate,this.geminiPromptTemplate,this.tiers,this.sourceCategories,
    this.selectedTargetIds,this.selectedFocus,this.customUrlInput,this.customApprovedUrls,this.instagramHandleInput,this.instagramHandles,
  ]);
  private readonly sources = watchEdits('discovery sources', () => [
    this.selectedProductIds,this.selectedWebsiteSourceIds,this.selectedDocumentIds,
  ], 'input[type=checkbox]');
  switchEntry(mode: 'independent' | 'context') {
    if (mode !== this.entryMode) this.sources.leave(() => this.onEntryModeChange(mode));
  }
  switchCompany(id: string, picker: HTMLSelectElement) {
    picker.value = this.companyContextId;
    this.sources.leave(() => {
      picker.value = this.companyContextId = id;
      this.onContextChange();
      this.cdr.markForCheck();
    });
  }
  readonly workspaceAccess = injectAccess(WorkspaceAccess);
  private api = inject(ApiService);
  private cdr = inject(ChangeDetectorRef);
  private router = inject(Router);

  loading = true;
  submitting = false;
  loadFailed = false;
  error = '';
  notice = '';

  showConfig = false;
  providerStatus: any = null;
  sessions: any[] = [];
  contexts: any[] = [];
  availableSources: any = { websites: [], documents: [], products: [], instagram_accounts: [], approved_competitors: [] };

  // Configuration form state
  entryMode: 'context' | 'independent' = 'context';
  discoveryMode: 'company' | 'product' = 'company';
  companyContextId = '';
  seedCompanyName = '';
  seedWebsite = '';
  industry = '';
  description = '';
  resultLimit = 5;
  useGemini = false;
  exaQueryTemplate = '';
  geminiPromptTemplate = '';
  private companyPromptDraft = '';
  private productPromptDraft = '';
  city = '';
  state = '';
  country = 'India';
  readonly indiaStates = INDIA_STATE_CITIES;

  tiers: Record<string, boolean> = {
    LOCAL: true,
    CITY: true,
    STATE: false,
    NATIONAL: false,
    GLOBAL: false,
  };
  readonly tierOrder = ['LOCAL', 'CITY', 'STATE', 'NATIONAL', 'GLOBAL'];

  selectedTargetIds = new Set<string>();
  selectedProductIds = new Set<string>();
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
    this.loadFailed = false;
    this.loading = true;
    this.error = '';
    this.api.listDiscoverySessions().subscribe({
      next: (rows) => {
        this.sessions = rows || [];
        this.loading = false;
        this.cdr.detectChanges();
      },
      error: (err) => {
        this.loading = false;
        this.loadFailed = true;
        this.error = this.readError(err);
        this.cdr.detectChanges();
      },
    });
  }

  onEntryModeChange(mode: 'context' | 'independent'): void {
    this.entryMode = mode;
    this.selectedProductIds.clear();
    this.selectedWebsiteSourceIds.clear();
    this.selectedDocumentIds.clear();
    if (mode === 'independent') {
      this.loadAvailableSources(undefined);
    } else if (this.companyContextId) {
      this.loadAvailableSources(this.companyContextId);
    }
  }

  onContextChange(): void {
    this.selectedProductIds.clear();
    this.selectedWebsiteSourceIds.clear();
    this.selectedDocumentIds.clear();
    this.loadAvailableSources(this.companyContextId || undefined);
  }

  loadAvailableSources(contextId?: string): void {
    this.api.getAvailableDiscoverySources(contextId).subscribe({
      next: (res) => {
        this.availableSources = res || { websites: [], documents: [], products: [], instagram_accounts: [], approved_competitors: [] };
        if (this.entryMode === 'context') {
          this.selectedProductIds = new Set((this.availableSources.products || []).map((product: any) => product.id));
        }
        this.cdr.detectChanges();

        // The company-offerings endpoint is the source of truth for registered
        // products. Keep the picker populated even when an older discovery API
        // response omits its products collection.
        if (contextId) {
          this.api.listCompanyOfferings(contextId, 'PRODUCT').subscribe({
            next: (products) => {
              if (this.companyContextId !== contextId || this.entryMode !== 'context') return;
              this.availableSources = { ...this.availableSources, products: products || [] };
              if (this.discoveryMode === 'product' && !this.selectedProductIds.size) this.selectAllProducts();
              this.cdr.detectChanges();
            },
            error: () => {},
          });
        }
      },
      error: () => {},
    });
  }

  toggleSet(target: Set<string>, id: string): void {
    if (target.has(id)) target.delete(id);
    else target.add(id);
  }

  selectAllApprovedCompetitors(): void {
    this.brief.begin();
    this.selectedTargetIds = new Set((this.availableSources.approved_competitors || []).map((c: any) => c.id));
  }

  clearApprovedCompetitors(): void {
    this.brief.begin();
    this.selectedTargetIds.clear();
  }

  selectAllProducts(manual = false): void {
    if (manual) this.sources.begin();
    this.selectedProductIds = new Set((this.availableSources.products || []).map((product: any) => product.id));
  }

  clearProducts(): void {
    this.sources.begin();
    this.selectedProductIds.clear();
  }

  setDiscoveryMode(mode: 'company' | 'product'): void {
    if (mode === this.discoveryMode) return;
    if (this.discoveryMode === 'company') this.companyPromptDraft = this.geminiPromptTemplate;
    else this.productPromptDraft = this.geminiPromptTemplate;
    this.discoveryMode = mode;
    this.geminiPromptTemplate = mode === 'product' ? this.productPromptDraft : this.companyPromptDraft;
    if (mode === 'product' && !this.selectedProductIds.size) this.selectAllProducts();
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
    this.brief.begin();
    this.selectedFocus = new Set(this.focusOptions.map((item) => item.key));
  }

  clearFocus(): void {
    this.brief.begin();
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
    if (this.entryMode === 'context' && this.discoveryMode === 'product' && !this.selectedProductIds.size) {
      this.error = 'Select at least one product for product-wise discovery.';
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
      result_limit: Number(this.resultLimit) || 5,
      use_gemini: this.useGemini,
      exa_query_template: this.exaQueryTemplate.trim() || null,
      gemini_prompt_template: this.geminiPromptTemplate.trim() || null,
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
    if (this.entryMode === 'context' && this.discoveryMode === 'product') {
      payload.selected_product_ids = Array.from(this.selectedProductIds);
    }

    this.submitting = true;
    this.api.createDiscoverySession(payload).subscribe({
      next: (session) => {
        this.submitting = false;
        this.brief.saved();
        this.sources.saved();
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
    return requestMessage(err, 'Could not complete discovery.');
  }
}
