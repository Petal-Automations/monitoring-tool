import type { Metadata } from "next";
import { cookies } from "next/headers";
import { connection } from "next/server";
import type { ReactNode } from "react";

import "./globals.css";
import { isTheme, THEME_COOKIE } from "@/lib/theme";
import { Providers } from "./providers";

export const metadata: Metadata = {
  title: { default: "WorkPulse AI", template: "%s | WorkPulse AI" },
  description: "Workforce monitoring that your team can see.",
};

export default async function RootLayout({ children }: { children: ReactNode }) {
  // The Content Security Policy uses a nonce, so every page has to render per request.
  await connection();
  // Written by the server, so that a page never flashes in the other theme first.
  const theme = (await cookies()).get(THEME_COOKIE)?.value;
  return (
    <html lang="en" data-theme={isTheme(theme) ? theme : undefined}>
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
