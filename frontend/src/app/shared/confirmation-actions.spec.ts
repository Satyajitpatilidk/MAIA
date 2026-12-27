import { AccountStorage } from '../core/account-storage';
import { Type } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter } from '@angular/router';
import { NEVER, of } from 'rxjs';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiService } from '../core/api.service';
import { SecurityComponent } from '../features/admin/security.component';
import { BrandStudioComponent } from '../features/competitors/brand-studio.component';
import { OurPostsComponent } from '../features/competitors/our-posts.component';
import { GeoComponent } from '../features/geo-locator/geo.component';
import { ResearchComponent } from '../features/research/research.component';
import { confirmation, useTestDialogs } from './confirmation.testing';

describe('Confirmation targets', () => {
  useTestDialogs();
  const api = {
    request: vi.fn().mockReturnValue(NEVER),
    reviewResearchFinding: vi.fn().mockReturnValue(NEVER),
    applyBulkFindingReview: vi.fn().mockReturnValue(NEVER),
  };

  beforeEach(() => {
    vi.clearAllMocks();
    TestBed.configureTestingModule({
      providers: [provideRouter([]), { provide: ApiService, useValue: api }],
    });
  });

  function owner<T>(type: Type<T>) {
    const fixture = TestBed.createComponent(type);
    // Exercise the real action and shared dialog without starting unrelated page loads.
    fixture.changeDetectorRef.detach();
    return fixture.componentInstance;
  }

  it('keeps unsaved credentials on cancel and closes only the same issuance', async () => {
    const component = owner(SecurityComponent);
    component.mode = 'personal';
    component.panel = 'issued';
    component.issued = { id: 'old' };
    const first = component.close();
    confirmation().cancel.click();
    await first;
    expect(component.issued.id).toBe('old');
    const second = component.close();
    component.issued = { id: 'new' };
    confirmation().confirm.click();
    await second;
    expect(component.issued.id).toBe('new');
    const third = component.close();
    confirmation().confirm.click();
    await third;
    expect(component.issued).toBeNull();
  });

  it('does not submit a bulk preview after the selection changes', async () => {
    const component = owner(ResearchComponent);
    Object.assign(component, { job: { id: 'j' }, bulkPreview: {
      decision: 'ACCEPTED', count: 1, finding_ids: ['a'], confirmation_token: 'dummy',
    } });
    component.selectedFindingIds.add('a');
    const action = component.applyBulkReview();
    expect(confirmation().dialog.textContent).toContain('Confirm ACCEPTED for 1 findings?');
    component.selectedFindingIds.add('b');
    confirmation().confirm.click();
    await action;
    expect(api.applyBulkFindingReview).not.toHaveBeenCalled();
  });

  it('requires a confirmation to reverse an accepted finding', async () => {
    const component = owner(ResearchComponent);
    Object.assign(component, { job: { id: 'j' }, findingPage: {
      items: [{ id: 'f', review_status: 'ACCEPTED' }],
    } });
    const action = component.applyFindingReview('f', 'REJECTED');
    expect(api.reviewResearchFinding).not.toHaveBeenCalled();
    confirmation().confirm.click();
    await action;
    expect(api.reviewResearchFinding).toHaveBeenCalledExactlyOnceWith('j', 'f', 'REJECTED');
  });

  it('does not delete a replacement correction', async () => {
    const component = owner(GeoComponent);
    component.rules = [{ id: 'r', city: 'Old city' }];
    const action = component.removeRule('r');
    component.rules[0].city = 'Updated city';
    confirmation().confirm.click();
    await action;
    expect(api.request).not.toHaveBeenCalled();
  });

  it('does not reverse an import after switching company', async () => {
    const component = owner(OurPostsComponent);
    component.company = 'one';
    component.batches = [{ batch: 'batch' }];
    const action = component.reverse('batch');
    component.company = 'two';
    confirmation().confirm.click();
    await action;
    expect(api.request).not.toHaveBeenCalled();
  });

  it.each(['delete', 'archive'])('keeps the %s prompt tied to its guide version', async action => {
    const component = owner(BrandStudioComponent);
    component.profile = { id: 'guide', version: 1 };
    const pending = component.manage(action);
    expect(confirmation().dialog.textContent).toContain(action === 'delete'
      ? 'Permanently delete this unused guide and its draft files?'
      : 'Archive this guide? Its history will remain available.');
    component.profile.version++;
    confirmation().confirm.click();
    await pending;
    expect(api.request).not.toHaveBeenCalled();
  });

  it('preserves Markdown on both discard cancellations', async () => {
    const component = owner(BrandStudioComponent);
    component.markdown = 'unsaved';
    const first = component.startGuide();
    confirmation().cancel.click();
    await first;
    expect(component.manageMode).toBe('');
    const next = component.choose('other');
    confirmation().cancel.click();
    await next;
    expect(component.markdown).toBe('unsaved');
    expect(api.request).not.toHaveBeenCalled();
  });

  it.each([true, false])('resumes saved answers only when approved (%s)', async resume => {
    const component = owner(BrandStudioComponent);
    component.contextId = 'dummy';
    const survey = document.createElement('dialog');
    const show = vi.spyOn(survey, 'showModal').mockImplementation(() => {});
    api.request.mockReturnValueOnce(of({ name: 'Fresh' }));
    TestBed.inject(AccountStorage).identify('qa-user');
    const key = component.surveyKey;
    expect(key).toMatch(/^misa\.account\/qa-user\/misa\.style\./);
    sessionStorage.setItem(key, JSON.stringify({ name: 'Saved' }));
    try {
      component.research(survey);
      await vi.waitFor(() => expect(confirmation().dialog.textContent).toContain('Resume the questionnaire'));
      (resume ? confirmation().confirm : confirmation().cancel).click();
      await vi.waitFor(() => expect(show).toHaveBeenCalledTimes(1));
      expect(component.form.name).toBe(resume ? 'Saved' : 'Fresh');
      expect(sessionStorage.getItem(key)).toContain('Saved');
    } finally {
      sessionStorage.removeItem(key);
    }
  });
});
