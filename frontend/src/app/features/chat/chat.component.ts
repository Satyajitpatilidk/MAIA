import { editor } from '../../core/unsaved';
import { RequestStateComponent } from '../../shared/request-state.component';
import { requestMessage } from '../../core/request-message';
import { inject as injectAccess } from '@angular/core';
import { WorkspaceAccess } from '../../core/workspace-access';
import { ChangeDetectorRef, Component, OnDestroy, OnInit, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';
import { firstValueFrom, forkJoin, Subscription } from 'rxjs';

import { ApiService, ChatSseEvent } from '../../core/api.service';

interface ChatCitation {
  id: string;
  title: string;
  source_type: string;
  source_url?: string | null;
}

interface ChatMessage {
  id: string;
  role: 'USER' | 'ASSISTANT';
  content: string;
  status: string;
  provider_mode?: string;
  provider_name?: string;
  model_name?: string;
  citations: ChatCitation[];
  error_code?: string | null;
  metadata?: Record<string, unknown>;
}

@Component({
  selector: 'app-chat',
  standalone: true,
  imports: [RequestStateComponent, CommonModule, FormsModule],
  templateUrl: './chat.component.html',
  styleUrl: './chat.component.scss',
})
export class ChatComponent implements OnInit, OnDestroy {
  private readonly composer = editor('the chat message', () =>
    this.draft && [this.selectedConversationId, this.draft]);
  private readonly titleEdits = editor('the conversation title', () =>
    this.renaming && this.renameDraft !== this.currentConversation?.title && [this.selectedConversationId,this.renameDraft]);
  cancelRename() {
    if (!this.titleEdits.intercept(() => this.renaming = false)) this.renaming = false;
  }
  chooseThread(id?: string) {
    if (id === this.selectedConversationId || this.streaming || this.creating) return;
    const proceed = () => {
      this.historyOpen = false;
      if (id) this.selectConversation(id);
      else this.createConversation();
      this.cdr.markForCheck();
    };
    if (!this.composer.within(proceed)) proceed();
  }
  readonly workspaceAccess = injectAccess(WorkspaceAccess);
  private readonly api = inject(ApiService);
  private readonly cdr = inject(ChangeDetectorRef);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private routeSubscription?: Subscription;

  loading = true;
  loadingMessages = false;
  creating = false;
  streaming = false;
  cancelPending = false;
  renaming = false;
  loadFailed = false;
  error = '';
  notice = '';
  providerStatus: any = null;
  contexts: any[] = [];
  conversations: any[] = [];
  messages: ChatMessage[] = [];
  historyOpen = false;
  get conversationCompany(): string {
    const id = this.currentConversation?.company_context_id;
    return this.contexts.find(context => context.id === id)?.name || 'Company context selected';
  }
  selectedConversationId = '';
  selectedContextId = '';
  draft = '';
  renameDraft = '';
  activeAssistantId = '';

  ngOnInit(): void {
    this.routeSubscription = this.route.paramMap.subscribe((params) => {
      const id = params.get('id');
      if (id && id !== this.selectedConversationId && this.conversations.some((item) => item.id === id)) {
        this.selectConversation(id, false);
      }
    });
    this.loadInitial();
  }

  ngOnDestroy(): void {
    this.routeSubscription?.unsubscribe();
  }

  loadInitial(): void {
    this.loadFailed = false;
    this.loading = true;
    this.error = '';
    forkJoin({
      provider: this.api.getChatProviderStatus(),
      contexts: this.api.getChatContexts(),
      conversations: this.api.listChatConversations(),
    }).subscribe({
      next: ({ provider, contexts, conversations }) => {
        this.providerStatus = provider;
        this.contexts = contexts || [];
        this.conversations = conversations || [];
        this.loading = false;
        const requestedId = this.route.snapshot.paramMap.get('id');
        const selected = this.conversations.find((item) => item.id === requestedId) || this.conversations[0];
        if (selected) {
          this.selectConversation(selected.id, !requestedId);
        } else if (requestedId) {
          this.router.navigate(['/chat'], { replaceUrl: true });
        }
        this.cdr.detectChanges();
      },
      error: (err) => {
        this.loading = false;
        this.loadFailed = true;
        this.error = this.readError(err);
        this.cdr.detectChanges();
      },
    });
  }

  createConversation(): void {
    if (this.creating) return;
    if (this.streaming) {
      this.error = 'Stop the current response before starting another conversation.';
      return;
    }
    this.creating = true;
    this.error = '';
    this.api.createChatConversation({
      company_context_id: this.selectedContextId || null,
    }).subscribe({
      next: (conversation) => {
        this.conversations = [conversation, ...this.conversations];
        this.creating = false;
        this.renaming = false;
        this.selectConversation(conversation.id);
        this.cdr.detectChanges();
      },
      error: (err) => {
        this.creating = false;
        this.error = this.readError(err);
        this.cdr.detectChanges();
      },
    });
  }

  selectConversation(id: string, updateRoute = true): void {
    if (this.streaming && id !== this.selectedConversationId) {
      this.error = 'Stop the current response before switching conversations.';
      return;
    }
    if (this.selectedConversationId !== id) this.draft = '';
    this.selectedConversationId = id;
    this.messages = [];
    this.loadingMessages = true;
    this.error = '';
    this.renaming = false;
    if (updateRoute) this.router.navigate(['/chat', id]);
    this.api.getChatMessages(id).subscribe({
      next: (messages) => {
        this.messages = messages || [];
        this.loadingMessages = false;
        this.cdr.detectChanges();
      },
      error: (err) => {
        this.loadingMessages = false;
        this.error = this.readError(err);
        this.cdr.detectChanges();
      },
    });
  }

  beginRename(): void {
    const conversation = this.currentConversation;
    if (!conversation || this.streaming) return;
    this.renameDraft = conversation.title;
    this.renaming = true;
  }

  saveRename(): void {
    const id = this.selectedConversationId;
    const title = this.renameDraft.trim();
    if (!id || !title) {
      this.error = 'Conversation title cannot be blank.';
      return;
    }
    this.api.renameChatConversation(id, title).subscribe({
      next: (updated) => {
        this.conversations = this.conversations.map((item) => item.id === id ? updated : item);
        this.renaming = false;
        this.cdr.detectChanges();
      },
      error: (err) => {
        this.error = this.readError(err);
        this.cdr.detectChanges();
      },
    });
  }

  sendMessage(): void {
    const content = this.draft.trim();
    if (!content || this.streaming || !this.selectedConversationId) return;
    this.error = '';
    this.notice = '';
    this.draft = '';
    const optimisticUser: ChatMessage = {
      id: `pending-${Date.now()}`,
      role: 'USER',
      content,
      status: 'COMPLETED',
      citations: [],
    };
    this.messages = [...this.messages, optimisticUser];
    this.streaming = true;
    this.activeAssistantId = '';
    this.consumeGeneration((onEvent) => this.api.streamChatMessage(
      this.selectedConversationId,
      content,
      this.newIdempotencyKey(),
      onEvent,
    ), optimisticUser);
  }

  retry(message: ChatMessage): void {
    if (this.streaming || message.role !== 'ASSISTANT' || !message.id) return;
    this.error = '';
    this.notice = '';
    this.streaming = true;
    this.activeAssistantId = '';
    this.consumeGeneration((onEvent) => this.api.streamChatRetry(
      message.id,
      this.newIdempotencyKey(),
      onEvent,
    ));
  }

  stopGeneration(): void {
    if (!this.streaming || !this.activeAssistantId || this.cancelPending) return;
    this.cancelPending = true;
    this.api.cancelChatMessage(this.activeAssistantId).subscribe({
      next: () => {
        this.notice = 'Stopping response…';
        this.cdr.detectChanges();
      },
      error: (err) => {
        this.cancelPending = false;
        this.error = this.readError(err);
        this.cdr.detectChanges();
      },
    });
  }

  async copyResponse(message: ChatMessage): Promise<void> {
    try {
      await navigator.clipboard.writeText(message.content);
      this.notice = 'Response copied.';
    } catch (error) {
      this.error = 'Copy failed. Check clipboard permissions and try again.';
    }
    this.cdr.detectChanges();
  }

  async openCitation(citation: ChatCitation): Promise<void> {
    try {
      const resolved = await firstValueFrom(this.api.getChatCitation(citation.id));
      if (resolved?.source_url) {
        const url = new URL(resolved.source_url);
        if (url.protocol !== 'https:' && url.protocol !== 'http:') {
          throw new Error('The citation does not contain a safe web URL.');
        }
        window.open(url.toString(), '_blank', 'noopener,noreferrer');
      } else {
        this.notice = `Source: ${resolved?.title || citation.title}`;
      }
    } catch (err) {
      this.error = this.readError(err);
    }
    this.cdr.detectChanges();
  }

  get currentConversation(): any | undefined {
    return this.conversations.find((item) => item.id === this.selectedConversationId);
  }

  private consumeGeneration(
    start: (onEvent: (event: ChatSseEvent) => void) => Promise<void>,
    optimisticUser?: ChatMessage,
  ): void {
    start((event) => this.handleStreamEvent(event, optimisticUser)).then(() => {
      if (this.streaming) {
        this.streaming = false;
        this.activeAssistantId = '';
        this.cancelPending = false;
      }
      this.refreshConversations();
      this.cdr.detectChanges();
    }).catch((err: unknown) => {
      if (optimisticUser?.id.startsWith('pending-') && !this.draft && this.messages.includes(optimisticUser)) {
        this.draft = optimisticUser.content;
        this.messages = this.messages.filter(item => item !== optimisticUser);
      }
      const failedId = this.activeAssistantId;
      this.streaming = false;
      this.cancelPending = false;
      this.activeAssistantId = '';
      this.error = this.readError(err);
      const active = this.messages.find((item) => item.id === failedId);
      if (active) active.status = 'FAILED';
      this.refreshMessages();
      this.cdr.detectChanges();
    });
  }

  onComposerKeydown(event: KeyboardEvent): void {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      this.sendMessage();
    }
  }

  private handleStreamEvent(event: ChatSseEvent, optimisticUser?: ChatMessage): void {
    const payload = event.data || {};
    if (event.event === 'start') {
      this.activeAssistantId = payload.message_id;
      if (optimisticUser && payload.user_message_id) optimisticUser.id = payload.user_message_id;
      let assistant = this.messages.find((item) => item.id === payload.message_id);
      if (!assistant) {
        assistant = {
          id: payload.message_id,
          role: 'ASSISTANT',
          content: '',
          status: 'STREAMING',
          provider_mode: payload.provider_mode,
          provider_name: payload.provider_name,
          model_name: payload.model_name,
          citations: [],
        };
        this.messages = [...this.messages, assistant];
      }
      if (payload.is_simulated) this.notice = 'Deterministic mock response — this is not live provider output.';
    } else if (event.event === 'delta') {
      const assistant = this.messages.find((item) => item.id === payload.message_id);
      if (assistant) assistant.content += payload.text || '';
    } else if (event.event === 'citations') {
      const assistant = this.messages.find((item) => item.id === payload.message_id);
      if (assistant) assistant.citations = payload.items || [];
    } else if (event.event === 'tool') {
      this.notice = payload.status === 'SUCCEEDED'
        ? `Read-only tool used: ${payload.name}`
        : `Tool ${payload.name} could not complete.`;
    } else if (event.event === 'error') {
      this.error = 'The response could not be completed.';
    } else if (event.event === 'cancelled') {
      const assistant = this.messages.find((item) => item.id === payload.message_id);
      if (assistant) assistant.status = 'CANCELLED';
      this.notice = 'Response stopped.';
      this.streaming = false;
      this.cancelPending = false;
      this.activeAssistantId = '';
    } else if (event.event === 'done') {
      const message = payload as ChatMessage;
      const index = this.messages.findIndex((item) => item.id === message.id);
      if (index >= 0) this.messages[index] = { ...this.messages[index], ...message };
      else this.messages = [...this.messages, message];
      this.streaming = false;
      this.cancelPending = false;
      this.activeAssistantId = '';
    }
    this.cdr.detectChanges();
  }

  private refreshConversations(): void {
    this.api.listChatConversations().subscribe({
      next: (rows) => {
        this.conversations = rows || [];
        this.cdr.detectChanges();
      },
      error: (err) => {
        this.error = this.readError(err);
        this.cdr.detectChanges();
      },
    });
  }

  private refreshMessages(): void {
    if (!this.selectedConversationId) return;
    this.api.getChatMessages(this.selectedConversationId).subscribe({
      next: (rows) => {
        this.messages = rows || [];
        this.cdr.detectChanges();
      },
      error: (err) => {
        this.error = this.readError(err);
        this.cdr.detectChanges();
      },
    });
  }

  private newIdempotencyKey(): string {
    return globalThis.crypto?.randomUUID?.() || `chat-${Date.now()}-${Math.random().toString(36).slice(2, 18)}`;
  }

  private readError(err: any): string {
    return requestMessage(err);
  }
}
