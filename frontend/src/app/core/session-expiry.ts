import { Unsaved } from '../core/unsaved';
import { HttpInterceptorFn, HttpErrorResponse } from '@angular/common/http';
import { AccountStorage } from './account-storage';
import { inject } from '@angular/core';
import { tap } from 'rxjs';

export function clearExpiredSession(url: string, bearer: string | null, status: number): boolean {
  const api = (globalThis as any).__MISA_API_URL__ || 'http://localhost:8000/api/v1';
  const token = sessionStorage.getItem('misa_token');
  // A delayed 401 from an older request must never sign out a replacement session.
  if (status !== 401 || !token || bearer !== 'Bearer ' + token || !url.startsWith(api + '/')) {
    return false;
  }
  sessionStorage.removeItem('misa_token');
  sessionStorage.setItem('misa_session_ended', '1');
  return true;
}

export const sessionExpiry: HttpInterceptorFn = (request, next) => {
  const storage = inject(AccountStorage);
  const unsaved = inject(Unsaved);
  return next(request).pipe(
    tap({
      error: (error: HttpErrorResponse) => {
        if (clearExpiredSession(request.url, request.headers.get('Authorization'), error.status)) {
          unsaved.endSession();
          storage.identify(null);
          // Drop all authenticated component state, including any open private record.
          location.reload();
        }
      },
    }),
  );
};
