import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { PolicyComponent } from './policy.component';

describe('Permission editor', () => {
  function editor() {
    TestBed.configureTestingModule({ providers: [provideHttpClient()] });
    const component = TestBed.createComponent(PolicyComponent).componentInstance;
    const rule = (action: string, score: number, fallback?: string) => ({
      feature: 'company_context',
      action,
      score,
      fallback,
      impact: 'Impact',
      risk: score >= 9 ? 'Critical' : 'High',
      is_enabled: true,
    });
    const manage = rule('manage', 8);
    const remove = rule('offering.delete', 8, 'manage');
    const restore = rule('restore', 9);
    component.catalog = {
      catalog: { ADMIN: [manage, remove, restore] },
      defaults: { ADMIN: [manage, restore] },
      role_overrides: [],
      account_overrides: [],
      delegated: [],
    };
    return { component, manage, remove };
  }

  it('shows inherited actions and personal restrictions consistently', () => {
    const { component, manage, remove } = editor();
    expect(component.overview.allowed).toBe(3);
    component.catalog!.role_overrides.push({ ...remove, principal_role: 'ADMIN' });
    component.catalog!.account_overrides.push({ ...manage, user_id: 'one', is_enabled: false });
    component.uid = 'one';
    expect(component.overview.allowed).toBe(1);
    expect(component.overview.critical).toBe(1);
    component.catalog!.account_overrides.push({ ...remove, user_id: 'one' });
    expect(component.overview.allowed).toBe(2);
    component.search = 'offering delete';
    expect(component.overview.modules[0].rows.length).toBe(1);
  });

  it('excludes critical and delegated actions and blocks bulk edits while filtering', () => {
    const { component } = editor();
    component.uid = 'one';
    component.catalog!.delegated.push('company_context:manage');
    const review = vi.spyOn(component, 'review').mockImplementation(() => {});
    component.bulk(component.rows, true, true);
    expect(review.mock.calls[0][2]['changes']).toEqual([
      { feature: 'company_context', action: 'offering.delete', expected: null, enabled: true },
    ]);
    component.risk = 'Critical';
    component.bulk(component.rows, false);
    expect(review).toHaveBeenCalledTimes(1);
  });
  it('blocks child grants when their prerequisite is denied and preserves critical denials', () => {
    const { component, manage } = editor();
    component.catalog!.role_overrides.push({
      ...manage,
      principal_role: 'ADMIN',
      is_enabled: false,
    });
    component.catalog!.catalog['ADMIN'].push({
      ...manage,
      action: 'guide.delete',
      risk: 'Critical',
      score: 9,
      requires: 'manage',
      fallback: 'manage',
    });
    expect(component.rows.find((r) => r.rule.action === 'guide.delete')?.effective).toBe(false);
    const review = vi.spyOn(component, 'review').mockImplementation(() => {});
    component.bulk(component.rows, true, true);
    expect(review.mock.calls[0][2]['changes']).toContainEqual({
      feature: 'company_context',
      action: 'guide.delete',
      expected: null,
      enabled: false,
    });
  });
});
