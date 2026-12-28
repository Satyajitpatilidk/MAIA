import { watchEdits, editor } from '../../core/unsaved';
import { RequestStateComponent } from '../../shared/request-state.component';
import { requestMessage } from '../../core/request-message';
import { CommonModule } from '@angular/common';
import {
  ChangeDetectorRef,
  Component,
  ElementRef,
  Input,
  OnInit,
  ViewChild,
  inject,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { firstValueFrom } from 'rxjs';
import { ApiService } from '../../core/api.service';

interface Account {
  id: string;
  user_role: string;
  username: string;
  login_id: string;
  is_active: number;
}
interface Entry {
  rule: Rule;
  id: string;
  delegated: boolean;
  paused: boolean;
  value: boolean | null;
  inherit: boolean;
  effective: boolean;
}
interface Rule {
  score: number;
  risk: string;
  impact: string;
  fallback?: string;
  requires?: string;
  feature: string;
  action: string;
  is_enabled: boolean;
  principal_role?: string;
  user_id?: string;
}
interface Catalog {
  catalog: Record<string, Rule[]>;
  defaults: Record<string, Rule[]>;
  delegated: string[];
  paused?: string[];
  grants_enabled?: boolean;
  role_overrides: Rule[];
  account_overrides: Rule[];
}
interface Grant {
  id: string;
  target_user_id: string;
  grantee_user_id: string;
  scopes: string[];
  expires_at: string;
}
interface Edit {
  feature: string;
  action: string;
  expected: boolean | null;
  enabled: boolean | null;
}
interface Audit {
  id: number;
  actor: string;
  account?: string;
  role?: string;
  time: string;
  changes: Edit[];
  reason: string;
}
interface Preview {
  affected: number;
  evaluated: number;
  changes: (Rule & { count: number; enabled: boolean })[];
}
interface Change {
  title: string;
  url: string;
  method: string;
  body: Record<string, unknown>;
  reason: boolean;
  skipCritical?: boolean;
}
@Component({
  selector: 'app-policy',
  standalone: true,
  imports: [RequestStateComponent, FormsModule, CommonModule],
  templateUrl: './policy.component.html',
  styleUrl: './policy.component.scss',
})
export class PolicyComponent implements OnInit {
  private readonly accessEdits = watchEdits('the access grant', () =>
    [this.recipient,this.owner,this.scope,this.recordId,this.hours]);
  private readonly decisionEdits = editor('the policy review', () =>
    this.pending && (this.reason || this.password) && [this.pending.url,!!this.reason,!!this.password]);
  dismiss() { if (!this.decisionEdits.intercept(() => this.close())) this.close(); }
  @Input() queue = false;
  @Input() canStop = false;
  @ViewChild('confirmation') dialog!: ElementRef<HTMLDialogElement>;
  private api = inject(ApiService);
  private cd = inject(ChangeDetectorRef);
  users: Account[] = [];
  catalog?: Catalog;
  grants: {
    observed_since?: string;
    observations?: { account: string; permission: string; time: string }[];
    tracked?: string[];
    preview?: {
      stage: string;
      changes: {
        id: string;
        role: string;
        added: string[];
        removed: string[];
        current: string[];
      }[];
    };
    items: Grant[];
    issuer: string;
    scopes: string[];
  } = {
    items: [],
    issuer: '',
    scopes: [],
  };
  jobs: { id: string; status: string; updated: string }[] = [];
  role = 'ADMIN';
  uid = '';
  search = '';
  risk = '';
  status = '';
  recipient = '';
  owner = '';
  recordId = '';
  scope = 'account:read';
  hours = 1;
  busy = false;
  error = '';
  notice = '';
  reason = '';
  password = '';
  reauth = false;
  pending?: Change;
  preview?: Preview;
  panel = 'Permissions';
  history: Audit[] = [];
  cursor?: number;
  monitorSearch = '';
  monitorRisk = '';
  exceptionsOnly = false;
  async loadHistory(more = false) {
    this.busy = true;
    try {
      const page = await firstValueFrom(
        this.api.request<{ items: Audit[]; before?: number }>(
          'GET',
          '/admin/policy/history',
          undefined,
          more ? { before: this.cursor } : {},
        ),
      );
      this.history = more ? [...this.history, ...page.items] : page.items;
      this.cursor = page.before;
    } catch {
      this.error = 'Unable to retrieve change history.';
    } finally {
      this.busy = false;
      this.cd.markForCheck();
    }
  }
  selectPanel(name: string) {
    this.panel = name;
    this.error = this.notice = '';
    if (name === 'History') void this.loadHistory();
  }
  inspect(id: string, role: string) {
    this.role = role;
    this.uid = id;
    this.search = this.status = this.risk = '';
    this.panel = 'Permissions';
  }
  restore(entry: Audit) {
    const changes = entry.changes.map((change) => ({
      ...change,
      expected: change.enabled,
      enabled: change.expected,
    }));
    this.review(
      'Restore previous settings for ' +
        (entry.account ? this.name(entry.account) : entry.role) +
        ' from change #' +
        entry.id +
        '?\n' +
        changes
          .map((c) => c.feature + ' / ' + c.action + ' - ' + this.setting(c.enabled))
          .join('\n'),
      '/admin/policy',
      { role: entry.role, account: entry.account || null, changes },
      'PUT',
    );
  }
  setting(value: boolean | null) {
    return value === null ? 'Inherit' : value ? 'Allow' : 'Deny';
  }
  combinations(keys: Set<string>) {
    const results: string[] = [];
    const warn = (message: string, ...required: string[]) => {
      if (required.every((k) => keys.has(k))) results.push(message);
    };
    warn(
      'Can draft, approve and publish content.',
      'opportunities:draft',
      'opportunities:approve',
      'opportunities:publish',
    );
    warn('Can connect accounts and publish.', 'opportunities:connect', 'opportunities:publish');
    warn(
      'Can reset credentials and generate delivery PDFs.',
      'admin.users:reset',
      'admin.users:pdf',
    );
    warn(
      'Can suspend users and end their sessions.',
      'admin.users:suspend',
      'admin.users:revoke_sessions',
    );
    warn('Can create accounts and issue credentials.', 'admin.users:create', 'admin.users:issue');
    warn(
      'Can export opportunity data and download files.',
      'opportunities:export',
      'files:read',
      'files:download',
    );
    warn(
      'Can edit and replace company information.',
      'company_context:information.edit',
      'company_context:restore',
    );
    warn(
      'Can start, retry and resume paid research.',
      'research:start',
      'research:retry',
      'research:resume',
    );
    return results;
  }
  get monitor() {
    const catalog = this.catalog!;
    const ratings = new Map(
      catalog.catalog['ADMIN'].map((r) => [r.feature + ':' + r.action, r.risk]),
    );
    const observed = new Map(
      (this.grants.observations || []).map((r) => [r.account + '/' + r.permission, r.time]),
    );
    const tracked = new Set(this.grants.tracked);
    const query = this.monitorSearch.trim().toLowerCase();
    return (this.grants.preview?.changes || [])
      .filter((x) => x.role !== 'SUPER_ADMIN')
      .map((x) => {
        const exceptions = catalog.account_overrides.filter((r) => r.user_id === x.id).length;
        const permissions = x.current.filter(
          (k) => !this.monitorRisk || ratings.get(k) === this.monitorRisk,
        );
        const unseen = permissions.filter((k) => tracked.has(k) && !observed.has(x.id + '/' + k));
        return {
          ...x,
          name: this.name(x.id),
          exceptions,
          unseen,
          high: x.current.filter((k) => ratings.get(k) === 'High').length,
          critical: x.current.filter((k) => ratings.get(k) === 'Critical').length,
          warnings: this.combinations(new Set(x.current)),
          matches: permissions.map((key) => ({
            key,
            risk: ratings.get(key),
            time: observed.get(x.id + '/' + key),
          })),
        };
      })
      .filter(
        (x) =>
          (!this.exceptionsOnly || x.exceptions) &&
          (!this.monitorRisk || x.matches.length) &&
          (!query ||
            (x.name + ' ' + x.role).toLowerCase().includes(query) ||
            x.matches.some((m) => this.label(m.key).includes(query) || m.key.includes(query))),
      );
  }
  async getPreview(change: Change) {
    const { role, account, changes, ...single } = change.body;
    try {
      const result = await firstValueFrom(
        this.api.request<Preview>('POST', '/admin/policy/preview', {
          role,
          account,
          changes: changes || [single],
        }),
      );
      if (this.pending !== change) return;
      if (
        change.skipCritical &&
        result.changes.some((row) => row.enabled && row.risk === 'Critical')
      ) {
        this.error =
          'An individual exception would enable critical access. Review exceptions before using Allow except critical.';
        return;
      }
      this.preview = result;
    } catch (e: any) {
      if (this.pending === change)
        this.error = requestMessage(e, 'Preview failed. Refresh permissions.');
    } finally {
      this.cd.markForCheck();
    }
  }

  get eligible() {
    return this.users.filter((u) => u.user_role === this.role);
  }
  get recipients() {
    return this.users.filter(
      (u) => u.is_active && u.user_role !== 'USER' && u.id !== this.grants.issuer,
    );
  }
  get owners() {
    return this.users.filter(
      (u) =>
        u.is_active &&
        u.id !== this.recipient &&
        (u.user_role === 'USER' ||
          this.recipients.find((a) => a.id === this.recipient)?.user_role === 'SUPER_ADMIN'),
    );
  }
  name(uid: string) {
    const u = this.users.find((u) => u.id === uid);
    return u ? u.username + ' (' + u.login_id + ')' : uid;
  }
  get rows(): Entry[] {
    return this.entries(this.role, this.uid);
  }
  get comparison() {
    const user = new Map(this.entries('USER', '').map((row) => [row.id, row.effective]));
    return this.entries('ADMIN', '')
      .map((row) => ({ ...row, user: user.get(row.id) }))
      .filter((row) => row.user !== row.effective);
  }
  get exposure() {
    const items = this.monitor;
    return {
      items,
      critical: items.filter((x) => x.critical).length,
      warnings: items.filter((x) => x.warnings.length).length,
      exceptions: items.filter((x) => x.exceptions).length,
    };
  }
  private entries(role: string, uid: string): Entry[] {
    const c = this.catalog;
    if (!c) return [];
    const index = (items: Rule[]) =>
      new Map(items.map((r) => [r.feature + ':' + r.action, r.is_enabled]));
    const defaults = index(c.defaults[role]);
    const roles = index(c.role_overrides.filter((r) => r.principal_role === role));
    const personal = index(c.account_overrides.filter((r) => r.user_id === uid));
    return c.catalog[role]
      .map((rule) => {
        const id = rule.feature + ':' + rule.action;
        const parent = rule.feature + ':' + rule.fallback;
        const delegated = c.delegated.includes(id);
        const paused = !!c.paused?.includes(id);
        const base = rule.fallback ? (roles.get(parent) ?? defaults.has(parent)) : defaults.has(id);
        const roleValue = delegated ? false : (roles.get(id) ?? base);
        const inherited =
          rule.fallback && personal.has(parent)
            ? !!personal.get(parent) && (roles.get(id) ?? true)
            : roleValue;
        const prerequisite = uid ? (personal.get(parent) ?? base) : base;
        const value = (uid ? personal : roles).get(id) ?? null;
        const inherit = rule.requires
          ? prerequisite && (uid ? (roles.get(id) ?? true) : true)
          : uid
            ? inherited
            : base;
        return {
          rule,
          id,
          delegated,
          paused,
          value,
          inherit,
          effective: !paused && (!rule.requires || prerequisite) && (value ?? inherit),
        };
      })
      .filter((row) => !!uid || !row.delegated);
  }
  get overview() {
    const entries = this.rows;
    const allowed = entries.filter((row) => row.effective);
    const groups = new Map<string, Entry[]>();
    const query = this.search.toLowerCase().trim();
    for (const row of entries) {
      if (this.risk && row.rule.risk !== this.risk) continue;
      if (this.status && row.effective !== (this.status === 'Allowed')) continue;
      if (!row.id.includes(query) && !this.label(row.id).includes(query)) continue;
      const name = row.rule.feature;
      if (!groups.has(name)) groups.set(name, []);
      groups.get(name)!.push(row);
    }
    const modules = Array.from(groups, ([name, rows]) => ({
      name,
      rows,
      sections: this.sections(rows),
      count: rows.filter((r) => r.effective).length,
      readOnly: rows.every(
        (row) => !row.effective || /(^|\.)(read|view|list|preview|details)$/.test(row.rule.action),
      ),
      maximum: Math.max(...rows.map((r) => r.rule.score)),
      bulk: rows.filter((r) => !r.delegated && !r.paused),
    }));
    const warnings = this.combinations(new Set(allowed.map((row) => row.id)));
    return {
      modules,
      warnings,
      total: entries.length,
      allowed: allowed.length,
      high: allowed.filter((row) => row.rule.risk === 'High').length,
      critical: allowed.filter((row) => row.rule.risk === 'Critical').length,
    };
  }
  private sections(rows: Entry[]) {
    const sections = new Map<string, Entry[]>();
    for (const row of rows) {
      const key = row.rule.fallback ? row.rule.action.split('.')[0] : '';
      if (!sections.has(key)) sections.set(key, []);
      sections.get(key)!.push(row);
    }
    return Array.from(sections, ([key, items]) => ({ key, items })).sort((a, b) =>
      a.key.localeCompare(b.key),
    );
  }
  label(key: string) {
    return key.replace(/[_.:]/g, ' ');
  }
  get filtered() {
    return !!(this.search.trim() || this.status || this.risk);
  }
  bulk(rows: Entry[], enabled: boolean | null, skipCritical = false) {
    if (this.filtered) return;
    const edits = rows.filter(
      (r) =>
        !r.delegated &&
        !r.paused &&
        r.value !== enabled &&
        !(skipCritical && r.rule.risk === 'Critical'),
    );
    if (!edits.length) {
      this.notice = 'All eligible actions already have this setting.';
      return;
    }
    const changes: Edit[] = edits.map(({ rule, value }) => ({
      feature: rule.feature,
      action: rule.action,
      expected: value,
      enabled,
    }));
    // Granting a parent could implicitly grant a previously blocked critical child.
    const blocked = skipCritical
      ? rows.filter(
          (row) =>
            !row.delegated &&
            !row.paused &&
            row.rule.risk === 'Critical' &&
            !row.effective &&
            row.value !== false &&
            row.rule.requires &&
            edits.some((parent) => parent.rule.action === row.rule.requires),
        )
      : [];
    for (const row of blocked)
      changes.push({
        feature: row.rule.feature,
        action: row.rule.action,
        expected: row.value,
        enabled: false,
      });
    const target = this.uid
      ? this.name(this.uid)
      : this.role + ' role (' + this.eligible.length + ' accounts, individual overrides retained)';
    const mode = enabled === null ? 'Inherit' : enabled ? 'Allow' : 'Deny';
    const details = edits.map(
      ({ rule }) =>
        this.label(rule.action) + ' / ' + rule.risk + ' ' + rule.score + '/10 - ' + rule.impact,
    );
    this.review(
      [
        target,
        mode + ' / ' + this.label(edits[0].rule.feature) + ' / ' + changes.length + ' changes',
        ...blocked.map((row) => 'Keep denied / ' + this.label(row.rule.action) + ' / Critical'),
        ...details,
      ].join('\n'),
      '/admin/policy',
      { role: this.role, account: this.uid || null, changes },
      'PUT',
      true,
      skipCritical,
    );
  }
  async ngOnInit() {
    await this.load();
  }
  loadFailed = false;
  async load() {
    this.loadFailed = false;
    this.error = '';
    this.busy = true;
    this.error = '';
    try {
      if (this.queue) {
        this.jobs = await firstValueFrom(
          this.api.request<typeof this.jobs>('GET', '/admin/active-jobs'),
        );
        return;
      }
      const users: Account[] = [];
      for (;;) {
        const page = await firstValueFrom(
          this.api.request<Account[]>('GET', '/accounts', undefined, {
            offset: users.length,
            limit: 200,
          }),
        );
        users.push(...page);
        if (page.length < 200) break;
      }
      this.users = users;
      if (!this.eligible.some((u) => u.id === this.uid)) this.uid = '';
      this.catalog = await firstValueFrom(this.api.request<Catalog>('GET', '/admin/permissions'));
      this.grants = await firstValueFrom(
        this.api.request<typeof this.grants>('GET', '/admin/access-grants'),
      );
      if (this.panel === 'History') await this.loadHistory();
    } catch (e) {
      this.catalog = undefined;
      this.jobs = [];
      this.loadFailed = true;
      this.error = requestMessage(e, 'Unable to load current access.');
    } finally {
      this.busy = false;
      this.cd.markForCheck();
    }
  }
  review(
    title: string,
    url: string,
    body: Record<string, unknown>,
    method = 'POST',
    reason = true,
    skipCritical = false,
  ) {
    this.pending = { title, url, body, method, reason, skipCritical };
    this.preview = undefined;
    if (url === '/admin/policy') void this.getPreview(this.pending);
    this.reason = this.error = this.notice = this.password = '';
    this.reauth = false;
    this.cd.detectChanges();
    this.dialog.nativeElement.showModal();
  }
  policy(rule: Rule, expected: boolean | null, enabled: boolean | null, inherit: boolean) {
    const who = this.uid
      ? this.name(this.uid)
      : this.role + ' role (' + this.eligible.length + ' accounts, individual overrides retained)';
    this.review(
      who +
        ' / ' +
        rule.feature +
        ' / ' +
        rule.action +
        ' / ' +
        (enabled === null ? 'Inherit / ' : '') +
        ((enabled ?? inherit) ? 'Allow' : 'Deny') +
        '\n' +
        rule.risk +
        ' / ' +
        rule.score +
        '/10 - ' +
        rule.impact,
      '/admin/policy',
      {
        role: this.role,
        account: this.uid || null,
        feature: rule.feature,
        action: rule.action,
        enabled,
        expected,
      },
      'PUT',
    );
  }
  roleChange() {
    const role = this.role === 'ADMIN' ? 'USER' : 'ADMIN';
    this.review(
      'Change ' +
        this.name(this.uid) +
        ' to ' +
        role +
        '? This ends sessions and clears administrative overrides and grants.',
      '/admin/users/' + this.uid + '/role',
      { role, expected: this.role },
    );
  }
  grant() {
    this.review(
      'Allow ' +
        this.name(this.recipient) +
        ' to read ' +
        this.name(this.owner) +
        ' / ' +
        this.scope +
        (this.recordId.trim() ? ' record ' + this.recordId.trim() : ' (all matching records)') +
        ' for ' +
        this.hours +
        ' hour(s)?',
      '/admin/access-grants',
      {
        grantee_user_id: this.recipient,
        target_user_id: this.owner,
        resource_id: this.recordId.trim() || null,
        scopes: [this.scope],
        expires_at: new Date(Date.now() + this.hours * 3600000).toISOString(),
      },
    );
  }
  close() {
    this.pending = undefined;
    this.password = this.reason = this.error = '';
    this.dialog.nativeElement.close();
  }
  async save() {
    const p = this.pending;
    if (
      !p ||
      (p.url === '/admin/policy' && !this.preview) ||
      this.busy ||
      (p.reason && !this.reason.trim())
    )
      return;
    this.busy = true;
    this.error = '';
    try {
      if (this.reauth) {
        const password = this.password;
        this.password = '';
        await firstValueFrom(this.api.request('POST', '/auth/reauthenticate', { password }));
        this.reauth = false;
      }
      await firstValueFrom(
        this.api.request(
          p.method,
          p.url,
          p.reason ? { ...p.body, reason: this.reason.trim() } : undefined,
        ),
      );
      if (p.url === '/admin/access-grants') this.accessEdits.saved();
      this.close();
      this.notice = 'Change saved.';
      await this.load();
    } catch (e: any) {
      const d = e.error?.detail;
      if (d?.code === 'reauth_required') this.reauth = true;
      this.error = requestMessage(e, 'Change failed. Check your input and refresh before retrying.');
    } finally {
      this.busy = false;
      this.cd.detectChanges();
      if (this.reauth) this.dialog.nativeElement.querySelector('input')?.focus();
    }
  }
}
