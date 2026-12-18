import { CommonModule } from '@angular/common';
import { ChangeDetectorRef, Component, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute } from '@angular/router';
import { ApiService } from '../../core/api.service';

type AdminTab = 'users' | 'permissions' | 'monitoring' | 'audit' | 'providers' | 'integrations' | 'agents';
interface InstagramGraphTokenStatus {
  missing_settings: string[];
  active_source: 'facebook_login' | 'environment' | null;
}

@Component({
  selector: 'app-admin-center',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './admin-center.component.html',
  styleUrl: './admin-center.component.scss',
})
export class AdminCenterComponent implements OnInit {
  private readonly api = inject(ApiService);
  private readonly route = inject(ActivatedRoute);
  private readonly cdr = inject(ChangeDetectorRef);
  readonly tabs: AdminTab[] = ['users', 'permissions', 'monitoring', 'audit', 'providers', 'integrations', 'agents'];
  activeTab: AdminTab = 'users';
  role = '';
  error = '';
  notice = '';
  busy = false;
  users: any[] = [];
  userSearch = '';
  userRoleFilter = '';
  selectedUserId = '';
  monitoring: any;
  auditRows: any[] = [];
  auditFilter: any = { user_id: '', action: '', resource: '', result: '' };
  providers: any[] = [];
  integrations: any[] = [];
  graphTokenStatus: InstagramGraphTokenStatus | null = null;
  graphTokenBusy = false;
  graphTokenTest: { outcome: 'SUCCEEDED' | 'FAILED'; message: string } | null = null;
  agents: any[] = [];
  permissionOverrides: any[] = [];
  createUser: any = { username: '', login_id: '', user_role: 'USER', initial_password: '' };
  permission: any = { feature: 'research', action: 'read', is_enabled: true };
  providerForm: any = { provider_name: '', display_name: '', model_name: '', base_url: '' };
  integrationForm: any = { integration_type: '', name: '', config_text: '{}', automatic_fallback: false };
  credentialInputs: Record<string, string> = {};
  agentConfig: Record<string, { timeout_seconds: number; max_retries: number }> = {};

  ngOnInit(): void {
    const instagramStatus = this.route.snapshot.queryParamMap.get('instagram');
    const instagramReason = this.route.snapshot.queryParamMap.get('instagram_reason') || '';
    this.api.getMyProfile().subscribe({
      next: (profile) => {
        this.role = profile.user_role;
        this.cdr.markForCheck();
        if (instagramStatus) this.activeTab = 'integrations';
        this.loadTab();
        if (instagramStatus) this.handleInstagramRedirect(instagramStatus, instagramReason);
      },
      error: (error) => this.fail(error),
    });
  }

  private handleInstagramRedirect(status: string, reason: string): void {
    if (status === 'connected') {
      this.notice = 'Facebook authorization completed. Test the connection, then set it as the shared default.';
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

  selectTab(tab: AdminTab): void {
    this.activeTab = tab;
    this.loadTab();
  }

  private loadTab(): void {
    this.error = '';
    if (this.activeTab === 'users') this.loadUsers();
    else if (this.activeTab === 'permissions') {
      if (this.role !== 'SUPER_ADMIN') {
        this.error = 'Super Admin role required';
        return;
      }
      if (this.selectedUserId) this.loadPermissions();
    }
    else if (this.activeTab === 'monitoring') this.loadMonitoring();
    else if (this.activeTab === 'audit') this.loadAudit();
    else if (this.activeTab === 'providers') this.loadProviders();
    else if (this.activeTab === 'integrations') this.loadIntegrations();
    else this.loadAgents();
  }

  private request<T>(method: string, path: string, body?: any, params?: Record<string, any>, onSuccess?: (value: T) => void): void {
    this.busy = true;
    this.api.request<T>(method, path, body, params).subscribe({
      next: (value) => {
        this.busy = false;
        onSuccess?.(value);
        this.cdr.markForCheck();
      },
      error: (error) => {
        this.busy = false;
        this.fail(error);
      },
    });
  }

  private fail(error: any): void {
    this.cdr.markForCheck();
    const detail = error?.error?.detail;
    if (typeof detail === 'string' && detail.trim()) {
      this.error = detail;
      return;
    }
    if (Array.isArray(detail)) {
      const messages = detail
        .map((item) => {
          if (typeof item === 'string') return item;
          if (!item || typeof item !== 'object') return '';
          const message = typeof item.msg === 'string' ? item.msg : '';
          const location = Array.isArray(item.loc) ? item.loc.filter((part: unknown) => part !== 'body').join(' → ') : '';
          return [location, message].filter(Boolean).join(': ');
        })
        .filter(Boolean);
      this.error = messages.length ? messages.join('; ') : 'The request contains invalid data.';
      return;
    }
    if (detail && typeof detail === 'object') {
      this.error = typeof detail.message === 'string'
        ? detail.message
        : typeof detail.msg === 'string'
          ? detail.msg
          : 'The request could not be completed.';
      return;
    }
    this.error = typeof error?.message === 'string' && error.message.trim() ? error.message : 'Request failed';
  }

  private notify(message: string): void {
    this.notice = message;
    this.error = '';
  }

  loadUsers(): void {
    this.request<any[]>('GET', '/accounts', undefined, {
      search: this.userSearch,
      role: this.userRoleFilter,
    }, (rows) => this.users = rows);
  }

  createAccount(): void {
    this.request<any>('POST', '/accounts', this.createUser, undefined, (account) => {
      this.createUser = { username: '', login_id: '', user_role: 'USER', initial_password: '' };
      this.notify(`Account ${account.login_id} created`);
      this.loadUsers();
    });
  }

  generateInitialPassword(): void {
    const groups = [
      'ABCDEFGHJKLMNPQRSTUVWXYZ',
      'abcdefghijkmnopqrstuvwxyz',
      '23456789',
      '!@#$%&*+-_?',
    ];
    const characters = groups.map((group) => group[this.secureRandomIndex(group.length)]);
    const alphabet = groups.join('');
    while (characters.length < 20) characters.push(alphabet[this.secureRandomIndex(alphabet.length)]);
    for (let index = characters.length - 1; index > 0; index--) {
      const swapIndex = this.secureRandomIndex(index + 1);
      [characters[index], characters[swapIndex]] = [characters[swapIndex], characters[index]];
    }
    this.createUser.initial_password = characters.join('');
  }

  private secureRandomIndex(length: number): number {
    const randomByte = new Uint8Array(1);
    const limit = Math.floor(256 / length) * length;
    do {
      globalThis.crypto.getRandomValues(randomByte);
    } while (randomByte[0] >= limit);
    return randomByte[0] % length;
  }

  changeAccountStatus(user: any, isActive: boolean): void {
    this.request<any>('PATCH', `/accounts/${user.id}/status`, { is_active: isActive }, undefined, () => {
      this.notify(`Account ${isActive ? 'activated' : 'terminated'}`);
      this.loadUsers();
    });
  }

  resetPassword(user: any, password: string): void {
    if (!password) return;
    this.request<void>('POST', `/accounts/${user.id}/password-reset`, { password }, undefined, () => {
      this.notify('Password reset completed');
    });
  }

  loadPermissions(): void {
    if (!this.selectedUserId) {
      this.permissionOverrides = [];
      return;
    }
    this.request<any[]>('GET', `/admin/users/${this.selectedUserId}/permissions`, undefined, undefined, (rows) => {
      this.permissionOverrides = rows;
    });
  }

  canOpenTab(tab: AdminTab): boolean {
    return this.role === 'SUPER_ADMIN' || ['users', 'monitoring', 'audit'].includes(tab);
  }

  savePermission(): void {
    if (!this.selectedUserId) return;
    this.request<any>(
      'PUT',
      `/admin/users/${this.selectedUserId}/permissions`,
      this.permission,
      undefined,
      () => {
        this.notify('Account permission override saved');
        this.loadPermissions();
      },
    );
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
      this.loadAgents();
    });
  }
}
