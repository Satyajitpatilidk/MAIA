import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { of } from 'rxjs';
import { ApiService } from '../../core/api.service';
import { InstagramReviewComponent, InstagramReviewSnapshot } from './instagram-review.component';

describe('InstagramReviewComponent', () => {
  it('filters posts, keeps manual corrections, and sends only the selected citable IDs', async () => {
    const analyzeInstagramPosts = vi.fn().mockReturnValue(of({ id: 'analysis-1' }));
    await TestBed.configureTestingModule({
      imports: [InstagramReviewComponent],
      providers: [provideRouter([]), { provide: ApiService, useValue: { analyzeInstagramPosts } }],
    }).compileComponents();
    const navigate = vi.spyOn(TestBed.inject(Router), 'navigate').mockResolvedValue(true);
    const fixture = TestBed.createComponent(InstagramReviewComponent);
    const fixturePost: Omit<InstagramReviewSnapshot['posts'][number], 'id' | 'permalink' | 'post_type'> = {
      caption: 'A product update', media_type: 'IMAGE', timestamp: null,
      like_count: 0, comments_count: null, view_count: null, tags: [],
    };
    const snapshot: InstagramReviewSnapshot = {
      account_mode: 'competitor',
      profile: {
        id: 'profile-1', username: 'acme', name: null, biography: null, website: null, account_type: null,
        followers_count: 20, follows_count: 5, media_count: 200,
      },
      insights: {},
      post_types: { launch: 'Product launch', demo: 'Product demo', greetings: 'Greetings' },
      posts: [
        { ...fixturePost, id: 'post-1', permalink: 'https://www.instagram.com/p/one/', post_type: 'launch' },
        { ...fixturePost, id: 'post-2', permalink: null, post_type: 'demo' },
        { ...fixturePost, id: 'post-3', permalink: 'https://www.instagram.com/p/three/', post_type: 'greetings' },
      ],
    };
    fixture.componentRef.setInput('collectionId', 'collection-1');
    fixture.componentRef.setInput('iterationId', 'iteration-1');
    fixture.componentRef.setInput('snapshot', snapshot);
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain('Review Instagram posts for @acme');

    const component = fixture.componentInstance;
    component.overrides.set('post-1', 'demo');
    component.filter = 'demo';
    component.selectVisible();
    component.objective = 'Analyze only the selected product demos.';
    component.analyze();
    expect(analyzeInstagramPosts).toHaveBeenCalledWith('collection-1', {
      iteration_id: 'iteration-1',
      objective: 'Analyze only the selected product demos.',
      selected_posts: { 'post-1': 'demo' },
    });
    expect(navigate).toHaveBeenCalledWith(['/research', 'analysis-1']);
  });
});
