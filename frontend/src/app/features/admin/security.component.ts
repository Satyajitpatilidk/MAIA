import { editor } from '../../core/unsaved';
import { AccountStorage } from '../../core/account-storage';
import { injectConfirmation } from '../../shared/confirmation.component';
import { RequestStateComponent } from '../../shared/request-state.component';
import { requestMessage } from '../../core/request-message';
import { CommonModule } from '@angular/common';
import {
  ChangeDetectorRef,
  Component,
  HostListener,
  Input,
  OnChanges,
  OnDestroy,
  inject,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Subscription, interval } from 'rxjs';
import { ApiService } from '../../core/api.service';
import { DialogDirective } from '../../shared/dialog.directive';
import { PaginationComponent, PageRequest } from '../../shared/pagination/pagination.component';

@Component({
  selector: 'app-security',
  standalone: true,
  imports: [RequestStateComponent, CommonModule, FormsModule, PaginationComponent, DialogDirective],
  templateUrl: './security.component.html',
  styleUrl: './security.component.scss',
})
export class SecurityComponent implements OnChanges, OnDestroy {
  private readonly verificationEdits = editor('verification', () => !!this.verification);
  private readonly accountEdits = editor('account details', () => {
    const draft = this.draft;
    if (this.panel === 'create' && (draft.username || draft.login_id || draft.user_role !== 'USER' || draft.hours !== 24)) return draft;
    if (this.panel === 'confirm' && (this.reason || draft.hours !== 24)) return [this.action, this.reason, draft.hours];
    return !!(this.change.password || this.change.current_password || this.change.confirmation ||
      (this.issued && this.saved && this.opening));
  });
  dismissVerification() {
    if (!this.verificationEdits.intercept(() => this.cancelVerification())) this.cancelVerification();
  }
  dismiss() {
    if (this.pending) return this.dismissVerification();
    const close = () => {
      this.draft = { username: '', login_id: '', user_role: 'USER', hours: 24 };
      void this.close();
    };
    if (!this.accountEdits.intercept(close)) close();
  }
  private readonly issuedEdits = editor('Close without saving? You will need to reissue the credentials.',
    () => this.issued && !this.saved && [this.issued.id, this.panel, this.busy]);
  private readonly requestConfirmation = injectConfirmation();
  @Input() mode = 'users';
  @Input() role = '';
  @Input() canAudit = false;
  @Input() access: string[] = [];
  can(action: string) {
    return this.root || this.access.includes('admin.users:' + action);
  }
  get detailed() {
    return this.root || this.access.includes('admin.security:read');
  }
  private storage = inject(AccountStorage);
  api = inject(ApiService);
  cd = inject(ChangeDetectorRef);
  sub = new Subscription();
  timer?: ReturnType<typeof setTimeout>;
  result: any = { items: [], counts: {}, total: 0 };
  statuses = [
    'Established',
    'Awaiting issuance',
    'Pending',
    'Setup started',
    'Expired',
    'Reset required',
    'Existing',
  ];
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
    return this.mode === 'users' && !this.root && !this.access.includes('admin.users:read');
  }
  get total(): number {
    return Object.values<number>(this.result.counts || {}).reduce((x, y) => x + y, 0);
  }
  defaults() {
    return { search: '', role: '', access: '', seen: '', status: '', sort: 'name' };
  }
  private background?: Subscription;
  private polling?: Subscription;

  @HostListener('window:focus')
  @HostListener('document:visibilitychange')
  syncDirectory() {
    if (
      document.visibilityState !== 'visible' ||
      this.busy ||
      this.personal ||
      this.simple ||
      this.mode === 'security activity' ||
      (this.panel && this.panel !== 'details') ||
      (this.panel && !['Overview', 'Password'].includes(this.tab)) ||
      (this.background && !this.background.closed)
    )
      return;

    const params = { ...this.filters, page: this.page, size: this.size };
    const panel = this.panel;
    this.background = this.api.request<any>('GET', '/accounts/security', null, params).subscribe({
      next: (result) => {
        if (this.panel !== panel || this.busy) return;
        this.result = result;
        this.page = result.page;
        if (panel === 'details') {
          const updated = result.items.find((row: { id: string }) => row.id === this.user?.id);
          if (updated) this.user = updated;
          else {
            this.cleanup();
            this.user = null;
            this.notice = 'The account is no longer in the current results.';
          }
        }
        this.cd.markForCheck();
      },
      error: () => {
        if (!this.panel)
          this.notice = 'Status could not be refreshed. Use Refresh to check the latest status.';
        this.cd.markForCheck();
      },
    });
    this.sub.add(this.background);
  }

  ngOnChanges() {
    this.polling?.unsubscribe();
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
    else {
      this.refresh();
      if (!this.simple && this.mode !== 'security activity') {
        this.polling = interval(30000).subscribe(() => {
          if (this.result.items.some((row: { purpose?: string }) => row.purpose))
            this.syncDirectory();
        });
      }
    }
  }
  ngOnDestroy() {
    this.polling?.unsubscribe();
    this.sub.unsubscribe();
    this.cleanup();
  }
  pending: (() => void) | null = null;
  verification = '';
  cancelVerification() {
    this.pending = null;
    this.verification = this.error = '';
  }
  verify() {
    if (!this.pending || this.busy || !this.verification) return;
    const retry = this.pending;
    const password = this.verification;
    this.verification = '';
    this.request('POST', '/auth/reauthenticate', { password }, () => {
      this.cancelVerification();
      retry();
    });
  }
  cleanup() {
    this.cancelVerification();
    clearTimeout(this.timer);
    this.issued = null;
    this.reveal = this.saved = this.encrypt = false;
    this.opening = this.panel = this.action = this.reason = '';
    this.session = null;
    this.change = { current_password: '', password: '', confirmation: '' };
  }
  async close() {
    if (this.busy) return;
    if (this.pending) {
      this.cancelVerification();
      return;
    }
    if (
      this.issued &&
      !this.saved &&
      !await this.requestConfirmation('Close without saving? You will need to reissue the credentials.', () => [
        this.panel, this.issued, this.issued?.id, this.user?.id, this.saved, this.busy, this.pending,
      ])
    )
      return;
    this.cleanup();
    this.error = '';
    if (!this.personal) {
      this.user = null;
      this.refresh();
    }
  }
  retryRead?: () => void;
  request(method: string, path: string, body: any, done: (data: any) => void, params?: any) {
    if (this.busy) return;
    this.background?.unsubscribe();
    this.retryRead = undefined;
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
          if (
            e.status === 403 &&
            e.error?.detail?.code === 'reauth_required' &&
            (this.root || this.role === 'ADMIN') &&
            (this.panel === 'create' || this.panel === 'confirm') &&
            path.startsWith('/accounts') &&
            method !== 'GET'
          ) {
            const payload = { ...body };
            this.pending = () => this.request(method, path, payload, done, params);
            this.cd.detectChanges();
            document.getElementById('admin-confirm-password')?.focus();
            return;
          }
          this.retryRead = method === 'GET' ? () => this.request(method, path, body, done, params) : undefined;
          this.error = requestMessage(e, 'Request failed. Refresh before retrying.');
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
    this.background?.unsubscribe();
    this.panel = 'confirm';
    this.error = '';
  }
  showIssued(data: any) {
    if (data.awaiting_issuance) {
      this.draft = { username: '', login_id: '', user_role: 'USER', hours: 24 };
      this.cleanup();
      this.notice = 'Account created. An authorized issuer must provide the first password.';
      this.refresh(true);
      return;
    }
    this.issued = data;
    this.panel = 'issued';
    this.saved = false;
    this.error = '';
    this.draft = { username: '', login_id: '', user_role: 'USER', hours: 24 };
    this.timer = setTimeout(() => {
      this.sub.unsubscribe();
      this.sub = new Subscription();
      this.busy = false;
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
    if (
      this.action === 'Issue credentials' ||
      this.action === 'Reset password' ||
      this.action === 'Reissue credentials'
    ) {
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
    this.cleanup();
    this.storage.signOut();
    sessionStorage.removeItem('misa_token');
    location.assign(location.origin);
  }
  changePassword() {
    this.request('POST', '/auth/change-password', this.change, () => this.signOut());
  }
  async copy(all: boolean) {
    const r = this.issued;
    if (!r) return;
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
      if (this.issued === r)
        this.error = 'Clipboard unavailable. Reveal and copy the password manually.';
    }
    this.cd.markForCheck();
  }
  pdf() {
    if (this.busy || !this.issued) return;
    const issued = this.issued;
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
              const detail = JSON.parse(await e.error.text()).detail;
              if (this.issued !== issued) return;
              if (detail?.code === 'reauth_required') {
                this.error = '';
                this.pending = () => {
                  if (this.issued === issued) this.pdf();
                };
                this.cd.detectChanges();
                document.getElementById('admin-confirm-password')?.focus();
              } else this.error = requestMessage({status: e.status, error: {detail}}, this.error);
            } catch {}
            this.cd.markForCheck();
          },
        }),
    );
  }
}
