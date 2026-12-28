import { editor } from '../../core/unsaved';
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
  selector: 'app-discovery-session',
  standalone: true,
  imports: [RequestStateComponent, DialogDirective, CommonModule, FormsModule, RouterLink],
  templateUrl: './discovery-session.component.html',
  styleUrl: './discovery-session.component.scss',
})
export class DiscoverySessionComponent implements OnInit {
  private singleEdits = editor('the candidate decision', () =>
    this.singleTarget && this.singleNote && [this.singleTarget.id,this.singleDecision,this.singleNote]);
  private bulkEdits = editor('the bulk decision', () =>
    this.bulkModalOpen && this.bulkNote && [this.bulkMode,this.bulkNote]);
  private selectionEdits = editor('the candidate selection', () =>
    this.selectedCandidateIds.size && this.selectedCandidateIds);
  dismissSingle() { if (!this.singleEdits.intercept(() => this.singleTarget = null)) this.singleTarget = null; }
  dismissBulk() { if (!this.bulkEdits.intercept(() => this.bulkModalOpen = false)) this.bulkModalOpen = false; }
  readonly workspaceAccess = injectAccess(WorkspaceAccess);
  private route = inject(ActivatedRoute);
  private api = inject(ApiService);
  private cdr = inject(ChangeDetectorRef);

  sessionId = '';
  loading = true;
  running = false;
  saving = false;
  loadFailed = false;
  error = '';
  notice = '';

  session: any = null;
  statusFilter: 'ALL' | 'PENDING' | 'APPROVED' | 'REJECTED' = 'ALL';
  selectedCandidateIds = new Set<string>();
  expandedEvidenceId = '';

  // Single decision modal
  singleTarget: any = null;
  singleDecision: 'APPROVED' | 'REJECTED' = 'APPROVED';
  singleNote = '';

  // Bulk confirmation preview modal
  bulkModalOpen = false;
  bulkMode: 'APPROVED' | 'REJECTED' = 'APPROVED';
  bulkPreview: any = null;
  bulkNote = '';

  ngOnInit(): void {
    this.route.paramMap.subscribe((params) => {
      const id = params.get('id') || '';
      if (id && id !== this.sessionId) {
        this.sessionId = id;
        this.loadSession();
      }
    });
  }

  loadSession(): void {
    this.loadFailed = false;
    this.loading = true;
    this.error = '';
    this.api.getDiscoverySession(this.sessionId).subscribe({
      next: (res) => {
        this.session = res;
        this.loading = false;
        this.selectedCandidateIds.clear();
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

  runTiers(tiers?: string[], isRetry = false): void {
    this.running = true;
    this.error = '';
    this.api.runDiscoverySession(this.sessionId, { tiers, is_retry: isRetry }).subscribe({
      next: (res) => {
        this.session = res;
        this.running = false;
        this.showNotice(tiers?.length ? `Executed tier ${tiers.join(', ')}.` : 'Discovery execution complete.');
      },
      error: (err) => {
        this.running = false;
        this.error = this.readError(err);
        this.cdr.detectChanges();
      },
    });
  }

  decideFocus(area: string, decision: 'APPROVED' | 'REJECTED'): void {
    this.saving = true;
    this.api.decideFocusArea(this.sessionId, area, decision).subscribe({
      next: (res) => {
        this.session = res;
        this.saving = false;
        this.showNotice(`Research focus "${area}" ${decision.toLowerCase()}.`);
      },
      error: (err) => {
        this.saving = false;
        this.error = this.readError(err);
        this.cdr.detectChanges();
      },
    });
  }

  filteredCandidates(): any[] {
    const all = this.session?.candidates || [];
    if (this.statusFilter === 'ALL') return all;
    return all.filter((c: any) => c.review_status === this.statusFilter);
  }

  pendingCandidates(): any[] {
    return (this.session?.candidates || []).filter((c: any) => c.review_status === 'PENDING');
  }

  bestCompetitors(): any[] {
    const priority: Record<string, number> = { DIRECT: 0, INDIRECT: 1 };
    return [...(this.session?.candidates || [])]
      .filter((candidate: any) => candidate.review_status !== 'REJECTED'
        && (candidate.match_evidence_checked || candidate.is_simulated)
        && Object.hasOwn(priority, candidate.classification))
      .sort((a: any, b: any) => (priority[a.classification] ?? 3) - (priority[b.classification] ?? 3)
        || (Number(b.confidence) || 0) - (Number(a.confidence) || 0))
      .slice(0, 5);
  }

  toggleCandidate(id: string): void {
    if (this.selectedCandidateIds.has(id)) this.selectedCandidateIds.delete(id);
    else this.selectedCandidateIds.add(id);
  }

  selectAllPending(): void {
    this.selectedCandidateIds = new Set(this.pendingCandidates().map((c: any) => c.id));
  }

  clearSelection(): void {
    this.selectedCandidateIds.clear();
  }

  openSingleDecision(candidate: any, decision: 'APPROVED' | 'REJECTED'): void {
    this.singleTarget = candidate;
    this.singleDecision = decision;
    this.singleNote = '';
  }

  submitSingleDecision(): void {
    if (!this.singleTarget) return;
    this.saving = true;
    this.error = '';
    this.api.decideCandidate(this.singleTarget.id, this.singleDecision, this.singleNote).subscribe({
      next: () => {
        const name = this.singleTarget.name;
        this.singleTarget = null;
        this.saving = false;
        this.showNotice(
          this.singleDecision === 'APPROVED'
            ? `"${name}" approved into Competitor Directory (crawl URL approval remains separate).`
            : `"${name}" rejected and retained in Discovery History.`,
        );
        this.loadSession();
      },
      error: (err) => {
        this.saving = false;
        this.error = this.readError(err);
        this.cdr.detectChanges();
      },
    });
  }

  openBulkPreview(decision: 'APPROVED' | 'REJECTED'): void {
    if (!this.selectedCandidateIds.size) return;
    this.bulkMode = decision;
    this.bulkNote = '';
    this.bulkPreview = null;
    this.saving = true;
    this.error = '';
    const decisions = Array.from(this.selectedCandidateIds).map((candidate_id) => ({
      candidate_id,
      decision,
    }));
    this.api.previewBulkDecision(this.sessionId, decisions).subscribe({
      next: (preview) => {
        this.saving = false;
        this.bulkPreview = preview;
        this.bulkModalOpen = true;
        this.cdr.detectChanges();
      },
      error: (err) => {
        this.saving = false;
        this.error = this.readError(err);
        this.cdr.detectChanges();
      },
    });
  }

  confirmBulkDecision(): void {
    if (!this.bulkPreview?.can_apply) return;
    this.saving = true;
    this.error = '';
    const decisions = Array.from(this.selectedCandidateIds).map((candidate_id) => ({
      candidate_id,
      decision: this.bulkMode,
      note: this.bulkNote || undefined,
    }));
    this.api.applyBulkDecision(this.sessionId, decisions).subscribe({
      next: (res) => {
        this.saving = false;
        this.bulkModalOpen = false;
        this.showNotice(`Bulk review complete: ${res.approved} approved, ${res.rejected} rejected.`);
        this.loadSession();
      },
      error: (err) => {
        this.saving = false;
        this.error = this.readError(err);
        this.cdr.detectChanges();
      },
    });
  }

  formatLocation(loc: any): string {
    if (!loc) return '—';
    const parts = [loc.city, loc.state, loc.country].filter(Boolean);
    return parts.length ? parts.join(', ') : loc.scope_label || '—';
  }

  private showNotice(text: string): void {
    this.notice = text;
    this.cdr.detectChanges();
    setTimeout(() => {
      this.notice = '';
      this.cdr.detectChanges();
    }, 4000);
  }

  private readError(err: any): string {
    return requestMessage(err);
  }
}
