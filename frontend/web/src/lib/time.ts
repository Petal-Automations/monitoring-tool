const pad = (value: number) => String(value).padStart(2, "0");

/** The date on this computer, such as "2026-12-22". */
export function today() {
  const now = new Date();
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

export function addDays(day: string, days: number) {
  const date = new Date(`${day}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

/** "7 h 20 min", rounded to minutes. */
export function formatDuration(seconds: number) {
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min`;
  const rest = minutes % 60;
  return `${Math.floor(minutes / 60)} h${rest ? ` ${rest} min` : ""}`;
}

/** How long something lasts, such as "under a minute" or "2 days". */
export function formatElapsed(from: string, to: string) {
  const seconds = Math.max(0, (Date.parse(to) - Date.parse(from)) / 1000);
  if (seconds < 60) return "under a minute";
  const days = Math.floor(seconds / 86_400);
  return days > 0 ? `${days} ${days === 1 ? "day" : "days"}` : formatDuration(seconds);
}

/** Local date and time in a time zone, in the form of a datetime-local field. */
export function toLocal(iso: string, timeZone: string) {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-GB", {
      timeZone,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    })
      .formatToParts(new Date(iso))
      .map(({ type, value }) => [type, value]),
  );
  return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}`;
}

export function formatTime(iso: string, timeZone: string) {
  return toLocal(iso, timeZone).slice(11);
}

/** The moment when a clock in this time zone shows this date and time. */
export function toInstant(local: string, timeZone: string) {
  const wanted = Date.parse(`${local}Z`);
  let moment = wanted;
  // The offset depends on the moment, so the second round corrects days on which the clocks change.
  for (let i = 0; i < 2; i++) {
    const shown = Date.parse(`${toLocal(new Date(moment).toISOString(), timeZone)}Z`);
    moment += wanted - shown;
  }
  return new Date(moment).toISOString();
}
