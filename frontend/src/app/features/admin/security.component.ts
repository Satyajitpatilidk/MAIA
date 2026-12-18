import { CommonModule } from '@angular/common';
import { ChangeDetectorRef, Component, Input, OnChanges, OnDestroy, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Subscription } from 'rxjs';
import { ApiService } from '../../core/api.service';
import { DialogDirective } from '../../shared/dialog.directive';
import { PaginationComponent, PageRequest } from '../../shared/pagination/pagination.component';

@Component({
  selector: 'app-security',
  standalone: true,
  imports: [CommonModule, FormsModule, PaginationComponent, DialogDirective],
  templateUrl: './security.component.html',
  styleUrl: './security.component.scss',
})
export class SecurityComponent implements OnChanges, OnDestroy {
  @Input() mode = 'users';
  @Input() role = '';
  @Input() canAudit = false;
  api = inject(ApiService);
  cd = inject(ChangeDetectorRef);
  sub = new Subscription();
  timer?: ReturnType<typeof setTimeout>;
  result: any = { items: [], counts: {}, total: 0 };
  statuses = ['Established', 'Pending', 'Setup started', 'Expired', 'Reset required', 'Existing'];
  cards = ['', ...this.statuses];
  page = 1;
  size = 25;
  eventPage = 1;
  filters = this.defaults();
  user: any;
  session: any;
  sessions: any[] = [];
  events: any[] = [];
  panel = '';
  tab = 'Overview';
  action = '';
  reason = '';
  busy = false;
  error = '';
  notice = '';
  reveal = false;
  saved = false;
  draft = { username: '', login_id: '', user_role: 'USER', hours: 24 };
  issued: any;
  opening = '';
  encrypt = false;
  change = { current_password: '', password: '', confirmation: '' };
  get personal() {
    return this.mode === 'personal';
  }
  get root() {
    return this.role === 'SUPER_ADMIN';
  }
  get simple() {
    return this.mode === 'users' && !this.root;
  }
  get total(): number {
    return Object.values<number>(this.result.counts || {}).reduce((x, y) => x + y, 0);
  }
  defaults() {
    return { search: '', role: '', access: '', seen: '', status: '', sort: 'name' };
  }
  ngOnChanges() {
    this.sub.unsubscribe();
    this.sub = new Subscription();
    this.result = { items: [], counts: {}, total: 0 };
    this.events = [];
    this.sessions = [];
    this.cleanup();
    this.error = this.notice = '';
    this.busy = false;
    this.user = null;
    this.filters = this.defaults();
    this.page = this.eventPage = 1;
    if (this.personal)
      this.request('GET', '/auth/me', null, (u) => {
        this.user = u;
        this.loadSessions();
      });
    else this.refresh();
  }
  ngOnDestroy() {
    this.sub.unsubscribe();
    this.cleanup();
  }
  cleanup() {
    clearTimeout(this.timer);
    this.issued = null;
    this.reveal = this.saved = this.encrypt = false;
    this.opening = this.panel = this.action = this.reason = '';
    this.session = null;
    this.change = { current_password: '', password: '', confirmation: '' };
  }
  close() {
    if (this.busy) return;
    if (
      this.issued &&
      !this.saved &&
      !confirm('Close without saving? You will need to reissue the credentials.')
    )
      return;
    this.cleanup();
    this.error = '';
    if (!this.personal) {
      this.user = null;
      this.refresh();
    }
  }
  request(method: string, path: string, body: any, done: (data: any) => void, params?: any) {
    if (this.busy) return;
    this.error = '';
    this.busy = true;
    this.sub.add(
      this.api.request<any>(method, path, body, params).subscribe({
        next: (r) => {
          this.busy = false;
          done(r);
          this.cd.markForCheck();
        },
        error: (e) => {
          this.busy = false;
          this.error =
            typeof e.error?.detail === 'string'
              ? e.error.detail
              : 'Request failed. Refresh before retrying.';
          this.cd.markForCheck();
        },
      }),
    );
  }
  refresh(reset = false) {
    if (reset) this.page = 1;
    if (this.mode === 'security activity') {
      this.history();
      return;
    }
    if (this.simple) {
      this.request(
        'GET',
        '/accounts',
        null,
        (r) => (this.result = { items: r, counts: {}, total: 0 }),
        {
          search: this.filters.search,
          role: this.filters.role,
          offset: (this.page - 1) * this.size,
          limit: this.size,
        },
      );
      return;
    }
    this.request(
      'GET',
      '/accounts/security',
      null,
      (r) => {
        this.result = r;
        this.page = r.page;
      },
      { ...this.filters, page: this.page, size: this.size },
    );
  }
  paginate(e: PageRequest) {
    this.size = e.limit;
    this.page = 1 + Math.floor(e.offset / e.limit);
    this.refresh();
  }
  filter(status: string) {
    this.filters.status = status;
    this.refresh(true);
  }
  show(u: any) {
    this.user = u;
    this.tab = 'Overview';
    this.panel = 'details';
    this.error = this.notice = '';
  }
  select(t: string) {
    if (this.busy) return;
    this.tab = t;
    this.error = '';
    if (t === 'Sessions') this.loadSessions();
    if (t === 'Activity') {
      this.eventPage = 1;
      this.history();
    }
  }
  history(step = 0) {
    this.eventPage += step;
    this.events = [];
    this.request('GET', '/accounts/security-events', null, (e) => (this.events = e), {
      account: this.user?.id,
      page: this.eventPage,
    });
  }
  loadSessions() {
    this.sessions = [];
    this.request(
      'GET',
      '/accounts/' + this.user.id + '/sessions',
      null,
      (r) => (this.sessions = r),
    );
  }
  ask(action: string, session?: any) {
    this.action = action;
    this.session = session;
    this.reason = '';
    this.panel = 'confirm';
    this.error = '';
  }
  showIssued(data: any) {
    this.issued = data;
    this.panel = 'issued';
    this.saved = false;
    this.error = '';
    this.draft = { username: '', login_id: '', user_role: 'USER', hours: 24 };
    this.timer = setTimeout(() => {
      this.cleanup();
      this.notice = 'Credential window closed for security.';
      this.refresh();
      this.cd.markForCheck();
    }, 600000);
  }
  create() {
    if (
      !/^[a-z0-9][a-z0-9._+-]*(?:@[a-z0-9-]+(?:[.][a-z0-9-]+)+)?$/i.test(
        this.draft.login_id.trim(),
      ) ||
      this.draft.login_id.trim().length < 3
    ) {
      this.error = 'Enter a login ID of at least 3 characters or an email address.';
      return;
    }
    if (!this.draft.username.trim() || !this.draft.login_id.trim()) {
      this.error = 'Enter a name and login ID.';
      return;
    }
    this.request('POST', '/accounts', this.draft, (r) => this.showIssued(r));
  }
  confirmAction() {
    const path = '/accounts/' + this.user.id,
      reason = this.reason.trim();
    if (!reason) {
      this.error = 'Enter a reason.';
      return;
    }
    if (this.action === 'Reset password' || this.action === 'Reissue credentials') {
      this.request(
        'POST',
        path + '/password-reset',
        { reason, generation: this.user.generation ?? 0, hours: this.draft.hours },
        (r) => this.showIssued(r),
      );
      return;
    }
    if (this.action.includes('session')) {
      this.request(
        'POST',
        path + '/sessions/revoke',
        { reason, session_id: this.session?.id },
        () => {
          if (this.personal && (!this.session || this.session.current)) {
            this.signOut();
            return;
          }
          this.notice = 'Sessions updated.';
          this.close();
          if (this.personal) this.loadSessions();
        },
      );
      return;
    }
    this.request(
      'PATCH',
      path + '/status',
      { reason, is_active: this.action === 'Reactivate', revoke: this.action === 'Revoke access' },
      () => {
        this.notice = 'Account access updated.';
        this.close();
      },
    );
  }
  signOut() {
    sessionStorage.removeItem('misa_token');
    location.assign(location.origin);
  }
  changePassword() {
    this.request('POST', '/auth/change-password', this.change, () => this.signOut());
  }
  async copy(all: boolean) {
    const r = this.issued;
    try {
      await navigator.clipboard.writeText(
        all
          ? [
              location.origin,
              r.login_id,
              r.temporary_password,
              'Expires ' + new Date(r.expires_at).toLocaleString(),
            ].join('\n')
          : r.temporary_password,
      );
      if (this.issued === r) {
        this.saved = true;
        this.error = '';
      }
    } catch {
      this.error = 'Clipboard unavailable. Use Download PDF.';
    }
    this.cd.markForCheck();
  }
  pdf() {
    if (this.busy) return;
    this.busy = true;
    this.error = '';
    this.sub.add(
      this.api
        .credentialPdf(this.issued.id, {
          temporary_password: this.issued.temporary_password,
          opening_password: this.encrypt ? this.opening : null,
        })
        .subscribe({
          next: (file) => {
            const a = document.createElement('a');
            a.href = URL.createObjectURL(file);
            a.download = 'MISA_Access_' + Date.now() + '.pdf';
            a.click();
            setTimeout(() => URL.revokeObjectURL(a.href), 30000);
            this.saved = true;
            this.busy = false;
            this.cd.markForCheck();
          },
          error: async (e) => {
            this.busy = false;
            this.error = 'Could not create PDF. Check the download window and opening password.';
            try {
              this.error = JSON.parse(await e.error.text()).detail;
            } catch {}
            this.cd.markForCheck();
          },
        }),
    );
  }
}
