import { AfterViewInit, Component, ElementRef, input, output, signal, viewChild } from '@angular/core';

@Component({
  selector: 'misa-command',
  standalone: true,
  template: `
    <dialog #box class="jump-dialog" aria-label="Jump to a page" (close)="dismiss.emit()"
            (click)="$event.target === box && box.close()" (keydown)="move($event)">
      <div>
        <input #query autofocus type="text" inputmode="search" aria-label="Search pages" placeholder="Where do you want to go?"
               (input)="term.set(query.value)" (keydown.enter)="$event.preventDefault(); go(links[0])">
        <ul>
          @for (item of links; track item) {
            <li><button type="button" (click)="go(item)">{{ item.textContent?.trim() }}</button></li>
          } @empty { <li role="status">No matching page</li> }
        </ul>
        <button type="button" class="quiet" (click)="box.close()">Close</button>
      </div>
    </dialog>
  `,
})
export class CommandPaletteComponent implements AfterViewInit {
  readonly sidebar = input.required<HTMLElement>();
  readonly dismiss = output<void>();
  readonly term = signal('');
  private readonly box = viewChild.required<ElementRef<HTMLDialogElement>>('box');

  ngAfterViewInit() {
    this.box().nativeElement.showModal();
  }

  get links() {
    const search = this.term().trim().toLowerCase();
    // A closed phone drawer hides the container. Check each link's own permissions.
    return Array.from(this.sidebar().querySelectorAll<HTMLAnchorElement>('a.nav-item'))
      .filter(link => !link.closest('.misa-permission-hidden, [hidden]') &&
        getComputedStyle(link).display !== 'none' && link.textContent?.toLowerCase().includes(search));
  }

  move(event: KeyboardEvent) {
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return;
    event.preventDefault();
    const items = Array.from(this.box().nativeElement.querySelectorAll<HTMLElement>('input, li button'));
    const index = items.findIndex(el => el === document.activeElement);
    const step = event.key === 'ArrowDown' ? 1 : -1;
    items[(index + step + items.length) % items.length].focus();
  }

  go(link?: HTMLAnchorElement) {
    if (!link || !this.links.includes(link)) return;
    this.box().nativeElement.close();
    link.click();
  }
}
