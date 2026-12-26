export const accessDenied = 'You do not have permission to do this. Ask an administrator for access.';

// Only reviewed, user-facing messages can cross the HTTP error boundary.
// Keep the original response intact for conflict, session and reauthentication logic.
const knownMessages = new Set([
  'Invalid login ID or password', 'Incorrect password.', 'Invalid growth profile',
  'Competitor already exists', 'Permission withdrawn', 'Quota reached',
  'Unavailable', 'Temporarily offline', 'Screenshot storage unavailable',
  'Account service is unavailable', 'Already exists', 'Too short', 'Field required',
  'Input should be a valid UUID', 'Input should be a valid integer',
  'Input should be a valid number', 'Input should be a valid email address',
  'Choose a file first.', 'File exceeds the upload limit.',
  'Enter one IPv4 or IPv6 address without a port or network prefix.',
  'Enter at least one address.', 'Choose a valid date range.',
  'Review the updated company context and acknowledge it before saving.',
]);

interface Issue {
  loc?: unknown;
  msg?: unknown;
  message?: unknown;
  code?: unknown;
}

function known(value: unknown): string | undefined {
  if (typeof value !== 'string') return undefined;
  if (knownMessages.has(value)) return value;
  if (/^String should have at (least|most) \d{1,6} characters?$/.test(value)) return value;
  return undefined;
}

function validation(issue: Issue): string {
  const message = known(issue?.msg ?? issue?.message) ?? 'Check this value.';
  const field = Array.isArray(issue?.loc)
    ? issue.loc.filter(part => part !== 'body' && /^(?:[a-z][a-z0-9_]{0,39}|\d{1,6})$/i.test(String(part))).join('.')
    : '';
  return field ? field + ': ' + message : message;
}

export function requestMessage(cause: unknown, fallback = 'Something went wrong. Please try again.'): string {
  const failure = cause as { status?: number; error?: { detail?: unknown } } | null;
  const status = failure?.status;
  const detail = failure?.error?.detail;
  const issue = detail as Issue | undefined;
  if (issue?.code === 'reauth_required') return 'Confirm your identity to continue.';
  if (status === 0) return 'Could not connect. Check your connection and try again.';
  if (status === 403 && detail !== 'Incorrect password.') return accessDenied;
  if (status === 401 && detail !== 'Invalid login ID or password') return 'Please sign in again to continue.';
  const message = known(detail) ?? known(issue?.message) ?? known(issue?.msg);
  if (message) return message;
  if (cause instanceof Error && status == null) return known(cause.message) ?? fallback;
  if (Array.isArray(detail) && detail.length && (status === 422 || status === 400 || status == null)) {
    return detail.slice(0, 8).map(validation).join('; ');
  }
  switch (status) {
    case 400: case 422: return 'Check the values you entered and try again.';
    case 404: return 'This item is no longer available.';
    case 409: return 'The current data has changed. Refresh and review it before trying again.';
    case 413: return 'This file is too large. Choose a smaller file.';
    case 429: return 'The request limit was reached. Wait a moment before trying again.';
    default: return fallback;
  }
}
