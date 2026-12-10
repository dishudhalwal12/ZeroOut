import { useEffect, useRef } from 'react';

/**
 * Shared modal-dialog accessibility behaviour: initial focus on the first
 * focusable control (the safe/Cancel default in ConfirmDialog), Escape to
 * close, Tab trapping inside the dialog, and focus restoration to the
 * triggering element on close. The close callback is held in a ref so parent
 * re-renders never re-run the effect or re-steal focus.
 */
/** Focus trap + Escape + focus restoration for dialogs/drawers. */
export function useAccessibleDialog(
  dialogRef: React.RefObject<HTMLElement | null>,
  active: boolean,
  onClose: () => void,
  options?: { dismissible?: boolean },
): void {
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;
  const dismissibleRef = useRef(options?.dismissible !== false);
  dismissibleRef.current = options?.dismissible !== false;
  const previouslyFocusedRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!active) return;
    previouslyFocusedRef.current = document.activeElement as HTMLElement | null;

    const getFocusable = () =>
      Array.from(
        dialogRef.current?.querySelectorAll<HTMLElement>(
          'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
        ) ?? [],
      );

    const initial = getFocusable();
    (initial[0] ?? dialogRef.current)?.focus();

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        if (dismissibleRef.current) onCloseRef.current();
        return;
      }
      if (event.key !== 'Tab') return;
      const focusable = getFocusable();
      if (focusable.length === 0) {
        event.preventDefault();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };

    document.addEventListener('keydown', handleKeyDown);
    return () => {
      document.removeEventListener('keydown', handleKeyDown);
      if (previouslyFocusedRef.current?.isConnected) {
        previouslyFocusedRef.current.focus();
      }
    };
  }, [active, dialogRef]);
}
