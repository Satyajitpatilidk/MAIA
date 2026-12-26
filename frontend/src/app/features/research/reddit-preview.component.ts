import { requestMessage } from '../../core/request-message';
import { Component, Input, OnChanges, OnDestroy, inject, signal } from '@angular/core';
import { DatePipe } from '@angular/common';
import { Subscription } from 'rxjs';
import { ApiService, RedditPreview } from '../../core/api.service';

@Component({
  selector: 'app-reddit-preview',
  standalone: true,
  imports: [DatePipe],
  styles: [`
    article { border-top: 1px solid var(--border, var(--misa-border)); padding: 1rem 0; overflow-wrap: anywhere; }
    a { color: inherit; font-weight: 650; }
    p { line-height: 1.55; margin: .5rem 0; }
    .reply { padding: .6rem 1rem; border-left: 2px solid var(--misa-border); margin: .6rem 0; }
  `],
  template: `
    @if (message()) { <p role="status">{{ message() }}</p> }
    @if (sample(); as batch) {
      <p class="misa-muted">{{ batch.coverage }} Text may be shortened.
        Expires at {{ batch.expires * 1000 | date:'mediumTime' }}.</p>
      <button class="misa-quiet misa-small" type="button" (click)="clear()">Clear preview</button>
      @for (item of batch.items; track item.ref) {
        <article>
          <a [href]="item.url" target="_blank" rel="noopener noreferrer">{{ item.title || 'Open discussion' }}</a>
          <p class="misa-muted">{{ item.subreddit === 'Reddit' ? 'Reddit' : 'r/' + item.subreddit }}
            @if (item.published) { · {{ item.published | date:'medium' }} }
            @if (item.score !== null) { · Score {{ item.score }} }
            @if (item.comment_count !== null) { · {{ item.comment_count }} reported comments }
          </p>
          <p>{{ item.body }}</p>
          @if (batch.provider === 'native') {
            <button class="misa-quiet misa-small" type="button" [disabled]="busy()"
                    (click)="load(item.ref)">View sampled comments</button>
          }
          @if (selected === item.ref && thread(); as replies) {
            <p>{{ replies.coverage }}</p>
            @for (reply of replies.items; track reply.ref) {
              <div class="reply">
                <a [href]="reply.url" target="_blank" rel="noopener noreferrer">{{ reply.ref }}</a>
                · Reply to {{ reply.parent === item.ref ? 'post' : reply.parent }}
                · {{ reply.published | date:'medium' }}
                <p>{{ reply.body }}</p>
              </div>
            } @empty { <p>No eligible comments returned.</p> }
          }
        </article>
      } @empty { <p>No eligible posts in this sample.</p> }
    }
  `,
})
export class RedditPreviewComponent implements OnChanges, OnDestroy {
  @Input({required: true}) job = '';
  @Input({required: true}) iteration = '';
  private api = inject(ApiService);
  private request?: Subscription;
  private expiry?: ReturnType<typeof setTimeout>;
  private channel?: BroadcastChannel;
  sample = signal<RedditPreview | null>(null);
  thread = signal<RedditPreview | null>(null);
  message = signal('');
  busy = signal(false);
  selected = '';

  ngOnChanges(): void {
    this.reset();
    this.channel?.close();
    if (typeof BroadcastChannel !== 'undefined') {
      this.channel = new BroadcastChannel('research-preview-' + this.job + '-' + this.iteration);
      this.channel.onmessage = () => {
        this.reset();
        this.message.set('Preview cleared.');
      };
    }
    this.load();
  }

  ngOnDestroy(): void { this.channel?.close(); this.reset(); }

  private reset(): void {
    this.request?.unsubscribe();
    clearTimeout(this.expiry);
    this.selected = '';
    this.sample.set(null);
    this.thread.set(null);
    this.busy.set(false);
  }

  load(post?: string): void {
    this.selected = post || '';
    this.thread.set(null);
    this.busy.set(true);
    this.message.set(post ? 'Loading comments…' : 'Opening temporary preview…');
    this.request = this.api.redditPreview(this.job, this.iteration, post).subscribe({
      next: data => {
        this.busy.set(false);
        this.message.set('');
        if (post) {
          this.thread.set(data);
          return;
        }
        this.sample.set(data);
        this.expiry = setTimeout(() => {
          this.reset();
          this.message.set('Preview expired. Start a new iteration to search again.');
        }, Math.max(0, Math.min(180000, data.expires * 1000 - Date.now())));
      },
      error: err => {
        if (err.status === 410) this.channel?.postMessage('expired');
        this.reset();
        this.message.set(requestMessage(err, 'Reddit preview unavailable.'));
      },
    });
  }

  clear(): void {
    this.reset();
    this.channel?.postMessage('clear');
    this.message.set('Clearing preview...');
    this.request = this.api.clearRedditPreview(this.job, this.iteration).subscribe({
      next: () => this.message.set('Preview cleared.'),
      error: () => this.message.set('Hidden here. Server removal could not be confirmed before expiration.'),
    });
  }
}
