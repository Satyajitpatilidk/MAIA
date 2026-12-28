import { watchEdits } from '../../core/unsaved';
import { RequestStateComponent } from '../../shared/request-state.component';
import { requestMessage } from '../../core/request-message';
import { inject as injectAccess } from '@angular/core';
import { WorkspaceAccess } from '../../core/workspace-access';
import { DialogDirective } from '../../shared/dialog.directive';
import { ChangeDetectorRef, Component, OnInit, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';

import { ApiService } from '../../core/api.service';

type ExportFormat = 'PDF' | 'DOCX' | 'XLSX' | 'CSV';

@Component({
  selector: 'app-reports',
  standalone: true,
  imports: [RequestStateComponent, DialogDirective, CommonModule, FormsModule],
  templateUrl: './reports.component.html',
  styleUrl: './reports.component.scss',
})
export class ReportsComponent implements OnInit {
  private readonly formEdits = watchEdits('the report', () =>
    [this.formTitle,this.formReportType,this.formJobId,this.selectedCompetitorIds,this.selectedFormats],
    '[misaDialog] input,[misaDialog] select');
  dismissForm() { this.formEdits.leave(() => this.closeReportForm()); }
  readonly workspaceAccess = injectAccess(WorkspaceAccess);
  private readonly api = inject(ApiService);
  private readonly cdr = inject(ChangeDetectorRef);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);

  mode: 'reports' | 'files' = 'reports';
  loading = true;
  submitting = false;
  loadFailed = false;
  error = '';
  notice = '';
  options: any = { jobs: [], report_types: [], formats: [] };
  reports: any[] = [];
  files: any[] = [];
  reportSearch = '';
  fileSearch = '';
  fileCategory = '';
  reportTypeFilter = '';
  reportStatusFilter = '';
  reportOffset = 0;
  fileOffset = 0;
  readonly pageSize = 20;
  reportTotal = 0;
  fileTotal = 0;
  selectedReport: any = null;
  selectedVersion: any = null;
  selectedFile: any = null;
  reportFormOpen = false;
  creatingVersion = false;
  formTitle = '';
  formJobId = '';
  formReportType = 'COMPETITOR_ANALYSIS';
  selectedCompetitorIds = new Set<string>();
  selectedFormats = new Set<ExportFormat>(['PDF']);

  ngOnInit(): void {
    this.mode = this.route.snapshot.url[0]?.path === 'files' ? 'files' : 'reports';
    this.refresh();
  }

  refresh(): void {
    this.error = '';
    this.loadFailed = false;
    this.loading = true;
    if (this.mode === 'files') {
      this.loadFiles();
      return;
    }
    this.api.getReportOptions().subscribe({
      next: (options) => {
        this.options = options;
        this.api.listReports({
          search: this.reportSearch.trim() || undefined,
          report_type: this.reportTypeFilter || undefined,
          status: this.reportStatusFilter || undefined,
          limit: this.pageSize,
          offset: this.reportOffset,
        }).subscribe({
          next: (result) => {
            this.reports = result.items || [];
            this.reportTotal = result.total || 0;
            this.loading = false;
            this.cdr.detectChanges();
          },
          error: (error) => this.fail(error),
        });
      },
      error: (error) => this.fail(error),
    });
  }

  loadFiles(): void {
    this.error = '';
    this.loadFailed = false;
    this.loading = true;
    this.api
      .listFiles({
        search: this.fileSearch.trim() || undefined,
        category: this.fileCategory || undefined,
        limit: this.pageSize,
        offset: this.fileOffset,
      })
      .subscribe({
        next: (result) => {
          this.files = result.items || [];
          this.fileTotal = result.total || 0;
          this.loading = false;
          this.cdr.detectChanges();
        },
        error: (error) => this.fail(error),
      });
  }

  get selectedJob(): any {
    return this.options.jobs.find((job: any) => job.id === this.formJobId) || null;
  }

  get canCreateReport(): boolean {
    return this.options.jobs.some(
      (job: any) => job.current_iteration_id && job.available_report_types?.length,
    );
  }

  startReport(): void {
    this.creatingVersion = false;
    this.selectedReport = null;
    this.formTitle = '';
    const job = this.options.jobs.find((item: any) => item.available_report_types?.length)
      || this.options.jobs[0];
    this.formJobId = job?.id || '';
    this.formReportType = job?.available_report_types?.[0] || '';
    this.setJobCompetitors();
    this.selectedFormats = new Set<ExportFormat>(['PDF']);
    this.formEdits.saved(); this.reportFormOpen = true;
  }

  startNewVersion(): void {
    if (!this.selectedReport) return;
    this.creatingVersion = true;
    this.formTitle = this.selectedReport.title;
    this.formJobId = this.selectedReport.research_job_id;
    this.formReportType = this.selectedReport.report_type;
    this.selectedCompetitorIds = new Set(
      this.selectedJob?.competitors?.map((competitor: any) => competitor.id)
        || this.selectedReport.competitor_ids
        || [],
    );
    this.selectedFormats = new Set<ExportFormat>(['PDF']);
    this.formEdits.saved(); this.reportFormOpen = true;
  }

  closeReportForm(): void {
    this.formEdits.saved(); this.reportFormOpen = false;
  }

  onJobChanged(): void {
    this.setJobCompetitors();
    this.formReportType = this.selectedJob?.available_report_types?.[0] || '';
  }

  private setJobCompetitors(): void {
    this.selectedCompetitorIds = new Set(
      (this.selectedJob?.competitors || []).map((competitor: any) => competitor.id),
    );
  }

  toggleCompetitor(id: string): void {
    if (this.selectedCompetitorIds.has(id)) this.selectedCompetitorIds.delete(id);
    else this.selectedCompetitorIds.add(id);
  }

  toggleFormat(format: ExportFormat): void {
    if (this.selectedFormats.has(format)) this.selectedFormats.delete(format);
    else this.selectedFormats.add(format);
  }

  submitReport(): void {
    const job = this.selectedJob;
    const iterationId = job?.current_iteration_id
      || (this.creatingVersion ? this.selectedReport?.iteration_id : null);
    if (!iterationId) {
      this.error = 'The selected research job has no completed current iteration.';
      return;
    }
    if (!this.formTitle.trim()) {
      this.error = 'Enter a report title.';
      return;
    }
    if (!this.formReportType) {
      this.error = 'Select a report type supported by the completed research.';
      return;
    }
    if (!this.selectedFormats.size) {
      this.error = 'Select at least one export format.';
      return;
    }
    this.error = '';
    this.submitting = true;
    const sections: string[] = [];
    const payload = {
      title: this.formTitle.trim(),
      report_type: this.formReportType,
      research_job_id: job?.id || this.selectedReport?.research_job_id,
      iteration_id: iterationId,
      competitor_ids: Array.from(this.selectedCompetitorIds),
      sections,
      formats: Array.from(this.selectedFormats),
    };
    const request = this.creatingVersion && this.selectedReport
      ? this.api.createReportVersion(this.selectedReport.id, {
          iteration_id: payload.iteration_id,
          competitor_ids: payload.competitor_ids,
          sections: payload.sections,
          formats: payload.formats,
        })
      : this.api.createReport(payload);
    request.subscribe({
      next: (report) => {
        this.submitting = false;
        this.formEdits.saved(); this.reportFormOpen = false;
        this.notice = report.status === 'READY'
          ? 'Report and exports are ready.'
          : 'Report saved. Exports are still generating.';
        this.refresh();
        if (report.id) this.openReport(report.id);
      },
      error: (error) => {
        this.submitting = false;
        this.fail(error);
      },
    });
  }

  openReport(reportId: string): void {
    this.error = '';
    this.api.getReport(reportId).subscribe({
      next: (report) => {
        this.selectedReport = report;
        const latest = report.latest_version;
        if (latest) this.selectVersion(latest);
        else {
          this.selectedVersion = null;
          this.cdr.detectChanges();
        }
      },
      error: (error) => this.fail(error),
    });
  }

  closeReport(): void {
    this.selectedReport = null;
    this.selectedVersion = null;
  }

  selectVersion(version: any): void {
    if (!this.selectedReport || !version || this.workspaceAccess.denied('reports:version.preview')) return;
    this.api.getReportVersionPreview(this.selectedReport.id, version.id).subscribe({
      next: (preview) => {
        this.selectedVersion = preview;
        this.cdr.detectChanges();
      },
      error: (error) => this.fail(error),
    });
  }

  openFile(file: any): void {
    this.selectedFile = null;
    this.error = '';
    this.api.previewFile(file.id).subscribe({
      next: (preview) => {
        this.selectedFile = preview;
        this.cdr.detectChanges();
      },
      error: (error) => this.fail(error),
    });
  }

  closeFile(): void {
    this.selectedFile = null;
  }

  download(file: any): void {
    this.api.downloadFile(file.id).subscribe({
      next: (blob) => {
        const url = URL.createObjectURL(blob);
        const anchor = document.createElement('a');
        anchor.href = url;
        anchor.download = file.filename;
        anchor.click();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      },
      error: (error) => this.fail(error),
    });
  }

  navigate(mode: 'reports' | 'files'): void {
    this.router.navigate([`/${mode}`]);
    this.mode = mode;
    this.selectedReport = null;
    this.selectedFile = null;
    this.refresh();
  }

  searchReports(): void {
    this.reportOffset = 0;
    this.refresh();
  }

  searchFiles(): void {
    this.fileOffset = 0;
    this.loadFiles();
  }

  previousPage(): void {
    if (this.mode === 'reports' && this.reportOffset > 0) {
      this.reportOffset = Math.max(0, this.reportOffset - this.pageSize);
      this.refresh();
    } else if (this.mode === 'files' && this.fileOffset > 0) {
      this.fileOffset = Math.max(0, this.fileOffset - this.pageSize);
      this.loadFiles();
    }
  }

  nextPage(): void {
    if (this.mode === 'reports' && this.reportOffset + this.pageSize < this.reportTotal) {
      this.reportOffset += this.pageSize;
      this.refresh();
    } else if (this.mode === 'files' && this.fileOffset + this.pageSize < this.fileTotal) {
      this.fileOffset += this.pageSize;
      this.loadFiles();
    }
  }

  private fail(error: any): void {
    this.loadFailed = this.loading;
    this.loading = false;
    this.submitting = false;
    this.error = requestMessage(error, 'The request could not be completed.');
    this.cdr.detectChanges();
  }
}
