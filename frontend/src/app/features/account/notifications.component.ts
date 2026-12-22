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
  imports: [CommonModule, FormsModule],
  template: `
    <main class="account-page">
      <header><div><p class="eyebrow">YOUR WORKSPACE</p><h1>Notifications</h1><p class="muted">Research and system updates for your account.</p></div><button [class.misa-permission-hidden]="workspaceAccess.denied('notifications:message.mark_all')" type="button" (click)="markAll()" [disabled]="busy">Mark all as read</button></header>
      @if (error) {<p class="message error" role="alert">{{ error }}</p>}
      <section class="filter panel">
        <label>Category<select [(ngModel)]="category" (change)="load()"><option value="">All categories</option><option value="research_update">Research updates</option><option value="approval_request">Approval requests</option><option value="research_failure">Research failures</option><option value="discovery_update">Discovery updates</option><option value="reader_suggestion">Reader suggestions</option><option value="integration_system_alert">Integration and system alerts</option></select></label>
        <label>From<input type="date" [(ngModel)]="dateFrom" (change)="load()"></label><label>To<input type="date" [(ngModel)]="dateTo" (change)="load()"></label>
        <label class="inline"><input type="checkbox" [(ngModel)]="unreadOnly" (change)="load()"> Unread only</label>
      </section>
      <section class="panel">
        @for (item of items; track item.id) {
          <article class="notification" [class.unread]="!item.read_at">
            <div class="notification-copy"><span class="category">{{ item.category }}</span><h2>{{ item.title }}</h2><p>{{ item.body || 'No additional details.' }}</p><time>{{ item.created_at | date:'medium' }}</time></div>
            @if (!item.read_at) {<button [class.misa-permission-hidden]="workspaceAccess.denied('notifications:message.mark_read')" type="button" (click)="markRead(item)">Mark read</button>} @else {<span class="read-label">Read</span>}
          </article>
        } @empty {<p class="empty">No notifications match these filters.</p>}
      </section>
    </main>`,
  styles: [`
    :host{display:block;color:var(--misa-text,#252540)}.account-page{display:grid;gap:16px}header{display:flex;align-items:center;justify-content:space-between;gap:12px}h1{margin:4px 0;font-size:28px}.eyebrow,.category{font-size:10px;letter-spacing:.1em;color:var(--misa-accent-text);font-weight:800;text-transform:uppercase}.muted,.notification p,.notification time{color:var(--misa-text-secondary);font-size:12px}.panel{padding:18px;border:1px solid var(--misa-border);border-radius:15px;background:var(--misa-surface-glass)}.filter{display:flex;gap:15px;align-items:end;flex-wrap:wrap}.filter label{display:grid;gap:5px;font-size:10px;color:var(--misa-text-secondary)}.filter input,.filter select{border:1px solid var(--misa-border);border-radius:8px;padding:8px;background:var(--misa-surface);color:var(--misa-text)}.inline{display:flex!important;align-items:center}.notification{display:flex;justify-content:space-between;align-items:center;gap:14px;padding:15px 3px;border-bottom:1px solid #eeeef5}.notification:last-child{border:0}.notification.unread{border-left:3px solid #7259dc;padding-left:12px}.notification h2{margin:4px 0;font-size:14px}.notification p{margin:5px 0}.notification time{font-size:10px}.read-label{color:var(--misa-text-secondary);font-size:10px}.empty{padding:25px;text-align:center;color:var(--misa-text-secondary);font-size:12px}button{border:0;border-radius:8px;padding:9px 12px;background:#eeeaff;color:#5748ad;font-size:11px;font-weight:700;cursor:pointer}.message.error{padding:10px;background:#fff0f1;color:#ad4054;border-radius:8px}@media(max-width:600px){header{align-items:flex-start;flex-direction:column}.notification{align-items:flex-start}.notification button{white-space:nowrap}}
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
  error = '';

  ngOnInit(): void { this.load(); }

  load(): void {
    const params: Record<string, string | boolean> = { category: this.category, unread_only: this.unreadOnly };
    if (this.dateFrom) params['date_from'] = `${this.dateFrom}T00:00:00Z`;
    if (this.dateTo) params['date_to'] = `${this.dateTo}T23:59:59Z`;
    this.busy = true;
    this.api.listNotifications(params).pipe(finalize(() => this.cdr.markForCheck())).subscribe({
      next: (items) => { this.items = items; this.busy = false; this.error = ''; },
      error: (error) => { this.busy = false; this.error = error?.error?.detail || 'Could not load notifications'; },
    });
  }

  markRead(item: any): void {
    this.api.markNotificationRead(item.id).pipe(finalize(() => this.cdr.markForCheck())).subscribe({
      next: (updated) => { this.items = this.items.map((row) => row.id === item.id ? updated : row); },
      error: (error) => this.error = error?.error?.detail || 'Could not update notification',
    });
  }

  markAll(): void {
    this.busy = true;
    this.api.markAllNotificationsRead().pipe(finalize(() => this.cdr.markForCheck())).subscribe({
      next: () => { this.busy = false; this.load(); },
      error: (error) => { this.busy = false; this.error = error?.error?.detail || 'Could not update notifications'; },
    });
  }
}
