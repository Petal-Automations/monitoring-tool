import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { AppShell } from "@/components/app-shell";
import { RequirePermission } from "@/components/require-permission";
import { setAccessToken } from "@/lib/api";
import { SessionProvider } from "@/lib/session";

const replace = vi.fn();
vi.mock("next/navigation", () => ({
  usePathname: () => "/app",
  useRouter: () => ({ replace }),
}));

function renderAs(permissions: string[] | null) {
  vi.stubGlobal("fetch", async () =>
    permissions === null
      ? Response.json({ error: { code: "unauthorized", message: "no" } }, { status: 401 })
      : Response.json({
          user: { id: "u", email: "a@example.com", full_name: "Asha Rao" },
          memberships: [
            {
              organization_id: "o",
              organization_name: "Acme",
              organization_status: "active",
              role_key: "employee",
              role_name: "Employee",
              permissions,
              employee_id: null,
            },
          ],
        }),
  );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <SessionProvider>
        <AppShell>
          <RequirePermission permission="audit.read">secret entries</RequirePermission>
        </AppShell>
      </SessionProvider>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  setAccessToken(null);
  replace.mockClear();
});
afterEach(cleanup);

test("an employee sees no administration links or content", async () => {
  renderAs(["organization.read"]);
  await screen.findByText("You do not have access to this page");
  expect(screen.queryByText("secret entries")).toBeNull();
  expect(screen.queryByRole("link", { name: "Audit log" })).toBeNull();
  expect(screen.getByRole("link", { name: "Organization" })).toBeTruthy();
});

test("a permitted role sees the page", async () => {
  renderAs(["audit.read"]);
  await screen.findByText("secret entries");
  expect(screen.getByRole("link", { name: "Audit log" })).toBeTruthy();
});

test("a visitor without a session goes to sign-in", async () => {
  renderAs(null);
  await waitFor(() => expect(replace).toHaveBeenCalledWith("/login"));
});
