import { TestBed } from '@angular/core/testing';
import { provideRouter, Routes } from '@angular/router';
import { of, Subject } from 'rxjs';

import { ApiService } from '../../core/api.service';
import { ChatComponent } from './chat.component';

describe('ChatComponent', () => {
  const routes: Routes = [
    { path: 'chat/:id', component: ChatComponent },
    { path: 'chat', component: ChatComponent },
  ];
  const api = {
    getChatProviderStatus: () => of({
      configured: true,
      provider_name: 'deterministic_fake',
      model_name: 'deterministic-v1',
      is_simulated: true,
      notice: 'Mock only',
    }),
    getChatContexts: () => of([{ id: 'context-1', name: 'Acme' }]),
    listChatConversations: () => of([{
      id: 'conversation-1',
      title: 'Market overview',
      updated_at: '2025-01-01T00:00:00Z',
      company_context_id: 'context-1',
    }]),
    getChatMessages: () => of([{
      id: 'message-1',
      role: 'ASSISTANT',
      content: 'Saved response',
      status: 'COMPLETED',
      citations: [],
    }]),
    createChatConversation: () => of({ id: 'new-conversation', title: 'New conversation' }),
    renameChatConversation: () => of({ id: 'conversation-1', title: 'Renamed' }),
  };

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ChatComponent],
      providers: [
        provideRouter(routes),
        { provide: ApiService, useValue: api },
      ],
    }).compileComponents();
  });

  it('keeps the conversation panel out of loading and denied states', () => {
    const pending = new Subject<never[]>();
    TestBed.overrideProvider(ApiService, {
      useValue: { ...api, listChatConversations: () => pending },
    });
    const fixture = TestBed.createComponent(ChatComponent);
    const root = fixture.nativeElement as HTMLElement;
    fixture.detectChanges();
    expect(root.querySelector('misa-request-state [role=status]')).toBeTruthy();
    expect(root.querySelector('.conversation-panel')).toBeNull();
    pending.error({ status: 403 });
    fixture.detectChanges();
    expect(root.querySelector('[role=alert]')?.textContent).toContain('Access denied');
    expect(root.querySelector('[role=alert] button')).toBeNull();
    expect(root.querySelector('.conversation-panel')).toBeNull();
  });

  it('allows only one pending creation and lets the user retry after an error', () => {
    const original = api.createChatConversation;
    const pending = new Subject<{ id: string; title: string }>();
    let calls = 0;
    api.createChatConversation = () => {
      calls++;
      return pending.asObservable();
    };
    try {
      const chat = TestBed.createComponent(ChatComponent).componentInstance;
      chat.createConversation();
      chat.createConversation();
      expect(calls).toBe(1);
      expect(chat.creating).toBe(true);
      pending.error(new Error('Offline'));
      expect(chat.creating).toBe(false);
      chat.createConversation();
      expect(calls).toBe(2);
    } finally {
      api.createChatConversation = original;
    }
  });

  it('loads mock-provider status, owned conversation history, and persisted messages', async () => {
    const fixture = TestBed.createComponent(ChatComponent);
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();

    const element = fixture.nativeElement as HTMLElement;
    expect(element.textContent).toContain('Deterministic mock provider');
    expect(element.textContent).toContain('Market overview');
    expect(element.textContent).toContain('Saved response');
    expect(element.querySelector('textarea#chat-message-input')).toBeTruthy();
  });

  it('clearly shows when no provider adapter is configured', async () => {
    const originalStatus = api.getChatProviderStatus;
    api.getChatProviderStatus = () => of({
      configured: false,
      provider_name: 'deterministic_fake',
      model_name: 'deterministic-v1',
      is_simulated: false,
      notice: 'No production chat provider adapter is configured.',
    });
    const fixture = TestBed.createComponent(ChatComponent);
    try {
      fixture.detectChanges();
      await fixture.whenStable();
      fixture.detectChanges();
      expect((fixture.nativeElement as HTMLElement).textContent).toContain(
        'Chat is unavailable until a provider adapter is configured.',
      );
    } finally {
      fixture.destroy();
      api.getChatProviderStatus = originalStatus;
    }
  });
});
