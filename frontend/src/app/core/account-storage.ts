import { Injectable } from '@angular/core';

@Injectable({ providedIn: 'root' })
export class AccountStorage {
  private prefix = '';

  constructor() {
    // Legacy questionnaires have no trustworthy owner. Never attach them to a login.
    this.purge(key => key.startsWith('misa.style.'));
  }

  identify(userId: unknown) {
    const id = typeof userId === 'string' ? userId.trim() : '';
    const next = id ? 'misa.account/' + encodeURIComponent(id) + '/' : '';
    // Expiry leaves drafts recoverable until the next verified identity is known.
    if (next) this.clearQuestionnairesExcept(next);
    this.prefix = next;
  }

  get ready() { return !!this.prefix; }

  key(name: string) {
    return this.prefix ? this.prefix + name : '';
  }

  read(name: string, local = false) {
    if (!this.prefix) return null;
    try {
      return (local ? localStorage : sessionStorage).getItem(this.key(name));
    } catch { return null; }
  }

  write(name: string, value: string | null, local = false) {
    if (!this.prefix) return false;
    try {
      const store = local ? localStorage : sessionStorage;
      if (value === null) store.removeItem(this.key(name));
      else store.setItem(this.key(name), value);
      return true;
    } catch { return false; }
  }

  // Call only after an owner-checked company or brand lookup. Copy before removal.
  recoverPending(name: string, matches: (value: string) => boolean, legacyName = name) {
    if (!this.prefix) return null;
    const current = this.read(name);
    if (current !== null) return current;
    try {
      const old = sessionStorage.getItem(legacyName);
      if (old && matches(old)) {
        if (this.write(name, old)) sessionStorage.removeItem(legacyName);
        return old;
      }
    } catch { /* A blocked store cannot provide recovery. */ }
    return null;
  }

  signOut() {
    this.clearQuestionnairesExcept();
    this.identify(null);
  }

  private clearQuestionnairesExcept(owner?: string) {
    this.purge(key => /^misa\.account\/[^/]+\/misa\.style\./.test(key) &&
      (!owner || !key.startsWith(owner)));
  }

  private purge(matches: (key: string) => boolean) {
    try {
      for (let i = sessionStorage.length - 1; i >= 0; i--) {
        const key = sessionStorage.key(i);
        if (key && matches(key)) sessionStorage.removeItem(key);
      }
    } catch { /* Storage unavailable. */ }
  }
}
