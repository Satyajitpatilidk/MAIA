import { clearExpiredSession } from './session-expiry';

describe('session expiry', () => {
  const url = 'http://localhost:8000/api/v1/me/profile';
  beforeEach(() => sessionStorage.setItem('misa_token', 'current-test-session'));
  afterEach(() => {
    sessionStorage.removeItem('misa_token');
    sessionStorage.removeItem('misa_session_ended');
  });
  it('clears the session once on an authenticated MISA 401', () => {
    expect(clearExpiredSession(url, 'Bearer current-test-session', 401)).toBe(true);
    expect(sessionStorage.getItem('misa_token')).toBeNull();
    expect(sessionStorage.getItem('misa_session_ended')).toBe('1');
    expect(clearExpiredSession(url, 'Bearer current-test-session', 401)).toBe(false);
  });
  it('keeps a different session and ignores a verification prompt or unrelated response', () => {
    expect(clearExpiredSession(url, 'Bearer prior-test-session', 401)).toBe(false);
    expect(clearExpiredSession(url, 'Bearer current-test-session', 403)).toBe(false);
    expect(clearExpiredSession(url, null, 401)).toBe(false);
    expect(clearExpiredSession('https://example.org', 'Bearer current-test-session', 401)).toBe(false);
    expect(sessionStorage.getItem('misa_token')).toBe('current-test-session');
  });
});
