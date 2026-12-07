import { CommonModule } from '@angular/common';
import { Component, Input } from '@angular/core';

export interface PostAnalysisReport {
  sample_size: number;
  dated_count: number;
  likes_count: number;
  comments_count: number;
  first_post: string | null;
  last_post: string | null;
  cohorts: {
    format: string;
    week_start: string;
    post_count: number;
    median_likes: number;
    median_comments: number;
  }[];
  insights: {
    id: number;
    kind: 'recurring_pattern' | 'single_example';
    title: string;
    buyer: string;
    buyer_basis: 'explicit' | 'inferred' | 'unknown';
    observation: string;
    implication: string;
    uncertainty: string;
    evidence: { post_id: number; quote: string; permalink: string }[];
  }[];
  experiments: {
    insight_id: number;
    title: string;
    audience: string;
    control: string;
    variant: string;
    keep_constant: string;
    metric: string;
    comparison_rule: string;
  }[];
  limitations: string[];
}

@Component({
  selector: 'app-post-analysis-report',
  standalone: true,
  imports: [CommonModule],
  templateUrl: './post-analysis-report.component.html',
  styleUrl: './post-analysis-report.component.scss',
})
export class PostAnalysisReportComponent {
  @Input({ required: true }) report!: PostAnalysisReport;

  insightTitle(id: number): string | undefined {
    return this.report.insights.find(insight => insight.id === id)?.title;
  }
}
