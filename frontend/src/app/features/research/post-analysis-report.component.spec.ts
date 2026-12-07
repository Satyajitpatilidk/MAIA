import { TestBed } from '@angular/core/testing';
import { PostAnalysisReport, PostAnalysisReportComponent } from './post-analysis-report.component';

describe('PostAnalysisReportComponent', () => {
  const report: PostAnalysisReport = {
    sample_size: 2, dated_count: 2, likes_count: 2, comments_count: 2,
    first_post: '2026-11-16', last_post: '2026-11-18',
    cohorts: [{ format: 'REEL', week_start: '2026-11-16', post_count: 2, median_likes: 4, median_comments: 1 }],
    insights: [{
      id: 1, kind: 'single_example', title: 'Trace one heat', buyer: 'Foundry managers', buyer_basis: 'inferred',
      observation: 'The caption describes tracing a rejected casting.',
      implication: 'A concrete workflow may make the feature easier to evaluate.',
      uncertainty: 'We cannot tell whether the post drove demos.',
      evidence: [{ post_id: 1, quote: 'trace a rejected casting', permalink: 'https://www.instagram.com/reel/one/' }],
    }],
    experiments: [{
      insight_id: 1, title: 'Test a problem-led opening', audience: 'Foundry managers',
      control: 'Lead with the feature.', variant: 'Lead with a rejected casting.',
      keep_constant: 'Keep the footage and CTA.', metric: 'Qualified demo requests',
      comparison_rule: 'Compare requests per 1,000 impressions after seven days.',
    }],
    limitations: ['The sample cannot establish conversions.'],
  };

  it('shows quoted evidence, uncertainty, engagement cohorts and test instructions', () => {
    const fixture = TestBed.createComponent(PostAnalysisReportComponent);
    fixture.componentRef.setInput('report', report);
    fixture.detectChanges();

    const view: HTMLElement = fixture.nativeElement;
    expect(view.textContent).toContain('Median likes');
    expect(view.textContent).toContain('Why it may matter');
    expect(view.textContent).toContain('We cannot tell whether the post drove demos.');
    expect(view.querySelector('blockquote a')?.getAttribute('href')).toBe('https://www.instagram.com/reel/one/');
    expect(view.textContent).toContain('Qualified demo requests');
    expect(view.textContent).toContain('Compare requests per 1,000 impressions after seven days.');
  });

  it('does not show a comparison table when no cohort qualifies', () => {
    const fixture = TestBed.createComponent(PostAnalysisReportComponent);
    fixture.componentRef.setInput('report', { ...report, cohorts: [], insights: [], experiments: [] });
    fixture.detectChanges();
    expect(fixture.nativeElement.querySelector('table')).toBeNull();
    expect(fixture.nativeElement.textContent).toContain('both counts visible');
  });
});
