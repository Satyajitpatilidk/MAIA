import { watchEdits, editor } from '../../core/unsaved';
import { RequestStateComponent } from '../../shared/request-state.component';
import { requestMessage } from '../../core/request-message';
import { inject as injectAccess } from '@angular/core';
import { WorkspaceAccess } from '../../core/workspace-access';
import { DialogDirective } from '../../shared/dialog.directive';
import { ChangeDetectorRef, Component, OnInit, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';

import { ApiService } from '../../core/api.service';

@Component({
  selector: 'app-competitor-profile',
  standalone: true,
  imports: [RequestStateComponent, DialogDirective, CommonModule, FormsModule, RouterLink],
  templateUrl: './competitor-profile.component.html',
  styleUrl: './competitor-profile.component.scss',
})
export class CompetitorProfileComponent implements OnInit {
  readonly infoEdits = watchEdits('competitor information', () => this.infoForm);
  readonly productEdits = watchEdits('the offering', () => this.offeringForm, '[misaDialog] input,[misaDialog] select,[misaDialog] textarea');
  private crawlEdits = editor('the crawl URL', () => this.competitor && this.crawlUrlInput !== (this.competitor.website || '') && [this.crawlUrlInput]);
  dismissInfo() { this.infoEdits.leave(() => this.cancelEditInfo()); }
  dismissOffering() { this.productEdits.leave(() => this.offeringModalOpen = false); }
  readonly workspaceAccess = injectAccess(WorkspaceAccess);
  private route = inject(ActivatedRoute);
  private api = inject(ApiService);
  private cdr = inject(ChangeDetectorRef);

  readonly tabs = [
    'Overview',
    'Company Information',
    'Products & Services',
    'Website Analysis',
    'Social Media',
    'Marketing Insights',
    'Research History',
    'Sources & Evidence',
  ];

  competitorId = '';
  loading = true;
  saving = false;
  loadFailed = false;
  error = '';
  notice = '';

  data: any = null;
  activeTab = 'Overview';

  // Dedicated Edit Mode for Company Information
  editingInfo = false;
  infoForm: any = {
    name: '',
    website: '',
    industry: '',
    classification: 'POTENTIAL',
    geographic_tier: '',
    city: '',
    state: '',
    country: '',
    description: '',
    classification_reason: '',
    profile: {
      business_description: '',
      mission: '',
      vision: '',
      background: '',
      founded_year: null,
      market_positioning: '',
      differentiators: '',
    },
  };

  // Offerings Modal
  offeringModalOpen = false;
  editingOfferingId = '';
  offeringForm: { offering_type: 'PRODUCT' | 'SERVICE'; name: string; description: string } = {
    offering_type: 'PRODUCT',
    name: '',
    description: '',
  };

  // Crawl URL Approval
  crawlUrlInput = '';

  ngOnInit(): void {
    this.route.paramMap.subscribe((params) => {
      const id = params.get('id') || '';
      if (id && id !== this.competitorId) {
        this.editingInfo = this.offeringModalOpen = false;
        this.infoEdits.saved();
        this.productEdits.saved();
        this.competitorId = id;
        this.loadProfile(true);
      }
    });
    this.route.queryParamMap.subscribe((params) => {
      const tab = params.get('tab');
      if (tab === 'sources') this.activeTab = 'Sources & Evidence';
    });
  }

  loadProfile(resetUrl = false): void {
    const id = this.competitorId;
    this.loadFailed = false;
    this.loading = true;
    this.error = '';
    this.api.getCompetitorProfile(this.competitorId).subscribe({
      next: (res) => {
        if (id !== this.competitorId) return;
        const keepUrl = !resetUrl && this.competitor && this.crawlUrlInput !== (this.competitor.website || '');
        this.data = res;
        if (!this.editingInfo) { this.syncInfoForm(); this.infoEdits.saved(); }
        if (!keepUrl) this.crawlUrlInput = res?.competitor?.website || '';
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

  get competitor(): any {
    return this.data?.competitor;
  }

  products(): any[] {
    return (this.data?.products_services || []).filter((item: any) => item.offering_type === 'PRODUCT');
  }

  services(): any[] {
    return (this.data?.products_services || []).filter((item: any) => item.offering_type === 'SERVICE');
  }

  startEditInfo(): void {
    this.syncInfoForm();
    this.infoEdits.saved(); this.editingInfo = true;
  }

  cancelEditInfo(): void {
    this.syncInfoForm();
    this.infoEdits.saved(); this.editingInfo = false;
  }

  saveInfo(): void {
    if (!this.infoForm.name?.trim()) {
      this.error = 'Company name is required.';
      return;
    }
    this.saving = true;
    this.error = '';
    const location =
      this.infoForm.city || this.infoForm.state || this.infoForm.country
        ? {
            city: this.infoForm.city?.trim() || null,
            state: this.infoForm.state?.trim() || null,
            country: this.infoForm.country?.trim() || null,
          }
        : null;

    const foundedYear =
      this.infoForm.profile.founded_year !== '' && this.infoForm.profile.founded_year !== null
        ? Number(this.infoForm.profile.founded_year)
        : null;

    const payload = {
      name: this.infoForm.name.trim(),
      website: this.infoForm.website?.trim() || null,
      industry: this.infoForm.industry?.trim() || null,
      classification: this.infoForm.classification || null,
      geographic_tier: this.infoForm.geographic_tier || null,
      location,
      description: this.infoForm.description?.trim() || null,
      classification_reason: this.infoForm.classification_reason?.trim() || null,
      profile: {
        business_description: this.infoForm.profile.business_description || null,
        mission: this.infoForm.profile.mission || null,
        vision: this.infoForm.profile.vision || null,
        background: this.infoForm.profile.background || null,
        founded_year: foundedYear,
        market_positioning: this.infoForm.profile.market_positioning || null,
        differentiators: this.infoForm.profile.differentiators || null,
      },
    };

    this.api.updateCompetitor(this.competitorId, payload).subscribe({
      next: () => {
        this.saving = false;
        this.infoEdits.saved(); this.editingInfo = false;
        this.showNotice('Competitor information saved.');
        this.loadProfile();
      },
      error: (err) => {
        this.saving = false;
        this.error = this.readError(err);
        this.cdr.detectChanges();
      },
    });
  }

  openAddOffering(type: 'PRODUCT' | 'SERVICE'): void {
    this.editingOfferingId = '';
    this.offeringForm = { offering_type: type, name: '', description: '' };
    this.productEdits.saved(); this.offeringModalOpen = true;
  }

  openEditOffering(item: any): void {
    this.editingOfferingId = item.id;
    this.offeringForm = {
      offering_type: item.offering_type,
      name: item.name || '',
      description: item.description || '',
    };
    this.productEdits.saved(); this.offeringModalOpen = true;
  }

  saveOffering(): void {
    if (!this.offeringForm.name.trim()) return;
    this.saving = true;
    const req$ = this.editingOfferingId
      ? this.api.updateCompetitorOffering(this.competitorId, this.editingOfferingId, this.offeringForm)
      : this.api.addCompetitorOffering(this.competitorId, this.offeringForm);
    req$.subscribe({
      next: () => {
        this.saving = false;
        this.productEdits.saved(); this.offeringModalOpen = false;
        this.showNotice(this.editingOfferingId ? 'Offering updated.' : 'Offering added.');
        this.loadProfile();
      },
      error: (err) => {
        this.saving = false;
        this.error = this.readError(err);
        this.cdr.detectChanges();
      },
    });
  }

  removeOffering(offeringId: string): void {
    this.api.deleteCompetitorOffering(this.competitorId, offeringId).subscribe({
      next: () => {
        this.showNotice('Offering removed.');
        this.loadProfile();
      },
      error: (err) => {
        this.error = this.readError(err);
        this.cdr.detectChanges();
      },
    });
  }

  approveCrawlUrl(): void {
    if (!this.crawlUrlInput.trim()) return;
    this.saving = true;
    this.error = '';
    this.api.approveSourceUrl(this.competitorId, this.crawlUrlInput.trim()).subscribe({
      next: () => {
        this.saving = false;
        this.showNotice('Crawl URL approved explicitly for future research.');
        this.loadProfile(true);
      },
      error: (err) => {
        this.saving = false;
        this.error = this.readError(err);
        this.cdr.detectChanges();
      },
    });
  }

  revokeCrawlUrl(approvalId: string): void {
    this.api.revokeSourceUrl(approvalId).subscribe({
      next: () => {
        this.showNotice('Crawl URL approval revoked.');
        this.loadProfile();
      },
      error: (err) => {
        this.error = this.readError(err);
        this.cdr.detectChanges();
      },
    });
  }

  private syncInfoForm(): void {
    const c = this.data?.competitor;
    if (!c) return;
    const prof = c.profile || {};
    this.infoForm = {
      name: c.name || '',
      website: c.website || '',
      industry: c.industry || '',
      classification: c.classification || 'POTENTIAL',
      geographic_tier: c.geographic_tier || '',
      city: c.location?.city || '',
      state: c.location?.state || '',
      country: c.location?.country || '',
      description: c.description || '',
      classification_reason: c.classification_reason || '',
      profile: {
        business_description: prof.business_description || '',
        mission: prof.mission || '',
        vision: prof.vision || '',
        background: prof.background || '',
        founded_year: prof.founded_year ?? null,
        market_positioning: prof.market_positioning || '',
        differentiators: prof.differentiators || '',
      },
    };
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
