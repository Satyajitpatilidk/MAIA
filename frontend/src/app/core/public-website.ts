export function normalizeWebsiteUrl(value: string): string {
  const cleaned = value.trim();
  if (!cleaned) return '';
  if (/^https?:\/\//i.test(cleaned)) return cleaned;
  return `https://${cleaned.replace(/^\/+/, '')}`;
}

export function isPublicWebsiteUrl(value: string): boolean {
  try {
    const url = new URL(normalizeWebsiteUrl(value));
    const hostname = url.hostname.toLowerCase();
    return ['http:', 'https:'].includes(url.protocol)
      && hostname.includes('.')
      && !hostname.includes(':')
      && !/^\d{1,3}(\.\d{1,3}){3}$/.test(hostname)
      && !/\.(localhost|local|test|invalid)$/.test(hostname)
      && !url.username
      && !url.password;
  } catch {
    return false;
  }
}
