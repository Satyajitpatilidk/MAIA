import { AccountStorage } from '../../core/account-storage';
import { Injectable, InjectionToken, OnDestroy, inject, signal } from '@angular/core';

export const GOOGLE_COOLDOWN_MS = new InjectionToken<number>('Google search interval', {
  providedIn: 'root',
  factory: () => 15_000,
});
const DEADLINE_KEY = 'maia.google.nextLaunch';

export function googleSearchKey(
  company: string,
  engine: string,
  community: string,
  phrase: string,
  start: string,
  end: string,
) {
  return JSON.stringify([company, engine, community.toLowerCase(), phrase.trim(), start, end]);
}

/** Limits explicit widget launches only. It never sends a search or inspects the iframe. */
@Injectable()
export class GoogleCooldown implements OnDestroy {
  private readonly duration = inject(GOOGLE_COOLDOWN_MS);
  private storage = inject(AccountStorage);
  private deadline = 0;
  private timer?: ReturnType<typeof setTimeout>;
  private readonly remaining = signal(0);
  readonly seconds = this.remaining.asReadonly();

  constructor() {
    try {
      const stored = Number(this.storage.read(DEADLINE_KEY));
      if (Number.isFinite(stored) && stored > Date.now()) {
        this.deadline = Math.min(stored, Date.now() + this.duration);
      }
    } catch {
      /* Storage may be blocked in private browsing. */
    }
    this.sync();
  }

  begin(): boolean {
    const now = Date.now();
    if (now < this.deadline) return false;
    this.deadline = now + this.duration;
    try {
      this.storage.write(DEADLINE_KEY, String(this.deadline));
    } catch {
      /* The in-memory deadline still applies. */
    }
    this.sync();
    return true;
  }

  sync() {
    clearTimeout(this.timer);
    const left = Math.max(0, this.deadline - Date.now());
    this.remaining.set(Math.ceil(left / 1000));
    if (left > 0) {
      this.timer = setTimeout(() => this.sync(), ((left - 1) % 1000) + 1);
    } else if (this.deadline) {
      this.deadline = 0;
      try {
        this.storage.write(DEADLINE_KEY, null);
      } catch {
        /* Storage disabled. */
      }
    }
  }

  ngOnDestroy() {
    clearTimeout(this.timer);
  }
}
