import { editor } from '../../core/unsaved';
import { requestMessage } from '../../core/request-message';
import { inject as injectAccess } from '@angular/core';
import { WorkspaceAccess } from '../../core/workspace-access';
import { CommonModule } from '@angular/common';
import { ChangeDetectorRef, Component, Input, OnChanges, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { ApiService } from '../../core/api.service';

interface CollectedPost {
  id: string;
  caption: string | null;
  media_type: string | null;
  timestamp: string | null;
  permalink: string | null;
  like_count: number | null;
  comments_count: number | null;
  view_count: number | null;
  post_type: string;
  tags: string[];
}

export interface InstagramReviewSnapshot {
  account_mode: 'company' | 'competitor';
  profile: {
    id: string | null;
    username: string;
    name: string | null;
    biography: string | null;
    website: string | null;
    account_type: string | null;
    followers_count: number | null;
    follows_count: number | null;
    media_count: number | null;
  };
  posts: CollectedPost[];
  insights: Record<string, number>;
  post_types: Record<string, string>;
}

@Component({
  selector: 'app-instagram-review',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './instagram-review.component.html',
  styleUrl: './instagram-review.component.scss',
})
export class InstagramReviewComponent implements OnChanges {
  private submitted = false;
  private readonly edits = editor('Instagram review', () => !this.submitted &&
    (this.objective || this.chosen.size) && [this.objective,this.chosen]);
  readonly workspaceAccess = injectAccess(WorkspaceAccess);
  @Input({ required: true }) collectionId!: string;
  @Input({ required: true }) iterationId!: string;
  @Input({ required: true }) snapshot!: InstagramReviewSnapshot;
  private readonly api = inject(ApiService);
  private readonly router = inject(Router);
  private readonly cdr = inject(ChangeDetectorRef);
  private collectionKey = '';

  filter = '';
  objective = '';
  busy = false;
  error = '';
  readonly example = 'Review the selected posts for messages aimed at [buyer and need]. Cite examples of hooks, offers and calls to action. Compare visible likes and comments where available. Propose two content tests for [our product or goal], each with a metric we can measure.';
  readonly chosen = new Set<string>();
  readonly overrides = new Map<string, string>();

  ngOnChanges(): void {
    this.submitted = false;
    const key = this.collectionId + ':' + this.iterationId;
    if (key === this.collectionKey) return;
    this.collectionKey = key;
    this.chosen.clear();
    this.overrides.clear();
    this.filter = '';
    this.objective = '';
    this.error = '';
    this.busy = false;
  }

  get typeOptions(): Array<[string, string]> {
    return Object.entries(this.snapshot.post_types);
  }

  get visiblePosts(): CollectedPost[] {
    return this.snapshot.posts.filter(post => !this.filter || this.typeOf(post) === this.filter);
  }

  typeOf(post: CollectedPost): string {
    return this.overrides.get(post.id) ?? post.post_type;
  }

  countOf(type: string): number {
    return this.snapshot.posts.filter(post => this.typeOf(post) === type).length;
  }

  selectVisible(): void {
    for (const post of this.visiblePosts) {
      if (post.permalink) this.chosen.add(post.id);
    }
  }

  toggle(post: CollectedPost): void {
    if (!post.permalink) return;
    if (this.chosen.has(post.id)) this.chosen.delete(post.id);
    else this.chosen.add(post.id);
  }

  analyze(): void {
    const objective = this.objective.trim();
    if (this.busy || objective.length < 8 || !this.chosen.size) return;
    this.error = '';
    this.busy = true;
    const collectionKey = this.collectionKey;
    const selected = this.snapshot.posts.filter(post => post.permalink && this.chosen.has(post.id));
    this.api.analyzeInstagramPosts(this.collectionId, {
      iteration_id: this.iterationId,
      objective,
      selected_posts: Object.fromEntries(selected.map(post => [post.id, this.typeOf(post)])),
    }).subscribe({
      next: job => {
        if (collectionKey !== this.collectionKey) return;
        this.busy = false;
        this.submitted = true;
        void this.router.navigate(['/research', job.id]);
        this.cdr.detectChanges();
      },
      error: error => {
        if (collectionKey !== this.collectionKey) return;
        this.busy = false;
        this.error = requestMessage(error, 'Could not start the post analysis.');
        this.cdr.detectChanges();
      },
    });
  }
}
