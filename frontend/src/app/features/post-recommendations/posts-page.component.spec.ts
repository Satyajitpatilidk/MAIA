import { confirmation, useTestDialogs } from '../../shared/confirmation.testing';
import { TestBed } from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import { provideRouter, Router } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { of } from 'rxjs';
import { ApiService } from '../../core/api.service';
import { BrandStudioComponent } from '../competitors/brand-studio.component';
import { PostsPageComponent } from './posts-page.component';
import { routes } from '../../app.routes';

describe('Post Recommendations workspace', () => {
  useTestDialogs();
  const request = vi.fn((method: string, path: string, body?: any) => {
    if (path.endsWith('/posts')) return of({ sources: {}, runs: [], notes: [] });
    if (method === 'POST' && path.endsWith('/brand-profiles'))
      return of({ id: 'guide', version: 0 });
    return of([]);
  });
  beforeEach(() => {
    request.mockClear();
    TestBed.configureTestingModule({
      providers: [
        provideRouter(routes),
        {
          provide: ApiService,
          useValue: {
            listContexts: () =>
              of([
                { id: 'a', name: 'First Company' },
                { id: 'b', name: 'Second Company' },
              ]),
            request,
          },
        },
      ],
    });
  });
  it('opens a company link and isolates the next selection', async () => {
    const harness = await RouterTestingHarness.create();
    const page = await harness.navigateByUrl('/post-recommendations?company=b', PostsPageComponent);
    const studio = () =>
      harness.routeDebugElement!.query(By.directive(BrandStudioComponent))
        .componentInstance as BrandStudioComponent;
    await vi.waitFor(() => expect(studio().busy).toBe(false));
    harness.detectChanges();
    expect(harness.routeNativeElement!.textContent).toContain(
      'Second Company · Company Style Guide',
    );
    expect(harness.routeNativeElement!.textContent).not.toContain('New brand');
    expect(request.mock.calls.every(([method]) => method === 'GET')).toBe(true);
    studio().topic = 'private topic';
    page.change('a');
    await vi.waitFor(() =>
      expect(TestBed.inject(Router).url).toBe('/post-recommendations?company=a'),
    );
    harness.detectChanges();
    expect(studio().contextId).toBe('a');
    expect(studio().topic).toBe('');
  });
  it('keeps the edited guide on cancel and discards it only after confirmation', async () => {
    const harness = await RouterTestingHarness.create('/post-recommendations?company=a');
    const studio = () => harness.routeDebugElement!.query(By.directive(BrandStudioComponent))
      .componentInstance as BrandStudioComponent;
    await vi.waitFor(() => expect(studio().busy).toBe(false));
    studio().markdown = 'Unsaved edits';
    harness.detectChanges();
    const select = harness.routeNativeElement!.querySelector('select')!;
    const switchCompany = () => {
      select.value = 'b';
      select.dispatchEvent(new Event('change'));
      harness.detectChanges();
      const prompt = confirmation();
      expect(prompt.dialog.textContent).toContain('Discard unsaved company style guide edits and switch companies?');
      return prompt;
    };
    const first = switchCompany();
    first.cancel.click();
    await harness.fixture.whenStable();
    expect(select.value).toBe('a');
    expect(TestBed.inject(Router).url).toBe('/post-recommendations?company=a');
    expect(studio().markdown).toBe('Unsaved edits');
    const second = switchCompany();
    expect(second.dialog).not.toBe(first.dialog);
    second.confirm.click();
    await vi.waitFor(() => expect(studio().contextId).toBe('b'));
    expect(studio().markdown).toBe('');
    expect(select.value).toBe('b');
    expect(document.querySelector('misa-confirmation')).toBeNull();
    expect(request.mock.calls.every(([method]) => method === 'GET')).toBe(true);
  });

  it('uses the selected company name on first save', async () => {
    const harness = await RouterTestingHarness.create('/post-recommendations');
    const studio = harness.routeDebugElement!.query(By.directive(BrandStudioComponent))
      .componentInstance as BrandStudioComponent;
    await vi.waitFor(() => expect(studio.busy).toBe(false));
    studio.markdown = 'draft';
    studio.save();
    await vi.waitFor(() =>
      expect(request).toHaveBeenCalledWith('POST', '/companies/a/brand-profiles', {
        name: 'First Company',
      }),
    );
    expect(request).toHaveBeenCalledWith('POST', '/brand-profiles/guide/versions', {
      expected_version: 0,
      markdown: 'draft',
    });
  });
  it('does not send requests for an unavailable company', async () => {
    const harness = await RouterTestingHarness.create('/post-recommendations?company=other');
    expect(harness.routeNativeElement!.textContent).toContain('unavailable');
    expect(request).not.toHaveBeenCalled();
  });
});
