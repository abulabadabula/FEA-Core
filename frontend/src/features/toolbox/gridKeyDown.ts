import type { KeyboardEvent } from 'react';

/**
 * Spreadsheet-style keys for a table of inputs. Give each input data-r and
 * data-c (row and column); Enter / ArrowDown moves down a row, ArrowUp (and
 * Shift+Enter) moves up. Tab and Shift+Tab are left to the browser.
 */
export function gridKeyDown(event: KeyboardEvent<HTMLElement>) {
  const target = event.target as HTMLElement;
  if (!(target instanceof HTMLInputElement)) return;

  const row = Number(target.dataset.r);
  const col = target.dataset.c;
  if (!Number.isFinite(row) || col === undefined) return;

  let next: number | null = null;
  if (event.key === 'ArrowDown' || (event.key === 'Enter' && !event.shiftKey)) next = row + 1;
  if (event.key === 'ArrowUp' || (event.key === 'Enter' && event.shiftKey)) next = row - 1;
  if (next === null) return;

  const cell = event.currentTarget.querySelector<HTMLInputElement>(
    `input[data-r="${next}"][data-c="${col}"]:not(:disabled)`,
  );

  if (cell) {
    event.preventDefault();
    cell.focus();
    cell.select();
  }
}
