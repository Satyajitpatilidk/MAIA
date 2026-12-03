import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, Router } from '@angular/router';
import { of } from 'rxjs';

import { ApiService } from '../../core/api.service';
import { ReportsComponent } from './reports.component';

describe('ReportsComponent', () => {
  it('loads private reports and opens saved version content', async () => {
    const api = {
      getReportOptions: vi.fn().mockReturnValue(of({ jobs: [], report_types: [], formats: [] })),
      listReports: vi.fn().mockReturnValue(of({
        items: [{
          id: 'report-1',
          title: 'Northstar Overview',
          report_type: 'COMPANY_RESEARCH',
          status: 'READY',
          updated_at: '2025-01-01T00:00:00Z',
          latest_version: { version_number: 1, files: [{ id: 'file-1' }] },
        }],
      })),
      getReport: vi.fn().mockReturnValue(of({
        id: 'report-1',
        title: 'Northstar Overview',
        report_type: 'COMPANY_RESEARCH',
        status: 'READY',
        updated_at: '2025-01-01T00:00:00Z',
        versions: [{ id: 'version-1', version_number: 1, status: 'READY' }],
        latest_version: { id: 'version-1', version_number: 1, status: 'READY' },
      })),
      getReportVersionPreview: vi.fn().mockReturnValue(of({
        version_id: 'version-1',
        version_number: 1,
        status: 'READY',
        content: {
          iteration_number: 1,
          counts: { selected_findings: 1 },
          sections: [{ key: 'key_findings', title: 'Key Findings', paragraphs: ['Saved evidence'] }],
          sources: [],
        },
        files: [],
      })),
    };
    await TestBed.configureTestingModule({
      imports: [ReportsComponent],
      providers: [
        { provide: ApiService, useValue: api },
        { provide: ActivatedRoute, useValue: { snapshot: { url: [{ path: 'reports' }] } } },
        { provide: Router, useValue: { navigate: vi.fn() } },
      ],
    }).compileComponents();

    const fixture = TestBed.createComponent(ReportsComponent);
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('Northstar Overview');
    fixture.nativeElement.querySelector('.report-title').click();
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(api.getReport).toHaveBeenCalledWith('report-1');
    expect(fixture.nativeElement.textContent).toContain('Saved evidence');
  });

  it('loads the owner file catalog when the Files route is active', async () => {
    const api = {
      listFiles: vi.fn().mockReturnValue(of({
        items: [{
          id: 'asset-1',
          filename: 'market-report.csv',
          category: 'GENERATED_REPORT',
          content_type: 'text/csv',
          size_bytes: 128,
          created_at: '2025-01-01T00:00:00Z',
        }],
      })),
    };
    await TestBed.configureTestingModule({
      imports: [ReportsComponent],
      providers: [
        { provide: ApiService, useValue: api },
        { provide: ActivatedRoute, useValue: { snapshot: { url: [{ path: 'files' }] } } },
        { provide: Router, useValue: { navigate: vi.fn() } },
      ],
    }).compileComponents();

    const fixture = TestBed.createComponent(ReportsComponent);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    expect(api.listFiles).toHaveBeenCalled();
    expect(fixture.nativeElement.textContent).toContain('market-report.csv');
  });
});
