import { TestBed } from '@angular/core/testing';
import { ApiService } from '../../core/api.service';
import { SecurityComponent } from './security.component';

describe('Account table and mobile cards', () => {
  const basic = ['Account', 'Role', 'Access'];
  const full = [...basic, 'Password', 'Last login', 'Sessions', 'Details'];

  for (const { role, access, labels } of [
    { role: 'ADMIN', access: [], labels: basic },
    { role: 'ADMIN', access: ['admin.users:read'], labels: [...basic, 'Password', 'Details'] },
    { role: 'ADMIN', access: ['admin.users:read', 'admin.security:read'], labels: full },
    { role: 'SUPER_ADMIN', access: [], labels: full },
  ]) {
    it(`keeps the ${labels.length} permitted fields aligned for ${role}`, () => {
      TestBed.configureTestingModule({
        imports: [SecurityComponent],
        providers: [{ provide: ApiService, useValue: {} }],
      });
      const fixture = TestBed.createComponent(SecurityComponent);
      const view = fixture.componentInstance;
      view.role = role;
      view.access = access;
      view.result = {
        items: [{ id: '1', username: 'Demo', login_id: 'demo', user_role: 'USER', sessions: 2 }],
        counts: { Established: 1 },
        page: 1,
        total: 1,
      };
      fixture.detectChanges();
      const table: HTMLTableElement = fixture.nativeElement.querySelector('table.misa-card-table');
      expect(Array.from(table.tHead!.rows[0].cells, cell => cell.textContent.trim())).toEqual(labels);
      expect(Array.from(table.tBodies[0].rows[0].cells, cell => cell.dataset['label'])).toEqual(labels);
      const buttons = table.querySelectorAll('button[aria-label="Review demo"]');
      expect(buttons.length).toBe(labels.includes('Details') ? 1 : 0);
    });
  }
});
