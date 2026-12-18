/** Calendar dates in the viewer's timezone. Do not subtract 24h across DST. */
export function localDay(d: Date) {
  return [
    d.getFullYear(),
    String(d.getMonth() + 1).padStart(2, '0'),
    String(d.getDate()).padStart(2, '0'),
  ].join('-');
}

function validDay(s: string) {
  return /^[1-9]\d{3}-\d\d-\d\d$/.test(s) && localDay(new Date(s + 'T12:00:00')) === s;
}

export function discussionWindow(period: string, now: Date, from = '', to = '') {
  const today = localDay(now);
  const empty = {
    today,
    start: '',
    end: '',
    error: '',
    label: 'All time',
    hours: 0,
    native: true,
    inline: true,
  };
  if (period === 'all') return empty;
  const hours: Record<string, number> = { hour: 1, '6h': 6, '12h': 12, day: 24 };
  const n = hours[period];
  if (n)
    return {
      ...empty,
      hours: n,
      native: n === 1 || n === 24,
      inline: false,
      label: n === 1 ? 'Past hour' : 'Past ' + n + ' hours',
    };
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 12);
  if (period === 'week') start.setDate(start.getDate() - 6);
  else if (period === 'thisMonth') start.setDate(1);
  else if (period === 'month' || period === 'year') {
    const lastDay = start.getDate();
    start.setDate(1);
    start.setMonth(start.getMonth() - (period === 'month' ? 1 : 12));
    const maxDay = new Date(start.getFullYear(), start.getMonth() + 1, 0).getDate();
    start.setDate(Math.min(lastDay, maxDay) + 1);
  } else if (period !== 'custom') {
    return { ...empty, native: false, inline: false, error: 'Choose a supported time range.' };
  }
  const first = period === 'custom' ? from : localDay(start);
  const end = period === 'custom' ? to : today;
  const error =
    !validDay(first) || !validDay(end)
      ? 'Choose valid start and end dates.'
      : first > end
        ? 'Start date must be on or before the end date.'
        : end > today
          ? 'Choose dates up to today.'
          : '';
  return {
    ...empty,
    start: first,
    end,
    error,
    inline: !error,
    native: period !== 'custom' && period !== 'thisMonth',
    label: error ? '' : first === end ? first : first + ' – ' + end,
  };
}

/** Google estimates page dates. A date restriction is separate from result ordering. */
export function googleDateTerms(range: ReturnType<typeof discussionWindow>) {
  if (!range.inline || range.error) throw new Error('Unsupported Google date range');
  if (!range.start) return '';
  const previous = new Date(range.start + 'T12:00:00');
  previous.setDate(previous.getDate() - 1);
  // before: is an upper boundary. Include the selected end day, including today.
  const next = new Date(range.end + 'T12:00:00');
  next.setDate(next.getDate() + 1);
  return ' after:' + localDay(previous) + ' before:' + localDay(next);
}
