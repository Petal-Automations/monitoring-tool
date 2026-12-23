export const THEME_COOKIE = "wp.theme";
export type Theme = "light" | "dark";

export function isTheme(value: unknown): value is Theme {
  return value === "light" || value === "dark";
}

/** Shows the theme at once and keeps it for a year. Without one, the system decides. */
export function applyTheme(theme: Theme | null) {
  const root = document.documentElement;
  if (theme) root.dataset.theme = theme;
  else delete root.dataset.theme;
  const age = theme ? 31_536_000 : 0;
  document.cookie = `${THEME_COOKIE}=${theme ?? ""}; path=/; max-age=${age}; samesite=lax`;
}

/** What the person chose on this browser, or null when the system decides. */
export function chosenTheme(): Theme | null {
  const theme = document.documentElement.dataset.theme;
  return isTheme(theme) ? theme : null;
}
