import { Injectable, signal } from '@angular/core';

// Include the permissions for data needed when each page opens.
const research = ['research:read', 'company_context:read', 'competitors:read'];
const pages: Record<string, string[]> = {
  '/company-contexts': ['company_context:read'],
  '/admin': [],
  '/chat': ['chat:read'],
  '/competitor-discovery': ['competitors:discover', 'company_context:read'],
  '/competitors': ['competitors:read', 'company_context:read'],
  '/research': research,
  '/agents': research,
  '/geo-locator': ['geo:read', 'company_context:read'],
  '/opportunity-intelligence': ['opportunities:read', 'company_context:read'],
  '/post-recommendations': ['company_context:read', 'brand_profiles:read'],
  '/reports': ['reports:read'],
  '/files': ['files:read'],
  '/notifications': ['notifications:read'],
};

@Injectable({ providedIn: 'root' })
export class WorkspaceAccess {
  private readonly actions = signal<Set<string> | null>(null);

  private role = '';
  private opportunities = false;

  get ready() { return this.actions() !== null; }

  update(keys?: string[], role = '', opportunities = false) {
    this.role = role;
    this.opportunities = opportunities;
    this.actions.set(keys ? new Set(keys) : null);
  }

  canOpen(path: string): boolean {
    const keys = this.actions();
    if (!keys) return false;
    if (path === '/profile') return true;
    if (path === '/admin') {
      return this.role === 'SUPER_ADMIN' || (this.role === 'ADMIN' &&
        ['users:read', 'monitoring:read', 'audit:read', 'security:read', 'security:activity']
          .some(action => keys.has('admin.' + action)));
    }
    if (path === '/opportunity-intelligence' && !this.opportunities) return false;
    return pages[path]?.every(key => keys.has(key)) ?? false;
  }

  landing(preferred?: string): string | undefined {
    if (preferred && this.canOpen(preferred)) return preferred;
    return Object.keys(pages).find(path => this.canOpen(path));
  }

  // The API authorizes every request, including while the profile is loading.
  denied(key: string) {
    const keys = this.actions();
    return !!keys && !keys.has(key);
  }
}
