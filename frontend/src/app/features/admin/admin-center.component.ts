import { editor } from '../../core/unsaved';
import { RequestStateComponent } from '../../shared/request-state.component';
import { requestMessage } from '../../core/request-message';
import { CommonModule } from '@angular/common';
import { ChangeDetectorRef, Component, HostListener, OnInit, OnDestroy, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute } from '@angular/router';
import { ApiService } from '../../core/api.service';

import { PolicyComponent } from './policy.component';
import { KeysComponent } from './keys.component';
import { SecurityComponent } from './security.component';

type AdminTab = 'account security' | 'security activity' | 'users' | 'permissions' | 'monitoring' | 'audit' | 'api keys' | 'providers' | 'integrations' | 'agents';
interface InstagramGraphTokenStatus {
  missing_settings: string[];
  active_source: 'facebook_login' | 'environment' | 'managed' | 'disabled' | null;
}

@Component({
  selector: 'app-admin-center',
  standalone: true,
  imports: [RequestStateComponent, CommonModule, FormsModule, SecurityComponent, KeysComponent, PolicyComponent],
  templateUrl: './admin-center.component.html',
  styleUrl: './admin-center.component.scss',
})
export class AdminCenterComponent implements OnInit, OnDestroy {
  private readonly edits = editor('Administration', () => {
    const p = this.providerForm, i = this.integrationForm;
    const credentials = Object.keys(this.credentialInputs).filter(k => this.credentialInputs[k]);
    const config = i.config_text !== '{}';
    if (p.provider_name || p.display_name || p.base_url || p.model_name || credentials.length ||
        i.integration_type || i.name || i.automatic_fallback || config)
      return [this.activeTab, credentials, !!p.base_url, p.provider_name, p.display_name,
        p.model_name, i.integration_type, i.name, i.automatic_fallback, config];
    return this.agents.some(a => this.agentChanged(a)) && this.agentConfig;
  });
  private agentChanged(agent: any) {
    const values = this.agentConfig[agent.name];
    return values && (values.timeout_seconds !== (agent.timeout_seconds ?? 30) ||
      values.max_retries !== (agent.max_retries ?? 1));
  }
  private discardForms() {
    this.providerForm = { provider_name: '', display_name: '', model_name: '', base_url: '' };
    this.integrationForm = { integration_type: '', name: '', config_text: '{}', automatic_fallback: false };
    this.credentialInputs = {};
    for (const a of this.agents) this.agentConfig[a.name] = {
      timeout_seconds: a.timeout_seconds ?? 30, max_retries: a.max_retries ?? 1,
    };
  }
  private readonly api = inject(ApiService);
  private readonly route = inject(ActivatedRoute);
  private readonly cdr = inject(ChangeDetectorRef);
  readonly tabs: AdminTab[] = ['users', 'account security', 'security activity', 'permissions', 'monitoring', 'audit', 'api keys', 'providers', 'integrations', 'agents'];
  activeTab: AdminTab = 'users';
  role = '';
  error = '';
  notice = '';
  busy = false;
  monitoring: any;
  auditRows: any[] = [];
  auditFilter: any = { user_id: '', action: '', resource: '', result: '' };
  providers: any[] = [];
  integrations: any[] = [];
  graphTokenStatus: InstagramGraphTokenStatus | null = null;
  graphTokenBusy = false;
  graphTokenTest: { outcome: 'SUCCEEDED' | 'FAILED'; message: string } | null = null;
  agents: any[] = [];
  securityAccess={read:false,activity:false,capabilities:[] as string[]};
  providerForm: any = { provider_name: '', display_name: '', model_name: '', base_url: '' };
  integrationForm: any = { integration_type: '', name: '', config_text: '{}', automatic_fallback: false };
  credentialInputs: Record<string, string> = {};
  agentConfig: Record<string, { timeout_seconds: number; max_retries: number }> = {};

  retryRead?: () => void;
  ngOnInit(): void { this.loadProfile(); }

  private loadProfile(): void {
    if (this.retryRead) this.error = '';
    this.retryRead = undefined;
    const instagramStatus = this.route.snapshot.queryParamMap.get('instagram');
    const instagramReason = this.route.snapshot.queryParamMap.get('instagram_reason') || '';
    this.api.getMyProfile().subscribe({
      next: (profile) => {
        this.role = profile.user_role;
        if (this.role === 'ADMIN') {
          this.refreshAccess();
          this.pollAccess = setInterval(() => {
            if (document.visibilityState === 'visible') this.refreshAccess();
          }, 60000);
          return;
        }
        if (this.role !== 'SUPER_ADMIN') {
          this.fail({status: 403});
          return;
        }
        this.cdr.markForCheck();
        if (instagramStatus && this.role === 'SUPER_ADMIN') this.activeTab = 'api keys';
        this.loadTab();
        if (instagramStatus) this.handleInstagramRedirect(instagramStatus, instagramReason);
      },
      error: (error) => this.fail(error, () => this.loadProfile()),
    });
  }

  private pollAccess?: ReturnType<typeof setInterval>;
  private accessRequest = 0;
  ngOnDestroy() {
    clearInterval(this.pollAccess);
    this.accessRequest++;
  }

  @HostListener('window:focus')
  refreshAccess(): void {
    if (this.role !== 'ADMIN') return;
    const version = ++this.accessRequest;
    this.api.request<typeof this.securityAccess>('GET','/accounts/security-permissions').subscribe({
      next: rights => {
        if (version !== this.accessRequest) return;
        if (this.retryRead === this.retryAccess || this.error === 'No administration permissions assigned.') {
          this.retryRead = undefined;
          this.error = '';
        }
        if (JSON.stringify(this.securityAccess) !== JSON.stringify(rights)) {
          this.securityAccess = rights;
          this.auditRows = [];
          this.monitoring = undefined;
          const tab = this.canOpenTab(this.activeTab) ? this.activeTab : this.tabs.find(t => this.canOpenTab(t));
          if (tab) this.selectTab(tab);
        }
        if (!this.tabs.some(t => this.canOpenTab(t))) this.error = 'No administration permissions assigned.';
        this.cdr.markForCheck();
      },
      error: error => {
        if (version !== this.accessRequest) return;
        this.securityAccess = {read:false, activity:false, capabilities:[]};
        this.auditRows = [];
        this.monitoring = undefined;
        this.fail(error, this.retryAccess);
      }
    });
  }

  private handleInstagramRedirect(status: string, reason: string): void {
    if (status === 'connected') {
      this.notice = 'Facebook authorization completed. Choose the new Facebook connection under Switch source, test it and confirm activation.';
      return;
    }
    if (status === 'cancelled') {
      this.error = 'Facebook authorization was cancelled.';
      return;
    }
    const messages: Record<string, string> = {
      account_not_found: 'No matching linked Instagram professional account was found. Check the Facebook Page link and account ID, then reconnect.',
      multiple_accounts: 'More than one professional account is linked. Set META_INSTAGRAM_ACCOUNT_ID in the backend .env and reconnect.',
      permission_denied: 'Meta denied one or more requested permissions. Reconnect and approve Instagram profile, media, insights, and Page access.',
      token_expired: 'The Meta access token is expired or revoked. Reconnect the Instagram account.',
      credential_encryption_unavailable: 'Configure CREDENTIAL_ENCRYPTION_KEY on the backend, then reconnect.',
      meta_unavailable: 'MISA could not reach Meta. Check the network and retry authorization.',
      meta_request_rejected: 'Meta rejected the linked Page or Instagram account lookup. Check that you can manage the Facebook Page and that it is linked to the intended professional Instagram account, then reconnect.',
      invalid_state: 'The Facebook Login session expired or was already used. Start the connection again.',
    };
    this.error = messages[reason] || 'Instagram authorization failed. Check the Meta app configuration and try again.';
  }

  selectTab(tab: AdminTab, control?: HTMLSelectElement): void {
    if(!this.canOpenTab(tab))return;
    if (control) control.selectedIndex = this.tabs.filter(t => this.canOpenTab(t)).indexOf(this.activeTab);
    if (this.edits.within(() => {
      this.discardForms();
      this.openTab(tab);
      this.cdr.markForCheck();
    })) return;
    this.openTab(tab);
  }

  private openTab(tab: AdminTab) {
    this.activeTab = tab;
    this.loadTab();
  }

  private readonly retryAccess = () => {
    this.error = '';
    this.refreshAccess();
  };

  private loadTab(): void {
    this.retryRead = undefined;
    this.error = '';
    if (['users','account security','security activity','api keys'].includes(this.activeTab)) return;
    else if (this.activeTab === 'permissions') return;
    else if (this.activeTab === 'monitoring') this.loadMonitoring();
    else if (this.activeTab === 'audit') this.loadAudit();
    else if (this.activeTab === 'providers') this.loadProviders();
    else if (this.activeTab === 'integrations') this.loadIntegrations();
    else this.loadAgents();
  }

  private request<T>(method: string, path: string, body?: any, params?: Record<string, any>, onSuccess?: (value: T) => void): void {
    this.busy = true;
    const tab = this.activeTab;
    this.retryRead = undefined;
    this.error = '';
    this.api.request<T>(method, path, body, params).subscribe({
      next: (value) => {
        this.busy = false;
        onSuccess?.(value);
        this.cdr.markForCheck();
      },
      error: (error) => {
        this.busy = false;
        this.fail(error, method === 'GET' && tab === this.activeTab
          ? () => this.request(method, path, body, params, onSuccess) : undefined);
      },
    });
  }

  private fail(error: unknown, retry?: () => void): void {
    this.retryRead = retry;
    this.cdr.markForCheck();
    this.error = requestMessage(error);
  }

  private notify(message: string): void {
    this.notice = message;
    this.error = '';
  }

  canOpenTab(tab: AdminTab): boolean {
    if(this.role!=='SUPER_ADMIN' && tab==='account security')return this.securityAccess.read;
    if(this.role!=='SUPER_ADMIN' && tab==='security activity')return this.securityAccess.activity;
    return this.role === 'SUPER_ADMIN' || (this.role === 'ADMIN' && this.securityAccess.capabilities.includes('admin.'+tab+':read'));
  }

  loadMonitoring(): void {
    this.request<any>('GET', '/admin/monitoring', undefined, undefined, (value) => this.monitoring = value);
  }

  loadAudit(): void {
    this.request<any[]>('GET', '/admin/audit-logs', undefined, this.auditFilter, (rows) => this.auditRows = rows);
  }

  loadProviders(): void {
    this.request<any[]>('GET', '/admin/providers', undefined, undefined, (rows) => this.providers = rows);
  }

  addProvider(): void {
    this.request<any>('POST', '/admin/providers', this.providerForm, undefined, () => {
      this.providerForm = { provider_name: '', display_name: '', model_name: '', base_url: '' };
      this.notify('Provider saved as unverified');
      this.loadProviders();
    });
  }

  providerAction(id: string, action: 'test' | 'default' | 'enabled', isEnabled?: boolean): void {
    const method = action === 'enabled' ? 'PATCH' : 'POST';
    const path = `/admin/providers/${id}/${action}`;
    this.request<any>(method, path, action === 'enabled' ? { is_enabled: isEnabled } : {}, undefined, (result) => {
      this.notify(action === 'test' ? `${result.outcome}: ${result.summary}` : 'Provider updated');
      this.loadProviders();
    });
  }

  saveProviderCredential(id: string): void {
    const secret = this.credentialInputs[id];
    if (!secret) return;
    this.request<any>('PUT', `/admin/providers/${id}/credential`, { secret }, undefined, () => {
      this.credentialInputs[id] = '';
      this.notify('Credential stored securely; it will not be shown again');
      this.loadProviders();
    });
  }

  loadIntegrations(): void {
    this.request<any[]>('GET', '/admin/integrations', undefined, undefined, (rows) => this.integrations = rows);
    this.refreshGraphTokenStatus();
  }

  refreshGraphTokenStatus(): void {
    if (this.role !== 'SUPER_ADMIN' || this.graphTokenBusy) return;
    this.graphTokenBusy = true;
    this.graphTokenTest = null;
    this.api.request<InstagramGraphTokenStatus>('GET', '/admin/integrations/instagram/graph-token').subscribe({
      next: (status) => {
        this.graphTokenStatus = status;
        this.graphTokenBusy = false;
        this.cdr.markForCheck();
      },
      error: (error) => {
        this.graphTokenStatus = null;
        this.graphTokenBusy = false;
        this.fail(error);
        this.cdr.markForCheck();
      },
    });
  }

  testGraphToken(): void {
    if (this.role !== 'SUPER_ADMIN' || this.graphTokenBusy || this.graphTokenStatus?.missing_settings.length !== 0) return;
    this.graphTokenBusy = true;
    this.graphTokenTest = null;
    this.api.request<{ outcome: 'SUCCEEDED' | 'FAILED'; message: string }>('POST', '/admin/integrations/instagram/graph-token/test', {}).subscribe({
      next: (result) => {
        this.graphTokenTest = result;
        this.graphTokenBusy = false;
        this.cdr.markForCheck();
      },
      error: (error) => {
        this.graphTokenBusy = false;
        this.fail(error);
        this.cdr.markForCheck();
      },
    });
  }

  connectInstagram(): void {
    if (this.role !== 'SUPER_ADMIN') return;
    this.request<{ authorization_url: string }>(
      'POST',
      '/admin/integrations/instagram/facebook-login/start',
      {},
      undefined,
      (result) => {
        window.location.assign(result.authorization_url);
      },
    );
  }

  addIntegration(): void {
    let config: Record<string, unknown>;
    try {
      config = JSON.parse(this.integrationForm.config_text || '{}');
      if (!config || Array.isArray(config) || typeof config !== 'object') throw new Error('Configuration must be a JSON object');
    } catch (error) {
      this.fail(error);
      return;
    }
    this.request<any>('POST', '/admin/integrations', {
      integration_type: this.integrationForm.integration_type,
      name: this.integrationForm.name,
      config,
      automatic_fallback: this.integrationForm.automatic_fallback,
    }, undefined, () => {
      this.integrationForm = { integration_type: '', name: '', config_text: '{}', automatic_fallback: false };
      this.notify('Integration saved as unverified');
      this.loadIntegrations();
    });
  }

  integrationAction(id: string, action: 'test' | 'default' | 'enabled', isEnabled?: boolean): void {
    const method = action === 'enabled' ? 'PATCH' : 'POST';
    this.request<any>(
      method,
      `/admin/integrations/${id}/${action}`,
      action === 'enabled' ? { is_enabled: isEnabled } : {},
      undefined,
      (result) => {
        this.notify(action === 'test' ? `${result.outcome}: ${result.summary}` : 'Integration updated');
        this.loadIntegrations();
      },
    );
  }

  saveIntegrationCredential(id: string): void {
    const secret = this.credentialInputs[id];
    if (!secret) return;
    this.request<any>('PUT', `/admin/integrations/${id}/credential`, { secret }, undefined, () => {
      this.credentialInputs[id] = '';
      this.notify('Credential stored securely; it will not be shown again');
      this.loadIntegrations();
    });
  }

  loadAgents(): void {
    this.request<any[]>('GET', '/admin/agent-configurations', undefined, undefined, (rows) => {
      this.agents = rows;
      for (const agent of rows) {
        this.agentConfig[agent.name] = {
          timeout_seconds: agent.timeout_seconds ?? 30,
          max_retries: agent.max_retries ?? 1,
        };
      }
    });
  }

  saveAgentConfig(agent: any): void {
    this.request<any>('POST', `/admin/agents/${encodeURIComponent(agent.name)}/configuration`, this.agentConfig[agent.name], undefined, () => {
      this.notify(`New settings saved for ${agent.name}; running jobs are unchanged`);
      Object.assign(agent, this.agentConfig[agent.name]);
      if (!this.agents.some(a => this.agentChanged(a))) this.loadAgents();
    });
  }
}
