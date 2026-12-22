import { TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { provideHttpClientTesting, HttpTestingController } from '@angular/common/http/testing';
import { KeysComponent } from './keys.component';

describe('API key selection', () => {
  const url = 'http://localhost:8000/api/v1/admin/keys';
  const data = {
    ready: true,
    accounts: [] as string[],
    entries: [
      {
        key: 'gemini',
        source: 'environment',
        identifier: 'abcd',
        variable: 'GEMINI_API_KEY',
        status: 'unverified',
        revision: 2,
        feature: 'Chat',
        environment: true,
      },
    ],
  };
  function setup() {
    TestBed.configureTestingModule({
      imports: [KeysComponent],
      providers: [provideHttpClient(), provideHttpClientTesting()],
    });
    const fixture = TestBed.createComponent(KeysComponent);
    fixture.detectChanges();
    const http = TestBed.inject(HttpTestingController);
    http.expectOne(url).flush(data);
    fixture.detectChanges();
    const panel = fixture.nativeElement.querySelector('dialog');
    panel.showModal = () => panel.setAttribute('open', '');
    panel.close = () => panel.removeAttribute('open');
    return { fixture, http, view: fixture.componentInstance };
  }

  it('stages once without activating or retaining the input', () => {
    const { fixture, http, view } = setup();
    view.begin(view.data!.entries[0], 'prepare');
    view.secret = 'sample-input';
    view.submit();
    view.submit();
    const request = http.expectOne(url + '/gemini');
    expect(request.request.body.action).toBe('prepare');
    expect(request.request.body.revision).toBe(2);
    request.flush({ outcome: 'tested' });
    http.expectOne(url).flush(data);
    fixture.detectChanges();
    expect(view.secret).toBe('');
    expect(fixture.nativeElement.textContent).toContain('Replacement verified');
    http.verify();
  });

  it('keeps the selection on failed reauthentication and clears secrets on close', () => {
    const { http, view } = setup();
    view.begin(view.data!.entries[0], 'prepare');
    view.secret = 'sample-input';
    view.submit();
    http
      .expectOne(url + '/gemini')
      .flush({ detail: { code: 'reauth_required' } }, { status: 403, statusText: 'Forbidden' });
    expect(view.reauth).toBe(true);
    view.close();
    expect(view.secret).toBe('');
    expect(view.selected).toBeUndefined();
    http.verify();
  });
});
