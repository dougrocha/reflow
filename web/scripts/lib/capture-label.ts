/** Whether `label` can name a folder of the captures folder: one plain file name, so removing the
 *  folder it names can never remove anything else. `compare` is where the compare images go. */
export function isCaptureLabel(label: string): boolean {
  return /^[A-Za-z0-9][\w.-]*$/.test(label) && label !== "compare";
}
