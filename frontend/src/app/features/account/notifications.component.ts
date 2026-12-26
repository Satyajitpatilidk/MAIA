import { RequestStateComponent } from '../../shared/request-state.component';
import { requestMessage } from '../../core/request-message';
import { inject as injectAccess } from '@angular/core';
import { WorkspaceAccess } from '../../core/workspace-access';
import { finalize } from 'rxjs';
import { CommonModule } from '@angular/common';
import { ChangeDetectorRef, Component, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ApiService } from '../../core/api.service';

@Component({
  selector: 'app-notifications',
  standalone: true,
  imports: [RequestStateComponent, CommonModule, FormsModule],
  template: `
    <main class="account-page">
      <header><div><p class="eyebrow">YOUR WORKSPACE</p><h1>Notifications</h1><p class="muted">Research and system updates for your account.</p></div><button [class.misa-permission-hidden]="workspaceAccess.denied('notifications:message.mark_all')" type="button" (click)="markAll()" [disabled]="busy">Mark all as read</button></header>
      <misa-request-state [error]="error" [retryable]="loadFailed" (retry)="load()" [loading]="busy ? 'Updating notifications…' : ''"  />
      <section class="filter panel">
        <label>Category<select [(ngModel)]="category" (change)="load()"><option value="">All categories</option><option value="research_update">Research updates</option><option value="approval_request">Approval requests</option><option value="research_failure">Research failures</option><option value="discovery_update">Discovery updates</option><option value="reader_suggestion">Reader suggestions</option><option value="integration_system_alert">Integration and system alerts</option></select></label>
        <label>From<input type="date" [(ngModel)]="dateFrom" (change)="load()"></label><label>To<input type="date" [(ngModel)]="dateTo" (change)="load()"></label>
        <label class="inline"><input type="checkbox" [(ngModel)]="unreadOnly" (change)="load()"> Unread only</label>
      </section>
      <section class="panel" [hidden]="!items.length && (busy || !!error)">
        @for (item of items; track item.id) {
          <article class="notification" [class.unread]="!item.read_at">
            <div class="notification-copy"><span class="category">{{ item.category }}</span><h2>{{ item.title }}</h2><p>{{ item.body || 'No additional details.' }}</p><time>{{ item.created_at | date:'medium' }}</time></div>
            @if (!item.read_at) {<button [class.misa-permission-hidden]="workspaceAccess.denied('notifications:message.mark_read')" type="button" (click)="markRead(item)">Mark read</button>} @else {<span class="read-label">Read</span>}
          </article>
        } @empty {@if (!busy && !error) {<misa-request-state empty="No notifications match these filters." />}}
      </section>
    </main>`,
  styles: [`
    :host{display:block;color:var(--misa-text)}.account-page{display:grid;gap:16px}header{display:flex;align-items:center;justify-content:space-between;gap:12px}h1{margin:4px 0;font-size:28px}.eyebrow,.category{font-size:12px;letter-spacing:.1em;color:var(--misa-accent-text);font-weight:800;text-transform:uppercase}.muted,.notification p,.notification time{color:var(--misa-text-secondary);font-size:12px}.panel{padding:18px;border:1px solid var(--misa-border);border-radius:var(--misa-radius-card);background:var(--misa-surface-glass)}.filter{display:flex;gap:15px;align-items:end;flex-wrap:wrap}.filter label{display:grid;gap:5px;font-size:12px;color:var(--misa-text-secondary)}.inline{display:flex!important;align-items:center}.notification{display:flex;justify-content:space-between;align-items:center;gap:14px;padding:15px 3px;border-bottom:1px solid var(--misa-border)}.notification:last-child{border:0}.notification.unread{border-left:3px solid var(--misa-accent-text);padding-left:12px}.notification h2{margin:4px 0;font-size:14px}.notification p{margin:5px 0}.notification time{font-size:12px}.read-label{color:var(--misa-text-secondary);font-size:12px}.empty{padding:25px;text-align:center;color:var(--misa-text-secondary);font-size:12px}@media(max-width:600px){header{align-items:flex-start;flex-direction:column}.notification{align-items:flex-start}.notification button{white-space:nowrap}}
  `],
})
export class NotificationsComponent implements OnInit {
  readonly workspaceAccess = injectAccess(WorkspaceAccess);
  private readonly cdr = inject(ChangeDetectorRef);
  private readonly api = inject(ApiService);
  items: any[] = [];
  category = '';
  unreadOnly = false;
  dateFrom = '';
  dateTo = '';
  busy = false;
  loadFailed = false;
  private loadVersion = 0;
  error = '';

  ngOnInit(): void { this.load(); }

  load(): void {
    const version = ++this.loadVersion;
    this.loadFailed = false;
    this.error = '';
    const params: Record<string, string | boolean> = { category: this.category, unread_only: this.unreadOnly };
    if (this.dateFrom) params['date_from'] = `${this.dateFrom}T00:00:00Z`;
    if (this.dateTo) params['date_to'] = `${this.dateTo}T23:59:59Z`;
    this.busy = true;
    this.api.listNotifications(params).pipe(finalize(() => this.cdr.markForCheck())).subscribe({
      next: (items) => { if (version !== this.loadVersion) return; this.items = items; this.busy = false; this.error = ''; },
      error: (error) => { if (version !== this.loadVersion) return; this.loadFailed = true; this.busy = false; this.error = requestMessage(error, 'Could not load notifications'); },
    });
  }

  markRead(item: any): void {
    this.api.markNotificationRead(item.id).pipe(finalize(() => this.cdr.markForCheck())).subscribe({
      next: (updated) => { this.items = this.items.map((row) => row.id === item.id ? updated : row); },
      error: (error) => this.error = requestMessage(error, 'Could not update notification'),
    });
  }

  markAll(): void {
    this.loadFailed = false;
    this.busy = true;
    this.api.markAllNotificationsRead().pipe(finalize(() => this.cdr.markForCheck())).subscribe({
      next: () => { this.busy = false; this.load(); },
      error: (error) => { this.busy = false; this.error = requestMessage(error, 'Could not update notifications'); },
    });
  }
}
