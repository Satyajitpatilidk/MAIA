import { describe, expect, it } from 'vitest';
import { accessDenied, requestMessage } from './request-message';

describe('requestMessage', () => {
  it('keeps diagnostics out of error and validation messages', () => {
    const secret = 'Traceback: <script>private</script>';
    for (const cause of [
      new Error(secret), { status: 500, error: { detail: secret } },
      { status: 422, error: { detail: [{ loc: ['body', 'name'], msg: secret }] } },
      { status: 400, error: { detail: { message: secret } } },
    ]) expect(requestMessage(cause)).not.toContain('private');
  });

  it('preserves useful field hints', () => {
    expect(requestMessage({ status: 422, error: { detail: [
      { loc: ['body', 'title'], msg: 'Field required' },
    ] } })).toBe('title: Field required');
  });

  it('distinguishes authorization, reauthentication, expired sessions and connectivity', () => {
    expect(requestMessage({ status: 403 })).toBe(accessDenied);
    expect(requestMessage({ status: 403, error: { detail: { code: 'reauth_required' } } })).toContain('identity');
    expect(requestMessage({ status: 401 })).toContain('sign in');
    expect(requestMessage({ status: 0 })).toContain('connection');
  });
});

