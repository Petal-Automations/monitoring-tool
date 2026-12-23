import { render } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";

import { Avatar, initials } from "@/components/avatar";
import { applyTheme, chosenTheme, isTheme, THEME_COOKIE } from "@/lib/theme";

afterEach(() => applyTheme(null));

test("initials are the first letters of the first and the last word", () => {
  expect(initials("Ravi Kumar")).toBe("RK");
  expect(initials("Lakshmi N. Narayan")).toBe("LN");
  expect(initials("  meera ")).toBe("M");
  expect(initials("அருண் குமார்")).toBe("அக");
  expect(initials("")).toBe("");
});

test("a picture is not read aloud, because the name stands next to it", () => {
  const { container } = render(<Avatar name="Ravi Kumar" />);
  expect(container.firstElementChild!.getAttribute("aria-hidden")).toBe("true");
});

test("a chosen theme is on the page and in a cookie until the system decides again", () => {
  applyTheme("dark");
  expect(chosenTheme()).toBe("dark");
  expect(document.cookie).toContain(`${THEME_COOKIE}=dark`);
  applyTheme(null);
  expect(chosenTheme()).toBeNull();
  expect(document.cookie).not.toContain(THEME_COOKIE);
  // The cookie comes from the browser, so it can hold anything.
  expect(isTheme('dark" onload="x')).toBe(false);
});
