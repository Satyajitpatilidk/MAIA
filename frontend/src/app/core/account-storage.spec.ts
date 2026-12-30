import { AccountStorage } from './account-storage';

describe('account storage boundaries', () => {
  const survey = 'misa.style.company.guide.v1';
  const pending = 'misa.brand.pending.guide';
  const request = 'misa-post-request/company';

  beforeEach(() => {
    sessionStorage.clear();
    localStorage.clear();
  });

  afterEach(() => {
    sessionStorage.clear();
    localStorage.clear();
  });

  it('drops unowned questionnaires, leaves legacy requests alone and waits for identity', () => {
    sessionStorage.setItem(survey, 'unowned');
    sessionStorage.setItem(pending, 'opaque');
    const store = new AccountStorage();
    expect(sessionStorage.getItem(survey)).toBeNull();
    const check = vi.fn(() => true);
    expect(store.recoverPending(pending, check)).toBeNull();
    expect(check).not.toHaveBeenCalled();
    expect(store.write(survey, 'new')).toBe(false);
    expect(store.write('misa_theme', 'dark', true)).toBe(false);
    expect(store.read(pending)).toBeNull();
    expect(sessionStorage.getItem(pending)).toBe('opaque');
    expect(sessionStorage.length).toBe(1);
    expect(localStorage.length).toBe(0);
  });

  it('isolates two accounts through expiry, explicit logout and re-login', () => {
    const store = new AccountStorage();
    store.identify('one');
    const settings = ['misa_theme','misa_light_style','misa_dark_style','misa.geo.size.rules','oi-sort-company'];
    for (const key of settings) store.write(key, 'one', true);
    for (const key of [survey, pending, request, 'maia.google.nextLaunch']) store.write(key, 'one');
    store.identify(null);
    expect(store.read(survey)).toBeNull();
    const next = new AccountStorage();
    next.identify('one');
    expect(next.read(survey)).toBe('one');
    const previousKey = next.key(survey);
    next.identify(null);
    next.identify('one/other');
    expect(sessionStorage.getItem(previousKey)).toBeNull();
    for (const key of settings) expect(next.read(key, true)).toBeNull();
    for (const key of [survey, pending, request, 'maia.google.nextLaunch']) expect(next.read(key)).toBeNull();
    next.write(survey, 'other');
    next.identify('one');
    expect(next.read(survey)).toBeNull();
    next.write(survey + '.second', 'two');
    next.signOut();
    next.identify('one');
    expect(next.read(survey)).toBeNull();
    expect(next.read(survey + '.second')).toBeNull();
    expect(next.read(pending)).toBe('one');
    expect(next.read(request)).toBe('one');
    for (const key of settings) expect(next.read(key, true)).toBe('one');
    next.identify('one/other');
    expect(next.read(survey)).toBeNull();
  });

  it('keeps the old ID until verified and copied successfully', () => {
    const store = new AccountStorage();
    sessionStorage.setItem(request, 'unconfirmed');
    store.identify('second');
    expect(store.recoverPending(request, () => false)).toBeNull();
    expect(sessionStorage.getItem(request)).toBe('unconfirmed');
    store.identify('first');
    vi.spyOn(store, 'write').mockReturnValueOnce(false);
    expect(store.recoverPending(request, () => true)).toBe('unconfirmed');
    expect(sessionStorage.getItem(request)).toBe('unconfirmed');
    expect(store.recoverPending(request, () => true)).toBe('unconfirmed');
    expect(store.read(request)).toBe('unconfirmed');
    expect(sessionStorage.getItem(request)).toBeNull();
  });
});
