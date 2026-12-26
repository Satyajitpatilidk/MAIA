import { RequestStateComponent } from '../../shared/request-state.component';
import { DestroyRef } from '@angular/core';
import { requestMessage } from '../../core/request-message';
import { ChangeDetectorRef, Component, inject, viewChild } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { ApiService } from '../../core/api.service';
import { PostRecommendationsComponent } from '../competitors/post-recommendations.component';

type Company = { id: string; name: string };

@Component({
  standalone: true,
  imports: [RequestStateComponent, FormsModule, RouterLink, PostRecommendationsComponent],
  styles: [`
    :host { display:block; color:var(--misa-text); overflow-wrap:anywhere; }
    .bar { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:16px; }
    small { color:var(--misa-accent-text); font-weight:700; letter-spacing:.1em; font-size:var(--misa-type-small); }
    h1 { margin:5px 0; font-size:clamp(1.45rem, 2.4vw, 1.875rem); }
    p { margin:0; font-size:var(--misa-type-body); color:var(--misa-text-secondary); }
    label { display:grid; gap:6px; font-size:var(--misa-type-small); font-weight:600; width:min(100%,260px); }
    select { width:100%; min-width:0; font-size:var(--misa-type-body); }
    section, p[role] { margin-top:16px; padding:20px; background:var(--misa-surface); border-radius:var(--misa-radius-card); }
    a { display:inline-block; margin-top:12px; color:var(--misa-accent-text); }
    @media(max-width:680px) { label { width:100%; } }
  `],
  template: `
    <div class="bar">
      <div>
        <small>CONTENT PLANNING</small>
        <h1>Post Recommendations</h1>
        <p>Plan LinkedIn and Instagram posts in your company’s voice.</p>
      </div>
      @if (companies.length) {
        <label>Company
        <select class="misa-select"
          aria-label="Company context"
          [ngModel]="selected[0]?.id || ''"
          #companySelect
          (ngModelChange)="change($event, companySelect)"
        >
          @if (!selected.length) {
            <option value="" disabled>Choose a company</option>
          }
          @for (c of companies; track c.id) {
            <option [value]="c.id">{{ c.name }}</option>
          }
        </select>
        </label>
      }
    </div>
    @if (loading) {
      <misa-request-state loading="Loading companies…" />
    } @else if (error) {
      <misa-request-state [error]="error" [retryable]="true" (retry)="loadCompanies()" />
    } @else if (!companies.length) {
      <section>
        <h2>Start with a company</h2>
        <p>Add a Company Context to save your style guide and post ideas.</p>
        <a routerLink="/company-contexts">Open Company Contexts</a>
      </section>
    } @else if (!selected.length) {
      <p role="alert">This company is unavailable. Choose another company.</p>
    }
    @for (c of selected; track c.id) {
      <app-post-recommendations [standalonePage]="true" [contextId]="c.id" [company]="c.name" />
    }
  `,
})
export class PostsPageComponent {
  private approvedSwitch?: string;
  private navigationVersion = 0;
  private readonly recommendations = viewChild(PostRecommendationsComponent);
  private readonly route = inject(ActivatedRoute);
  private router = inject(Router);
  private cd = inject(ChangeDetectorRef);
  companies: Company[] = [];
  selected: Company[] = [];
  private requested: string | null = null;
  loading = true;
  error = '';

  private readonly api = inject(ApiService);
  private readonly destroy = inject(DestroyRef);
  constructor() {
    // Resolve bookmarks and browser navigation only against the signed-in user's companies.
    this.route.queryParamMap.pipe(takeUntilDestroyed())
      .subscribe(async (params) => {
        const version = ++this.navigationVersion;
        const requested = params.get('company');
        const next = requested || this.companies[0]?.id;
        const current = this.selected[0]?.id;
        // History navigation can change the company without touching the selector.
        const confirmed = next === this.approvedSwitch;
        this.approvedSwitch = undefined;
        const prompt = !confirmed && current && current !== next
          ? this.recommendations()?.confirmCompanySwitch(() => this.switchContext(next))
          : undefined;
        const accepted = prompt ? await prompt : true;
        if (this.destroy.destroyed || version !== this.navigationVersion) return;
        if (!accepted) {
          void this.router.navigate([], {
            relativeTo: this.route,
            queryParams: { company: this.requested },
            queryParamsHandling: 'merge',
            replaceUrl: true,
          });
          return;
        }
        this.requested = requested;
        this.select();
      });
    this.loadCompanies();
  }

  loadCompanies() {
    this.error = '';
    this.loading = true;
    this.api.listContexts()
      .pipe(takeUntilDestroyed(this.destroy))
      .subscribe({
        next: (rows) => {
          this.loading = false;
          this.companies = rows;
          this.select();
        },
        error: (error) => {
          this.loading = false;
          this.error = requestMessage(error, 'Unable to load Company Contexts.');
          this.cd.markForCheck();
        },
      });
  }
  private select() {
    // Key the child by company so prior selections, drafts and in-flight responses cannot leak.
    this.selected = this.requested
      ? this.companies.filter((c) => c.id === this.requested)
      : this.companies.slice(0, 1);
    this.cd.markForCheck();
  }
  private switchContext(target?: string) {
    return [this.navigationVersion, this.selected[0]?.id, this.companies.find(c => c.id === target)];
  }

  async change(company: string, control?: HTMLSelectElement) {
    if (this.selected[0]?.id === company) return;
    const prompt = this.recommendations()?.confirmCompanySwitch(() => this.switchContext(company));
    if (prompt) {
      if (control) control.value = this.selected[0]?.id ?? '';
      if (!await prompt) return;
      if (control) control.value = company;
    }
    this.approvedSwitch = company;
    this.router.navigate(['/post-recommendations'], { queryParams: { company } });
  }
}
