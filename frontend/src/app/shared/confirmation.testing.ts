import { afterEach, beforeEach } from 'vitest';

// jsdom does not implement native modal presentation. Keep Angular's actual
// dialog, directive, click listeners and dismissal logic under test.
export function useTestDialogs() {
  const proto = HTMLDialogElement.prototype;
  if (typeof proto.showModal === 'function') return;
  beforeEach(() => {
    proto.showModal = function () { this.open = true; };
    proto.close = function () { this.open = false; };
  });
  afterEach(() => {
    Reflect.deleteProperty(proto, 'showModal');
    Reflect.deleteProperty(proto, 'close');
  });
}

export function confirmation() {
  const dialog = document.querySelector<HTMLDialogElement>('misa-confirmation dialog[open]');
  if (!dialog) throw new Error('Expected an open confirmation dialog');
  return {
    dialog,
    cancel: dialog.querySelector<HTMLButtonElement>('.misa-quiet')!,
    confirm: dialog.querySelector<HTMLButtonElement>('.misa-primary')!,
  };
}
