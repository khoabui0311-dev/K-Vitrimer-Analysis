/** CHP-ASSEMBLY-01-R: only the latest request may change the workspace.
 * begin() starts a request and returns isCurrent(); a newer begin() or an invalidate() (any input or
 * mode edit) makes every earlier request stale, so its success or error can no longer restore or
 * overwrite newer state. */
export function createRequestGuard() {
  let generation = 0;
  return {
    invalidate() { generation++; },
    begin() { const mine = ++generation; return () => mine === generation; },
  };
}
