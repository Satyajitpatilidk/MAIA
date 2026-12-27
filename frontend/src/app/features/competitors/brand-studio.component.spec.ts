import { AccountStorage } from '../../core/account-storage';
import { TestBed } from '@angular/core/testing';
import { of, throwError } from 'rxjs';
import { ApiService } from '../../core/api.service';
import { BrandStudioComponent } from './brand-studio.component';

describe('Brand recommendations', () => {
  for (const approved of [false, true]) {
    it(
      approved
        ? 'sends only the approved version and chosen platform'
        : 'keeps draft generation unavailable',
      async () => {
        const p = {
          id: 'brand',
          version: 1,
          name: 'Brand',
          approved: approved ? 'v' : null,
          versions: [{ id: 'v', version_number: 1, status: approved ? 'approved' : 'draft' }],
        };
        const request = vi.fn((method: string, path: string, body?: any) =>
          of(
            path.endsWith('/brand-profiles')
              ? [p]
              : path.endsWith('/brand')
                ? p
                : path.endsWith('/v')
                  ? { ...p.versions[0], markdown: '<script>unsafe</script>' }
                  : [],
          ),
        );
        TestBed.configureTestingModule({
          imports: [BrandStudioComponent],
          providers: [{ provide: ApiService, useValue: { request } }],
        });
        TestBed.inject(AccountStorage).identify('qa-user');
        const f = TestBed.createComponent(BrandStudioComponent);
        f.componentRef.setInput('contextId', 'company');
        f.detectChanges();
        await vi.waitFor(() => expect(f.componentInstance.busy).toBe(false));
        f.detectChanges();
        const buttons = () =>
          Array.from<HTMLButtonElement>(f.nativeElement.querySelectorAll('button'));
        expect(f.nativeElement.querySelector('script')).toBeNull();
        if (!approved) {
          expect(buttons().some((b) => b.textContent.includes('Generate LinkedIn'))).toBe(false);
          expect(buttons().some((b) => b.textContent.includes('Approve reviewed'))).toBe(true);
          buttons()
            .find((b) => b.textContent.trim() === 'Generate ideas')!
            .click();
          f.detectChanges();
          expect(f.nativeElement.querySelector('.platforms')).toBeNull();
          expect(f.nativeElement.textContent).toContain('Review style guide');
          buttons()
            .find((b) => b.textContent.trim() === 'Review style guide')!
            .click();
          f.detectChanges();
          expect(f.nativeElement.querySelector('.editor')).toBeTruthy();
          return;
        }
        expect(
          f.nativeElement.querySelector('.platforms [aria-pressed=true]').textContent,
        ).toContain('LinkedIn');
        buttons()
          .find((b) => b.textContent.includes('Instagram ·'))!
          .click();
        f.detectChanges();
        expect(
          f.nativeElement.querySelector('.platforms [aria-pressed=true]').textContent,
        ).toContain('Instagram');
        expect(f.nativeElement.querySelector('textarea').placeholder).toContain(
          'Behind the scenes',
        );
        const generate = vi.spyOn(f.componentInstance, 'generate');
        buttons()
          .find((b) => b.textContent.includes('Generate Instagram'))!
          .click();
        // Angular stability alone does not wait for the Web Crypto digest before the POST.
        expect(generate).toHaveBeenCalledTimes(1);
        await generate.mock.results[0].value;
        await f.whenStable();
        expect(request.mock.calls.filter(([method]) => method === 'POST')).toHaveLength(1);
        expect(request).toHaveBeenCalledWith(
          'POST',
          '/brand-profiles/brand/idea-sets',
          expect.objectContaining({
            platform: 'instagram',
            count: 1,
            stage: 'concept',
            format: 'static',
            objective: 'Brand awareness',
            profile_version_id: 'v',
            supporting_source_ids: [],
          }),
        );
      },
    );
  }

  it('switches compatible formats, validates a custom goal and reuses a timed-out request', async () => {
    const request = vi.fn().mockReturnValue(of([]));
    TestBed.configureTestingModule({
      imports: [BrandStudioComponent],
      providers: [{ provide: ApiService, useValue: { request } }],
    });
    TestBed.inject(AccountStorage).identify('qa-user');
    const f = TestBed.createComponent(BrandStudioComponent);
    const studio = f.componentInstance;
    studio.profile = {
      id: 'recoverable',
      approved: 'v',
      versions: [{ id: 'v', version_number: 1 }],
    };
    studio.platformChanged('instagram');
    studio.format = 'reel';
    studio.platformChanged('linkedin');
    expect(studio.format).toBe('static');
    studio.format = 'video';
    studio.stage = 'draft';
    studio.objective = 'Custom';
    await studio.generate();
    expect(request).not.toHaveBeenCalled();
    studio.customObjective = 'Start a discussion';
    request.mockReturnValueOnce(throwError(() => ({ status: 0 })));
    await studio.generate();
    const initial = request.mock.calls[0][2];
    await studio.generate();
    expect(request.mock.calls[1][2]).toEqual(initial);
    expect(initial).toMatchObject({
      objective: 'Start a discussion',
      format: 'video',
      stage: 'draft',
      count: 1,
    });
  });
  it('recovers each timed-out brief across sign-out without handing its ID to another account', async () => {
    const request = vi.fn().mockReturnValue(throwError(() => ({ status: 0 })));
    TestBed.configureTestingModule({
      imports: [BrandStudioComponent],
      providers: [{ provide: ApiService, useValue: { request } }],
    });
    const storage = TestBed.inject(AccountStorage);
    const submit = async (topic: string) => {
      const fixture = TestBed.createComponent(BrandStudioComponent);
      const studio = fixture.componentInstance;
      studio.profile = { id: 'separate', approved: 'v' };
      studio.topic = topic;
      await studio.generate();
      fixture.destroy();
      return request.mock.calls.at(-1)?.[2]?.request_id;
    };
    const old = 'misa.brand.pending.separate';
    try {
      await submit('first');
      expect(request).not.toHaveBeenCalled();
      storage.identify('A');
      const first = await submit('first');
      expect(first).toBeTruthy();
      const scoped = Object.keys(sessionStorage).find(k => k.startsWith(storage.key(old + '/')))!;
      expect(scoped).toBeTruthy();
      // Simulate an interrupted generation saved by the previous release.
      sessionStorage.setItem(old, sessionStorage.getItem(scoped)!);
      sessionStorage.removeItem(scoped);
      const second = await submit('second');
      expect(second).not.toEqual(first);
      expect(sessionStorage.getItem(old)).toContain(first);
      expect(await submit('first')).toEqual(first);
      expect(sessionStorage.getItem(old)).toBeNull();
      storage.signOut();
      storage.identify('B');
      expect(await submit('first')).not.toEqual(first);
      storage.signOut();
      storage.identify('A');
      expect(await submit('first')).toEqual(first);
      expect(await submit('second')).toEqual(second);
    } finally {
      for (const key of Object.keys(sessionStorage)) {
        if (key.includes(old)) sessionStorage.removeItem(key);
      }
    }
  });

  it('keeps concept actions separate from approval and targets the selected slide', async () => {
    const request = vi.fn().mockReturnValue(of([]));
    TestBed.configureTestingModule({
      imports: [BrandStudioComponent],
      providers: [{ provide: ApiService, useValue: { request } }],
    });
    TestBed.inject(AccountStorage).identify('qa-user');
    const f = TestBed.createComponent(BrandStudioComponent);
    const studio = f.componentInstance;
    studio.profile = { id: 'brand', approved: 'v', versions: [{ id: 'v', version_number: 1 }] };
    studio.tab = 'Saved ideas';
    const item = {
      format: 'carousel',
      id: 'idea1',
      title: 'A creative angle',
      outline: 'Draw a comparison',
      review: [] as never[],
      quality: { score: 81, dimensions: [] as never[], improvement: 'Be specific' },
    };
    const run = {
      idea_set_id: 's',
      platform: 'instagram',
      topic: 'Team planning',
      profile_version_id: 'v',
      brief: { stage: 'concept', objective: 'Engagement', sources: ['proof'] },
      ideas: [item],
    };
    studio.sets = [run];
    f.detectChanges();
    expect(f.nativeElement.textContent).toContain('81/100');
    expect(f.nativeElement.textContent).not.toContain('Approve & copy');
    expect(f.nativeElement.textContent).not.toContain('Export JSON');
    await studio.revise(run, item, 'expand');
    expect(request.mock.calls[0][2]).toMatchObject({
      parent_id: 'idea1',
      action: 'expand',
      stage: 'draft',
      format: 'carousel',
      count: 1,
      supporting_source_ids: ['proof'],
    });
    run.brief.stage = 'draft';
    await studio.revise(run, item, 'section', 'beat', 2);
    expect(request.mock.calls[2][2]).toMatchObject({
      parent_id: 'idea1',
      action: 'section',
      section: 'beat',
      beat: 2,
    });
  });
});
