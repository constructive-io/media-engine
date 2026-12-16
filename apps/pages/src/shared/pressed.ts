// What every page's keys agree on, so a key pressed means the same thing wherever it is pressed.

/** Whether something is being typed into: a key pressed there is the field's, not the page's. */
export const typing = (target: EventTarget | null): boolean => {
  const element = target as HTMLElement | null;
  return !!element && (/^(INPUT|TEXTAREA|SELECT)$/.test(element.tagName) || element.isContentEditable);
};

/** Whether a card, a menu or the list of keys is open over the page, and not on its way out: the keys are its own. */
export const overlaid = (): boolean => !!document.querySelector(['dialog', 'alertdialog', 'menu'].map((role) => `[role="${role}"]:not([data-ending-style]):not([data-closed]):not([data-state="closed"])`).join(', '));

/** A key as the pages compare it: a letter in lower case, anything else by its name (`ArrowLeft`, `Escape`). */
export const keyName = (event: KeyboardEvent): string => (event.key.length === 1 ? event.key.toLowerCase() : event.key);

/**
 * A button pressed with the pointer does not keep the focus, so the next Space or Enter is the page's (play, done)
 * and not that button's again. A button reached with Tab keeps it, and so does one that has a menu or a card open.
 */
export const letGo = (event: MouseEvent): void => {
  if (event.detail === 0) return; // pressed with a key
  const on = document.activeElement as HTMLElement | null;
  if (!on || on.tagName !== 'BUTTON' || !(event.target instanceof Node) || !on.contains(event.target)) return;
  if (on.hasAttribute('aria-haspopup') || on.getAttribute('aria-expanded') === 'true') return;
  // A toast puts the focus back where it was when it loses it: its buttons are left alone.
  if (on.closest('[role="dialog"], [role="alertdialog"], [role="menu"], [role="listbox"], [data-sonner-toaster]')) return;
  on.blur();
};

// Whether the keyboard is being used to go from control to control: Tab says so, the pointer says not.
let tabbing = false;
if (typeof window !== 'undefined') {
  window.addEventListener('keydown', (event) => event.key === 'Tab' && (tabbing = true), true);
  window.addEventListener('pointerdown', () => (tabbing = false), true);
}

/**
 * Whether Space or Enter is the focused control's and not the page's: it is, on a button or a link reached with
 * Tab. A button that only has the focus because a menu or a card gave it back does not hold them.
 */
export const held = (event: KeyboardEvent): boolean => {
  const on = event.target as HTMLElement | null;
  return !!on && /^(BUTTON|A)$/.test(on.tagName) && tabbing;
};
