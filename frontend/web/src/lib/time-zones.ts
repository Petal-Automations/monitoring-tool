/** Every zone the browser knows, plus the ones it may leave out or call by an older name. */
export function timeZones(...include: string[]): string[] {
  return Array.from(
    new Set([...include, "UTC", "Asia/Kolkata", ...Intl.supportedValuesOf("timeZone")]),
  ).sort();
}
