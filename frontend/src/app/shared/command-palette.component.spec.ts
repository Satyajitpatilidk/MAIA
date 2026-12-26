import { TestBed } from '@angular/core/testing';
import { describe, expect, it, vi } from 'vitest';
import { CommandPaletteComponent } from './command-palette.component';

describe('CommandPaletteComponent', () => {
  function setup() {
    const sidebar = document.createElement('aside');
    sidebar.innerHTML = `
      <a class="nav-item">AI Chat</a>
      <a class="nav-item misa-permission-hidden">Administration</a>
      <a class="nav-item" hidden>Reports</a>
      <a class="nav-item">Research Center</a>
      <button class="nav-item">Sign out</button>
    `;
    const fixture = TestBed.createComponent(CommandPaletteComponent);
    fixture.componentRef.setInput('sidebar', sidebar);
    return fixture.componentInstance;
  }

  it('keeps sidebar order and filters permitted pages by name', () => {
    const palette = setup();
    expect(palette.links.map(link => link.textContent)).toEqual(['AI Chat', 'Research Center']);
    palette.term.set('  CHAT ');
    expect(palette.links.map(link => link.textContent)).toEqual(['AI Chat']);
    palette.term.set('Administration');
    expect(palette.links).toEqual([]);
  });

  it('checks access again if a link was hidden while the palette was open', () => {
    const palette = setup();
    const link = palette.links[0];
    const click = vi.spyOn(link, 'click');
    link.classList.add('misa-permission-hidden');
    palette.go(link);
    expect(click).not.toHaveBeenCalled();
  });
});
