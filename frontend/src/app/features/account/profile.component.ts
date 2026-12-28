import { WorkspaceAccess } from '../../core/workspace-access';
import { watchEdits } from '../../core/unsaved';
import { RequestStateComponent } from '../../shared/request-state.component';
import { requestMessage } from '../../core/request-message';
import { SecurityComponent } from '../admin/security.component';
import { finalize } from 'rxjs';
import { CommonModule } from '@angular/common';
import { ChangeDetectorRef, Component, OnDestroy, OnInit, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ApiService } from '../../core/api.service';

@Component({
  selector: 'app-profile',
  standalone: true,
  imports: [RequestStateComponent, CommonModule, FormsModule, SecurityComponent],
  template: `
    <main class="profile-page">
      <header><div><p class="eyebrow">PERSONAL SETTINGS</p><h1>My Profile</h1><p class="muted">Update your contact details and workspace preferences.</p></div></header>
      <misa-request-state [error]="error" [retryable]="!profile" (retry)="loadProfile()" [loading]="loadingProfile ? 'Loading profile…' : ''"  /> @if (notice) {<p class="message success" role="status">{{ notice }}</p>}
      @if (profile) {
        @if (usage) {
          <section class="panel">
            <h2>My usage</h2>
            <p>Research jobs {{ usage.research_jobs }} &middot; Recorded research tokens {{ usage.research_tokens ?? 'Unavailable' }}</p>
            <p>Recorded recommendation tokens {{ usage.recommendation_tokens ?? 'Unavailable' }}</p>
            <p>Instagram research {{ usage.instagram_status }}</p>
          </section>
        }
        <form class="panel" (ngSubmit)="save()">
          <div class="identity">
            @if (pictureUrl) {<img [src]="pictureUrl" alt="Profile picture">} @else {<div class="avatar">{{ profile.display_name?.slice(0,1) || 'U' }}</div>}
            <label class="upload">Change picture<input type="file" accept="image/jpeg,image/png,image/webp" (change)="uploadPicture($event)"></label>
          </div>
          <div class="form-grid">
            <label>Display name<input name="display_name" [(ngModel)]="profile.display_name" required maxlength="120"></label>
            <label>Contact email<input name="contact_email" type="email" [(ngModel)]="profile.contact_email"></label>
            <label>Contact phone<input name="contact_phone" [(ngModel)]="profile.contact_phone"></label>
            <label>Login ID<input [value]="profile.login_id" disabled></label>
            <label>Role<input [value]="profile.user_role" disabled></label>
            <label>Account status<input [value]="profile.is_active ? 'Active' : 'Inactive'" disabled></label>
            <label>Theme<select name="theme" [(ngModel)]="profile.preferences.theme"><option value="light">Light</option><option value="dark">Dark</option><option value="system">System</option></select></label>
            <label>Time zone<input name="timezone" [(ngModel)]="profile.preferences.timezone" placeholder="UTC"></label>
            <label>Date format<select name="date_format" [(ngModel)]="profile.preferences.date_format"><option value="YYYY-MM-DD">YYYY-MM-DD</option><option value="MM/DD/YYYY">MM/DD/YYYY</option><option value="DD/MM/YYYY">DD/MM/YYYY</option></select></label>
            <label>Time format<select name="time_format" [(ngModel)]="profile.preferences.time_format"><option value="24h">24-hour</option><option value="12h">12-hour</option></select></label>
            <label>Default landing page<select name="default_landing_page" [(ngModel)]="profile.preferences.default_landing_page"><option [disabled]="!access.canOpen('/company-contexts')" value="/company-contexts">Company Contexts</option><option [disabled]="!access.canOpen('/research')" value="/research">Research</option><option [disabled]="!access.canOpen('/chat')" value="/chat">Chat</option><option [disabled]="!access.canOpen('/reports')" value="/reports">Reports</option><option [disabled]="!access.canOpen('/competitors')" value="/competitors">Competitors</option></select></label>
          </div>
          <fieldset><legend>Notification preferences</legend>
            @for (category of categories; track category.key) {<label class="check"><input type="checkbox" [name]="'notification-' + category.key" [(ngModel)]="profile.preferences.notification_preferences[category.key]">{{ category.label }}</label>}
          </fieldset>
          <button type="submit" [disabled]="busy">{{ busy ? 'Saving…' : 'Save preferences' }}</button>
        </form>
      <app-security mode="personal"/>
      }
    </main>`,
  styles: [`
    :host{display:block;color:var(--misa-text)}.profile-page{display:grid;gap:16px}h1{margin:4px 0;font-size:28px}.eyebrow{font-size:12px;letter-spacing:.1em;color:var(--misa-accent-text);font-weight:800}.muted{color:var(--misa-text-secondary);font-size:12px}.panel{padding:21px;border:1px solid var(--misa-border);border-radius:var(--misa-radius-card);background:var(--misa-surface-glass)}.identity{display:flex;align-items:center;gap:14px;margin-bottom:20px}.identity img,.avatar{width:64px;height:64px;border-radius:50%;object-fit:cover}.avatar{display:grid;place-items:center;background:var(--misa-accent-bg);color:var(--misa-accent-text);font-size:24px;font-weight:700}.upload{position:relative;overflow:hidden;padding:9px 12px;border-radius:var(--misa-radius-control);background:var(--misa-accent-bg);color:var(--misa-accent-text);font-size:12px;font-weight:700;cursor:pointer}.upload input{position:absolute;inset:0;opacity:0;cursor:pointer}.form-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}.form-grid label{display:grid;gap:6px;color:var(--misa-text-secondary);font-size:12px;font-weight:700}.form-grid input:disabled{background:var(--misa-surface-muted);color:var(--misa-text-secondary)}fieldset{display:flex;gap:16px;flex-wrap:wrap;border:1px solid var(--misa-border);border-radius:var(--misa-radius-control);margin:20px 0;padding:13px}legend{padding:0 6px;font-size:12px;font-weight:700;color:var(--misa-text-secondary)}.check{display:flex;align-items:center;gap:7px;font-size:12px;color:var(--misa-text-secondary)}@media(max-width:600px){.form-grid{grid-template-columns:1fr}}
  `],
})
export class ProfileComponent implements OnInit, OnDestroy {
  readonly access = inject(WorkspaceAccess);
  private readonly edits = watchEdits('your profile', () => this.profile && [
    this.profile.display_name,this.profile.contact_email,this.profile.contact_phone,this.profile.preferences,
  ], 'input:not([type=password]),select');
  private readonly cdr = inject(ChangeDetectorRef);
  private readonly api = inject(ApiService);
  usage?: {research_jobs: number; research_tokens: number | null; recommendation_tokens: number | null; instagram_status: string};
  profile: any;
  pictureUrl = '';
  error = '';
  notice = '';
  busy = false;
  loadingProfile = false;
  readonly categories = [
    { key: 'research_update', label: 'Research updates' },
    { key: 'approval_request', label: 'Approval requests' },
    { key: 'research_failure', label: 'Research failures' },
    { key: 'discovery_update', label: 'Discovery updates' },
    { key: 'reader_suggestion', label: 'Reader suggestions' },
    { key: 'integration_system_alert', label: 'Integration and system alerts' },
  ];

  ngOnInit(): void {
    this.api.request<NonNullable<typeof this.usage>>('GET', '/me/usage').pipe(finalize(() => this.cdr.markForCheck())).subscribe({
      next: usage => this.usage = usage,
      error: () => this.usage = undefined,
    });
    this.loadProfile();
  }

  loadProfile(): void {
    if (this.loadingProfile) return;
    this.error = '';
    this.loadingProfile = true;
    this.api.getMyProfile().pipe(finalize(() => {
      this.loadingProfile = false;
      this.cdr.markForCheck();
    })).subscribe({
      next: (profile) => {
        profile.preferences.notification_preferences ??= {};
        for (const { key } of this.categories) profile.preferences.notification_preferences[key] ??= true;
        this.edits.saved(); this.profile = profile;
        if (profile.profile_picture_url) this.loadPicture();
      },
      error: (error) => this.error = requestMessage(error, 'Could not load profile'),
    });
  }

  save(): void {
    this.busy = true;
    this.api.updateMyProfile({
      display_name: this.profile.display_name,
      contact_email: this.profile.contact_email || null,
      contact_phone: this.profile.contact_phone || null,
      preferences: this.profile.preferences,
    }).pipe(finalize(() => this.cdr.markForCheck())).subscribe({
      next: (profile) => { this.edits.saved(); this.profile = profile; this.busy = false; this.notice = 'Profile preferences saved'; this.error = ''; },
      error: (error) => { this.busy = false; this.error = requestMessage(error, 'Could not save profile'); },
    });
  }

  uploadPicture(event: Event): void {
    const file = (event.target as HTMLInputElement).files?.[0];
    if (!file) return;
    this.api.uploadMyProfilePicture(file).pipe(finalize(() => this.cdr.markForCheck())).subscribe({
      next: () => { this.profile.profile_picture_url = '/api/v1/me/profile/picture'; this.loadPicture(); this.notice = 'Profile picture uploaded'; },
      error: (error) => this.error = requestMessage(error, 'Could not upload profile picture'),
    });
  }

  private loadPicture(): void {
    this.api.getMyProfilePicture().pipe(finalize(() => this.cdr.markForCheck())).subscribe({
      next: (image) => {
        if (this.pictureUrl) URL.revokeObjectURL(this.pictureUrl);
        this.pictureUrl = URL.createObjectURL(image);
      },
      error: (error) => this.error = requestMessage(error, 'Could not load profile picture'),
    });
  }

  ngOnDestroy(): void {
    if (this.pictureUrl) URL.revokeObjectURL(this.pictureUrl);
  }
}
