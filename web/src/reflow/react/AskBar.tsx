"use client";

/**
 * The toolbar's Ask button and the band it opens under the toolbar: a role=search form (label
 * "Question", maxLength ASK_MAX_QUESTION_CHARS, a Submit button disabled while `busy`) followed by
 * `children` (the AskPanel). `message` is shown under the input and is its aria-describedby. Escape
 * in a non-empty box clears it; in an empty box closes the band and focuses the Ask button. Loaded
 * with React.lazy, like FindBar.
 */
export function AskBar(p: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  busy: boolean;
  /** messageFor(result) for a non-answer, else null. */
  message: string | null;
  inputRef: React.Ref<HTMLInputElement>;
  buttonRef: React.Ref<HTMLButtonElement>;
  children?: React.ReactNode;
}): React.ReactElement | null {
  return null;
}
