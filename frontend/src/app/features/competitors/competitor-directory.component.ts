import { watchEdits } from '../../core/unsaved';
import { RequestStateComponent } from '../../shared/request-state.component';
import { requestMessage } from '../../core/request-message';
import { inject as injectAccess } from '@angular/core';
import { WorkspaceAccess } from '../../core/workspace-access';
import { DialogDirective } from '../../shared/dialog.directive';
import { ChangeDetectorRef, Component, OnInit, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';

import { ApiService } from '../../core/api.service';
import { isPublicWebsiteUrl, normalizeWebsiteUrl } from '../../core/public-website';

@Component({
  selector: 'app-competitor-directory',
  standalone: true,
  imports: [RequestStateComponent, DialogDirective, CommonModule, FormsModule, RouterLink],
  templateUrl: './competitor-directory.component.html',
  styleUrl: './competitor-directory.component.scss',
})
export class CompetitorDirectoryComponent implements OnInit {
  readonly edits = watchEdits('competitor details', () => this.form, '[misaDialog] input,[misaDialog] select,[misaDialog] textarea');
  dismiss() { this.edits.leave(() => this.closeModal()); }
  changeContext(id: string, picker: HTMLSelectElement) {
    picker.value = this.form.company_context_id;
    const apply = () => {
      picker.value = this.form.company_context_id = id;
      this.onFormContextChange();
      this.cdr.markForCheck();
    };
    if (!this.form.product_service_overlap.length || !this.edits.intercept(apply)) apply();
  }
  readonly workspaceAccess = injectAccess(WorkspaceAccess);
  private api = inject(ApiService);
  private cdr = inject(ChangeDetectorRef);
  private router = inject(Router);

  viewMode: 'table' | 'cards' = 'table';
  loading = false;
  saving = false;
  loadFailed = false;
  error = '';
  notice = '';

  items: any[] = [];
  contexts: any[] = [];
  availableProducts: any[] = [];
  formProducts: any[] = [];
  total = 0;
  page = 1;
  pageSize = 10;
  totalPages = 1;

  filtersOpen = false;
  get hasFilters() {
    return !!(this.search.trim() || this.classification || this.geographicTier ||
      this.companyContextId || this.industry.trim() || this.locationFilter.trim() ||
      this.directoryMode === 'product');
  }
  search = '';
  classification = '';
  geographicTier = '';
  industry = '';
  locationFilter = '';
  companyContextId = '';
  directoryMode: 'company' | 'product' = 'company';
  product = '';
  sortBy = 'name';

  displayName(item:{name:string; website?:string|null}) {
    const name = item.name.trim();
    if (!item.website || (name.length <= 65 && !name.includes('|'))) return name;
    try {
      const host = new URL(normalizeWebsiteUrl(item.website) || '').hostname.replace(/^www\./,'');
      const labels = host.split('.').slice(0,-1).map(x=>x.replace(/-/g,''));
      return name.split('|').map(x=>x.trim()).find(x=>x.length>2 &&
        labels.includes(x.toLowerCase().replace(/[^a-z0-9]/g,''))) || host || name;
    } catch { return name; }
  }
  sortDir: 'asc' | 'desc' = 'asc';

  modalOpen = false;
  editingId = '';
  formError = '';
  form: any = this.emptyForm();

  ngOnInit(): void {
    this.loadContexts();
    this.loadDirectory();
  }

  emptyForm() {
    return {
      name: '',
      website: '',
      company_context_id: '',
      classification: 'DIRECT',
      geographic_tier: 'NATIONAL',
      industry: '',
      city: '',
      state: '',
      country: '',
      description: '',
      classification_reason: '',
      instagram_username: '',
      product_service_overlap: [] as string[],
    };
  }

  loadContexts(): void {
    this.api.listContexts().subscribe({
      next: (rows) => {
        this.contexts = rows || [];
        this.cdr.detectChanges();
      },
      error: () => {},
    });
  }

  onContextFilterChange(): void {
    this.product = '';
    this.availableProducts = [];
    if (!this.companyContextId) {
      this.directoryMode = 'company';
      this.applyFilters();
      return;
    }
    this.api.listCompanyOfferings(this.companyContextId, 'PRODUCT').subscribe({
      next: (rows) => {
        this.availableProducts = rows || [];
        if (this.directoryMode === 'product') {
          this.product = this.availableProducts[0]?.name || '';
          if (!this.product) this.directoryMode = 'company';
        }
        this.applyFilters();
        this.cdr.detectChanges();
      },
      error: () => {
        this.availableProducts = [];
        this.product = '';
        this.applyFilters();
        this.cdr.detectChanges();
      },
    });
  }

  setDirectoryMode(mode: 'company' | 'product'): void {
    this.directoryMode = mode;
    this.product = mode === 'product' ? (this.product || this.availableProducts[0]?.name || '') : '';
    this.applyFilters();
  }

  loadDirectory(): void {
    this.loadFailed = false;
    this.loading = true;
    this.error = '';
    this.api
      .listCompetitorDirectory({
        company_context_id: this.companyContextId || undefined,
        product: this.directoryMode === 'product' ? this.product || undefined : undefined,
        search: this.search.trim() || undefined,
        classification: this.classification || undefined,
        geographic_tier: this.geographicTier || undefined,
        industry: this.industry.trim() || undefined,
        location: this.locationFilter.trim() || undefined,
        sort_by: this.sortBy,
        sort_dir: this.sortDir,
        page: this.page,
        page_size: this.pageSize,
      })
      .subscribe({
        next: (res) => {
          this.items = res.items || [];
          this.total = res.total ?? 0;
          this.page = res.page ?? 1;
          this.totalPages = res.total_pages ?? 1;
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

  applyFilters(): void {
    this.page = 1;
    this.loadDirectory();
  }

  clearFilters(): void {
    this.search = '';
    this.classification = '';
    this.geographicTier = '';
    this.industry = '';
    this.locationFilter = '';
    this.companyContextId = '';
    this.directoryMode = 'company';
    this.product = '';
    this.availableProducts = [];
    this.sortBy = 'name';
    this.sortDir = 'asc';
    this.page = 1;
    this.loadDirectory();
  }

  toggleSortDir(): void {
    this.sortDir = this.sortDir === 'asc' ? 'desc' : 'asc';
    this.loadDirectory();
  }

  setPage(nextPage: number): void {
    if (nextPage < 1 || nextPage > this.totalPages) return;
    this.page = nextPage;
    this.loadDirectory();
  }

  openCreateModal(): void {
    this.editingId = '';
    this.formError = '';
    this.form = this.emptyForm();
    this.formProducts = [];
    this.edits.saved();
    this.modalOpen = true;
  }

  openEditModal(item: any): void {
    this.editingId = item.id;
    this.formError = '';
    this.form = {
      name: item.name || '',
      website: item.website || '',
      company_context_id: item.company_context_id || '',
      classification: item.classification || 'POTENTIAL',
      geographic_tier: item.geographic_tier || '',
      industry: item.industry || '',
      city: item.location?.city || '',
      state: item.location?.state || '',
      country: item.location?.country || '',
      description: item.description || '',
      classification_reason: item.classification_reason || '',
      instagram_username: item.profile?.instagram_username || '',
      product_service_overlap: [...(item.product_service_overlap || [])],
    };
    this.loadFormProducts(this.form.company_context_id);
    this.edits.saved();
    this.modalOpen = true;
  }

  onFormContextChange(): void {
    this.form.product_service_overlap = [];
    this.loadFormProducts(this.form.company_context_id);
  }

  private loadFormProducts(contextId: string): void {
    this.formProducts = [];
    if (!contextId) return;
    this.api.listCompanyOfferings(contextId, 'PRODUCT').subscribe({
      next: (rows) => {
        this.formProducts = rows || [];
        this.cdr.detectChanges();
      },
      error: () => {
        this.formProducts = [];
        this.cdr.detectChanges();
      },
    });
  }

  toggleProductOverlap(name: string): void {
    this.edits.begin();
    const selected = new Set<string>(this.form.product_service_overlap || []);
    if (selected.has(name)) selected.delete(name);
    else selected.add(name);
    this.form.product_service_overlap = Array.from(selected);
  }

  closeModal(): void {
    this.edits.saved(); this.modalOpen = false;
    this.formError = '';
  }

  saveCompetitor(): void {
    if (!this.form.name?.trim()) {
      this.formError = 'Competitor name is required.';
      return;
    }
    if (this.form.website?.trim() && !isPublicWebsiteUrl(this.form.website)) {
      this.formError = 'Enter a valid public competitor website, such as example.com.';
      return;
    }
    const instagramUsername = String(this.form.instagram_username || '').trim().replace(/^@/, '');
    if (instagramUsername && !/^[A-Za-z0-9._]{1,30}$/.test(instagramUsername)) {
      this.formError = 'Enter a valid Instagram username.';
      return;
    }
    this.saving = true;
    this.formError = '';
    const location =
      this.form.city || this.form.state || this.form.country
        ? {
            city: this.form.city?.trim() || null,
            state: this.form.state?.trim() || null,
            country: this.form.country?.trim() || null,
          }
        : null;
    const payload: any = {
      name: this.form.name.trim(),
      website: normalizeWebsiteUrl(this.form.website || '') || null,
      company_context_id: this.form.company_context_id || null,
      classification: this.form.classification || null,
      geographic_tier: this.form.geographic_tier || null,
      industry: this.form.industry?.trim() || null,
      location,
      description: this.form.description?.trim() || null,
      classification_reason: this.form.classification_reason?.trim() || null,
      profile: { instagram_username: instagramUsername || null },
      product_service_overlap: this.form.product_service_overlap || [],
    };
    if (!this.editingId) {
      payload.status = 'confirmed';
    }

    const request$ = this.editingId
      ? this.api.updateCompetitor(this.editingId, payload)
      : this.api.createCompetitor(payload);

    request$.subscribe({
      next: () => {
        this.saving = false;
        this.edits.saved(); this.modalOpen = false;
        this.showNotice(this.editingId ? 'Competitor updated.' : 'Competitor added to directory.');
        this.loadDirectory();
      },
      error: (err) => {
        this.saving = false;
        this.formError = this.readError(err);
        this.cdr.detectChanges();
      },
    });
  }

  openProfile(id: string): void {
    this.router.navigate(['/competitors', id]);
  }

  formatLocation(loc: any): string {
    if (!loc) return '—';
    const parts = [loc.city, loc.state, loc.country].filter(Boolean);
    return parts.length ? parts.join(', ') : loc.scope_label || '—';
  }

  classificationClass(value: string | null): string {
    return (value || 'potential').toLowerCase();
  }

  contextName(id: string | null): string {
    if (!id) return 'Independent';
    return this.contexts.find((c) => c.id === id)?.name || 'Linked Context';
  }

  private showNotice(text: string): void {
    this.notice = text;
    this.cdr.detectChanges();
    setTimeout(() => {
      this.notice = '';
      this.cdr.detectChanges();
    }, 3500);
  }

  private readError(err: any): string {
    return requestMessage(err);
  }
}
