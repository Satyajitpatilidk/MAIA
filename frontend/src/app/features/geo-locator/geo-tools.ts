export function validIp(input: string): boolean {
  const value = input.trim();
  if (value.includes(':')) {
    if (!/^[0-9a-f:.]+$/i.test(value)) return false;
    try {
      return new URL('http://[' + value + ']/').hostname.startsWith('[');
    } catch {
      return false;
    }
  }
  return (
    /^(0|[1-9]\d{0,2})(\.(0|[1-9]\d{0,2})){3}$/.test(value) &&
    value.split('.').every((s) => Number(s) < 256)
  );
}

export function mapsUrl(row: any) {
  const { city, lat, lon } = row;
  return city && Number.isFinite(lat) && Number.isFinite(lon)
    ? 'https://www.google.com/maps/search/?api=1&query=' + encodeURIComponent(lat + ',' + lon)
    : '';
}

export function flag(code: string) {
  return /^[A-Z]{2}$/.test(code || '')
    ? String.fromCodePoint(...code.split('').map((c) => 127397 + c.charCodeAt(0)))
    : '';
}

export function sameNetwork(a: string, b: string) {
  function bits(prefix: string) {
    const [ip, len] = prefix.split('/');
    if (!validIp(ip) || !/^\d+$/.test(len)) return '';
    const v6 = ip.includes(':');
    let parts = ip.split('.');
    if (v6) {
      const [l, r] = new URL('http://[' + ip + ']/').hostname.slice(1, -1).split('::');
      const left = l ? l.split(':') : [],
        right = r ? r.split(':') : [];
      parts = [...left, ...Array(8 - left.length - right.length).fill('0'), ...right];
    }
    return (
      (v6 ? '6' : '4') +
      parts
        .map((x) =>
          parseInt(x, v6 ? 16 : 10)
            .toString(2)
            .padStart(v6 ? 16 : 8, '0'),
        )
        .join('')
        .slice(0, Number(len))
    );
  }
  const x = bits(a),
    y = bits(b);
  return !!x && !!y && (x.startsWith(y) || y.startsWith(x));
}
