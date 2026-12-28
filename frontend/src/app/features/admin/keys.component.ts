import { watchEdits } from '../../core/unsaved';
import { RequestStateComponent } from '../../shared/request-state.component';
import { requestMessage } from '../../core/request-message';
import { CommonModule } from '@angular/common';
import {
  ChangeDetectorRef,
  Component,
  ElementRef,
  inject,
  OnInit,
  output,
  ViewChild,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ApiService } from '../../core/api.service';

interface Entry {
  key: string;
  feature: string;
  source: string;
  variable: string;
  identifier?: string;
  revision: number;
  status: string;
  account: string;
  environment: boolean;
  enabled?: boolean;
  candidate?: { source: string; account: string; identifier: string; until: number };
  checked?: number;
  last_success?: number;
  data_access_expires_at?: number;
  expires_at?: number;
  type?: string;
  scopes?: string[];
  checks?: Record<string, string>;
  rollback?: boolean;
  code?: number;
  error_subcode?: number;
  retry_at?: number;
  remaining?: number;
  usage?: number;
  monitoring?: boolean;
}
interface Inventory {
  ready: boolean;
  entries: Entry[];
  accounts: { id: string; account: string; name: string; created: string }[];
  history: { actor: string; time: string; action: string; provider: string; outcome: string }[];
  datasets: { name: string; updated?: number }[];
}

@Component({
  selector: 'app-keys',
  standalone: true,
  imports: [RequestStateComponent, CommonModule, FormsModule],
  templateUrl: './keys.component.html',
  styleUrl: './keys.component.scss',
})
export class KeysComponent implements OnInit {
  private readonly changes = watchEdits('the key settings', () =>
    [this.action,this.source,this.account,this.connection,!!this.target,!!this.secret,!!this.password], 'dialog input,dialog select');
  dismiss() { this.changes.leave(() => this.close()); }
  private api = inject(ApiService);
  private cdr = inject(ChangeDetectorRef);
  @ViewChild('panel') panel!: ElementRef<HTMLDialogElement>;
  reconnect = output<void>();
  data?: Inventory;
  busy = false;
  message = '';
  error = '';
  selected?: Entry;
  action = '';
  source = 'managed';
  secret = '';
  password = '';
  target = '';
  account = '';
  connection = '';
  reauth = false;
  names: Record<string, string> = {
    instagram: 'Instagram Graph API',
    gemini: 'Gemini',
    anthropic: 'Anthropic',
    openai: 'OpenAI',
    exa: 'Exa',
    firecrawl: 'Firecrawl',
    ipinfo: 'IPinfo Lite',
  };
  labels: Record<string, string> = {
    test: 'Test active',
    prepare: 'Test replacement',
    activate: 'Activate',
    rollback: 'Check previous key',
    disable: 'Disable',
    cancel: 'Discard replacement',
    renew: 'Renew token',
    monitor: 'Start monitoring',
    stop: 'Stop monitoring',
  };
  ngOnInit() {
    this.load();
  }
  loadFailed = false;
  load() {
    this.loadFailed = false;
    this.error = '';
    this.busy = true;
    this.api.request<Inventory>('GET', '/admin/keys').subscribe({
      next: (data) => {
        this.data = data;
        this.busy = false;
        this.error = '';
        this.cdr.markForCheck();
      },
      error: (error) => {
        this.loadFailed = true;
        this.error = requestMessage(error, 'Unable to load API keys.');
        this.busy = false;
        this.cdr.markForCheck();
      },
    });
  }
  renewable(row: Entry) {
    const left = (row.expires_at || 0) - Date.now() / 1000;
    return row.type === 'USER' && row.status === 'healthy' && left > 0 && left <= 7200;
  }
  begin(row: Entry, action: string) {
    this.selected = row;
    this.action = action;
    this.message = this.error = this.secret = this.password = this.target = '';
    this.source = 'managed';
    this.account = row.account || '';
    this.connection = this.data?.accounts[0]?.id || '';
    this.reauth = false;
    this.cdr.detectChanges();
    this.changes.saved();
    this.panel.nativeElement.showModal();
  }
  close() {
    this.changes.saved();
    this.secret = this.password = this.error = '';
    this.selected = undefined;
    this.panel.nativeElement.close();
  }
  submit() {
    const row = this.selected;
    if (this.busy || !row) return;
    this.busy = true;
    this.error = '';
    if (this.reauth) {
      const password = this.password;
      this.password = '';
      this.api.request('POST', '/auth/reauthenticate', { password }).subscribe({
        next: () => {
          this.busy = this.reauth = false;
          this.submit();
        },
        error: () => {
          this.error = 'Identity confirmation failed. Check your password or sign in again.';
          this.busy = false;
          this.cdr.markForCheck();
        },
      });
      return;
    }
    const manual = this.action === 'prepare' && this.source === 'managed';
    const payload = {
      revision: row.revision,
      action: this.action,
      source: this.source,
      secret: manual ? this.secret : undefined,
      account: manual ? this.account : '',
      connection_id: this.source === 'facebook_login' ? this.connection : undefined,
      target: this.target.trim(),
    };
    this.api.request<{ outcome: string }>('POST', '/admin/keys/' + row.key, payload).subscribe({
      next: (result) => {
        this.close();
        const status = result.outcome;
        this.message =
          this.names[row.key] +
          ' ? ' +
          (status === 'tested'
            ? 'Replacement verified. Review the account and activate within ten minutes.'
            : status.replaceAll('_', ' ') +
              (['healthy', 'saved', 'activated'].includes(status)
                ? '.'
                : '. Active selection unchanged.'));
        this.load();
      },
      error: (e) => {
        this.busy = false;
        this.reauth = e.error?.detail?.code === 'reauth_required';
        this.error = requestMessage(e, 'Request failed. Check the fields and try again.');
        this.cdr.detectChanges();
        this.panel.nativeElement.querySelector<HTMLInputElement>('#confirm-key')?.focus();
      },
    });
  }
}
