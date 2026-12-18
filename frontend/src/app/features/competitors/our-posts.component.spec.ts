import { checkpoint, outcome } from './our-posts.component';

describe('Post performance', () => {
  const published_at = '2026-01-01T00:00:00Z';
  const post = {
    published_at,
    snapshots: ['2026-01-03', '2026-01-02', '2026-01-01'].map((observed_at) => ({
      scope: 'organic',
      observed_at,
    })),
  };
  it('does not use a later observation or mix paid results', () => {
    expect(checkpoint(post, 24, 'organic')).toEqual(post.snapshots[1]);
    expect(checkpoint(post, 48, 'paid')).toBeUndefined();
    expect(checkpoint(post, 168, '')).toBeUndefined();
    expect(checkpoint(post, 0, 'organic')).toEqual(post.snapshots[0]);
  });
  it('preserves zeros and excludes missing inputs', () => {
    expect(outcome({ reach: 0 }, 'reach')).toBe(0);
    expect(outcome({ reach: 0, saves: 4 }, 'save %')).toBeNull();
    expect(outcome({ reach: 10, saves: 0 }, 'save %')).toBe(0);
    expect(outcome({ impressions: 100, reactions: 1, comments: 2 }, 'interaction %')).toBeNull();
    expect(
      outcome({ impressions: 200, reactions: 2, comments: 2, shares: 2 }, 'interaction %'),
    ).toBe(3);
  });
});
