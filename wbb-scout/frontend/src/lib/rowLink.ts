import type { KeyboardEvent, MouseEvent } from 'react'

/**
 * Props that make a table row behave like a link: clickable, focusable and opened with Enter.
 * A <tr> cannot be an <a>, so the row takes role="link" and its own key handling; clicks on a real
 * link or button inside the row are left to that control.
 */
export function rowLink(open: () => void, label?: string) {
  const inner = (e: MouseEvent | KeyboardEvent) => (e.target as HTMLElement).closest('a, button, input, select') !== null
  return {
    role: 'link' as const,
    tabIndex: 0,
    'aria-label': label,
    onClick: (e: MouseEvent) => { if (!inner(e)) open() },
    onKeyDown: (e: KeyboardEvent) => { if (e.key === 'Enter' && !inner(e)) { e.preventDefault(); open() } },
  }
}

/** The same for a row that selects something on the page instead of navigating. */
export function rowButton(select: () => void, selected: boolean, label?: string) {
  return {
    tabIndex: 0,
    'aria-selected': selected,
    'aria-label': label,
    onClick: select,
    onKeyDown: (e: KeyboardEvent) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); select() } },
  }
}
