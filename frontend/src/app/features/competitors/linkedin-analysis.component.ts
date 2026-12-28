import { editor, watchEdits } from '../../core/unsaved';
import { requestMessage } from '../../core/request-message';
import { inject as injectAccess } from '@angular/core';
import { WorkspaceAccess } from '../../core/workspace-access';
import { ChangeDetectorRef, Component, OnDestroy, OnInit, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';

import { ApiService } from '../../core/api.service';

interface ScreenshotDraft {
  file: File;
  preview: string;
}

const DEFAULT_PROMPT = `Analyze the LinkedIn post shown in the supplied screenshot or screenshots.

Competitor: {{competitor_name}}

Use only details that are visible in the screenshots. If multiple screenshots are provided, treat them as parts of the same post and combine them. Do not assume that separate screenshots represent separate posts.

Return these sections:

1. Post summary
Summarize the post’s main point in a few sentences.

2. Intended audience
Describe who the post appears to address and what visible clues support that interpretation.

3. Messaging and positioning
Analyze the tone, key message, and how the company or offering is positioned. Cite specific visible wording or visual elements.

4. Offer and call to action
Identify any offer or call to action. If none is visible, say so.

5. Creative and format
Describe the visible format, imagery, layout, and how they support the message.

6. Evidence and uncertainty
List the screenshot details that support your analysis. Call out anything cropped, unreadable, or missing. Do not invent engagement numbers, publication dates, audience demographics, or other details that are not visible.

7. Practical takeaway
Give one concise takeaway about this competitor’s LinkedIn approach, grounded in the supplied screenshots.

Keep observations separate from interpretation. Do not claim that the post performed well or caused a business result unless the screenshots provide evidence for that claim.`;

@Component({
  selector: 'app-linkedin-analysis',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterLink],
  templateUrl: './linkedin-analysis.component.html',
  styleUrl: './linkedin-analysis.component.scss',
})
export class LinkedInAnalysisComponent implements OnInit, OnDestroy {
  private readonly linkEdits = editor('the LinkedIn URL', () =>
    this.editingLink && this.profileUrl !== this.linkDraft && [this.competitorId,this.linkDraft]);
  private readonly analysisEdits = watchEdits('the analysis request', () =>
    [this.prompt,this.screenshots.map(s => s.file)], '#prompt-template,#analysis-prompt,input[type=file]');
  cancelLink() {
    const close = () => { this.editingLink = false; this.linkError = ''; this.cdr.markForCheck(); };
    if (!this.linkEdits.intercept(close)) close();
  }
  readonly workspaceAccess = injectAccess(WorkspaceAccess);
  private readonly route = inject(ActivatedRoute);
  private readonly api = inject(ApiService);
  private readonly cdr = inject(ChangeDetectorRef);

  competitorId = '';
  competitorName = 'Competitor';
  profileUrl = '';
  linkSource = '';
  linkDraft = '';
  linkError = '';
  editingLink = false;
  savingLink = false;
  profileLoaded = false;
  get searchUrl():string {
    return 'https://www.linkedin.com/search/results/companies/?keywords='+encodeURIComponent(this.competitorName);
  }
  prompt = '';
  promptTemplate = 'recommended';
  screenshots: ScreenshotDraft[] = [];
  analyses: any[] = [];
  currentAnalysis: any = null;
  storageReady = false;
  retentionDays:number|null = null;
  loading = true;
  private destroyed = false;
  submitting = false;
  error = '';
  notice = '';
  private pollHandle: ReturnType<typeof setTimeout> | null = null;
  private readonly objectUrls = new Set<string>();

  ngOnInit(): void {
    this.competitorId = this.route.snapshot.paramMap.get('id') || '';
    this.prompt = this.renderPrompt(DEFAULT_PROMPT);
    if (!this.competitorId) {
      this.loading = false;
      this.error = 'No competitor was selected.';
      return;
    }
    this.api.getCompetitorProfile(this.competitorId).subscribe({
      next: (profile) => {
        this.competitorName = profile?.competitor?.name || 'Competitor';
        const link = profile?.social_media?.linkedin_company;
        this.setProfileLink(link?.url,link?.source);
        this.profileLoaded = true;
        this.prompt = this.renderPrompt(DEFAULT_PROMPT);
        this.cdr.detectChanges();
      },
      error: () => {
        this.linkError = 'Could not load the company profile. Refresh this page to retry.';
        this.cdr.markForCheck();
      },
    });
    this.loadHistory();
  }

  private setProfileLink(url:string | undefined,source:string) {
    this.profileUrl = url && /^https:\/\/www\.linkedin\.com\/company\/[a-z0-9_-]+\/$/i.test(url) ? url : '';
    this.linkSource = source === 'domain' ? 'Matched by company website'
      : source === 'website' ? 'Found on the website. Check the company before using it.' : 'Saved company link';
  }

  saveProfileLink() {
    if (this.savingLink || !this.linkDraft.trim()) return;
    this.savingLink = true;
    this.linkError = '';
    this.api.updateCompetitor(this.competitorId,{profile:{linkedin_company_url:this.linkDraft.trim()}}).subscribe({
      next: row => {
        this.savingLink = false;
        this.setProfileLink(row.profile?.linkedin_company_url,'saved');
        this.editingLink = false;
        this.cdr.markForCheck();
      },
      error: err => {
        this.savingLink = false;
        this.linkError = requestMessage(err, 'Could not save the LinkedIn company link.');
        this.cdr.markForCheck();
      }
    });
  }

  ngOnDestroy(): void {
    this.destroyed = true;
    if (this.pollHandle) clearTimeout(this.pollHandle);
    for (const url of this.objectUrls) URL.revokeObjectURL(url);
  }

  get totalScreenshotBytes(): number {
    return this.screenshots.reduce((total, item) => total + item.file.size, 0);
  }

  usePromptTemplate(template: string): void {
    this.promptTemplate = template;
    if (template === 'recommended') this.prompt = this.renderPrompt(DEFAULT_PROMPT);
    if (template === 'message') {
      this.prompt = this.renderPrompt(`Analyze the LinkedIn post shown in the screenshot or screenshots for {{competitor_name}}.

Use only visible evidence. Treat multiple screenshots as parts of the same post. Explain the main message, tone, intended audience, positioning, visible offer and call to action. Cite the visible wording or design details behind each observation. Separate observation from interpretation, identify anything cropped or unreadable, and do not invent engagement, dates, demographics, or performance results.`);
    }
    if (template === 'creative') {
      this.prompt = this.renderPrompt(`Analyze the creative approach in the supplied LinkedIn screenshot or screenshots for {{competitor_name}}.

Treat multiple screenshots as one post. Describe the visual hierarchy, format, imagery, copy, tone, hook, offer, and call to action. Explain how the visible creative choices support the message and likely audience. Ground observations in screenshot details, separate fact from interpretation, and call out missing or unreadable details instead of guessing.`);
    }
    this.cdr.detectChanges();
  }

  onFilesSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    const files = Array.from(input.files || []);
    input.value = '';
    this.addScreenshots(files);
  }

  onPaste(event: ClipboardEvent): void {
    const items = Array.from(event.clipboardData?.items || []);
    const imageFiles = items.filter((item) => item.kind === 'file' && item.type.startsWith('image/'))
      .map((item) => item.getAsFile()).filter((file): file is File => !!file);
    if (imageFiles.length) {
      event.preventDefault();
      this.addScreenshots(imageFiles);
    }
  }

  removeScreenshot(index: number): void {
    this.analysisEdits.begin();
    const [removed] = this.screenshots.splice(index, 1);
    if (removed) URL.revokeObjectURL(removed.preview);
  }

  moveScreenshot(index: number, delta: number): void {
    const target = index + delta;
    if (target < 0 || target >= this.screenshots.length) return;
    const [item] = this.screenshots.splice(index, 1);
    this.screenshots.splice(target, 0, item);
  }

  private encode(file: File): Promise<string> {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        const encoded = String(reader.result).split(',', 2)[1];
        if (encoded) resolve(encoded);
        else reject(new Error('Image data unavailable'));
      };
      reader.onerror = reader.onabort = () => reject(new Error('Image read failed'));
      reader.readAsDataURL(file);
    });
  }

  async submitAnalysis(): Promise<void> {
    if (this.submitting || !this.canSubmit) return;
    this.error = '';
    this.notice = '';
    this.submitting = true;
    const prompt = this.prompt.trim();
    const files = this.screenshots.map(item => item.file);
    let encoded: string[];
    try {
      encoded = await Promise.all(files.map(file => this.encode(file)));
    } catch {
      this.submitting = false;
      this.error = 'Could not read the screenshots. Re-add them and try again.';
      if (!this.destroyed) this.cdr.markForCheck();
      return;
    }
    if (this.destroyed) return;
    const payload = {
      prompt,
      images: files.map((file, index) => ({
        filename: file.name || 'pasted-screenshot.png',
        content_type: file.type,
        data_base64: encoded[index],
      })),
    };
    this.api.createLinkedInAnalysis(this.competitorId, payload).subscribe({
      next: (analysis) => {
        this.analysisEdits.saved();
        this.currentAnalysis = analysis;
        this.analyses = [analysis, ...this.analyses];
        this.submitting = false;
        this.notice = 'Analysis started. You can leave this page; the result will be saved in this competitor’s history.';
        this.pollAnalysis(analysis.id);
        this.cdr.detectChanges();
      },
      error: (err) => {
        this.submitting = false;
        this.error = this.readError(err);
        this.cdr.detectChanges();
      },
    });
  }

  get canSubmit(): boolean {
    return this.storageReady && this.prompt.trim().length <= 12000 && this.prompt.trim().length >= 20 && this.screenshots.length > 0
      && this.screenshots.length <= 5 && this.totalScreenshotBytes <= 12 * 1024 * 1024
      && this.screenshots.every((item) => ['image/png', 'image/jpeg', 'image/webp'].includes(item.file.type));
  }

  private addScreenshots(files: File[]): void {
    this.analysisEdits.begin();
    this.error = '';
    const allowed = files.filter((file) => ['image/png', 'image/jpeg', 'image/webp'].includes(file.type));
    if (allowed.length !== files.length) this.error = 'Use PNG, JPEG, or WebP screenshots.';
    if (this.screenshots.length + allowed.length > 5) {
      this.error = 'Add no more than 5 screenshots for one post.';
      return;
    }
    for (const file of allowed) {
      if (file.size === 0 || file.size > 4 * 1024 * 1024) {
        this.error = 'Each screenshot must be under 4 MB.';
        continue;
      }
      const preview = URL.createObjectURL(file);
      this.objectUrls.add(preview);
      this.screenshots.push({ file, preview });
    }
    if (this.totalScreenshotBytes > 12 * 1024 * 1024) this.error = 'Screenshots for one post must total 12 MB or less.';
    this.cdr.detectChanges();
  }

  loadHistory(): void {
    this.loading = true;
    this.error = '';
    this.storageReady = false;
    this.api.listLinkedInAnalyses(this.competitorId).subscribe({
      next: (rows) => {
        this.loading = false;
        this.storageReady = true;
        this.retentionDays = rows.retention_days ?? null;
        this.analyses = Array.isArray(rows) ? rows : rows.items;
        for (const analysis of this.analyses) this.loadAnalysisImagePreviews(analysis);
        this.cdr.detectChanges();
      },
      error: err => {
        this.loading = false;
        this.error = this.readError(err);
        this.cdr.markForCheck();
      },
    });
  }

  private pollAnalysis(id: string): void {
    this.pollHandle = setTimeout(() => {
      this.api.getLinkedInAnalysis(id).subscribe({
        next: (analysis) => {
          this.currentAnalysis = analysis;
          const index = this.analyses.findIndex((item) => item.id === id);
          if (index >= 0) this.analyses[index] = { ...this.analyses[index], ...analysis };
          if (analysis.status === 'QUEUED' || analysis.status === 'RUNNING') this.pollAnalysis(id);
          else {
            this.notice = analysis.status === 'COMPLETED' ? 'Analysis completed.' : '';
            this.loadAnalysisImagePreviews(analysis);
          }
          this.cdr.detectChanges();
        },
        error: err => {
          this.pollHandle = null;
          this.notice = '';
          this.error = this.readError(err);
          this.currentAnalysis = null;
          this.cdr.markForCheck();
        },
      });
    }, 1200);
  }

  private loadAnalysisImagePreviews(analysis: any): void {
    if (analysis.previewUrls || !analysis.images?.length) return;
    analysis.previewUrls = new Array(analysis.images.length).fill('');
    analysis.images.forEach((_image: any, index: number) => {
      this.api.getLinkedInAnalysisImage(analysis.id, index).subscribe({
        next: (blob) => {
          const url = URL.createObjectURL(blob);
          this.objectUrls.add(url);
          analysis.previewUrls[index] = url;
          this.cdr.detectChanges();
        },
      });
    });
  }

  private renderPrompt(template: string): string {
    return template.replaceAll('{{competitor_name}}', this.competitorName);
  }

  private readError(err: any): string {
    return requestMessage(err, 'Could not load or start LinkedIn analysis.');
  }
}
