import type { Metadata } from "next";
import { connection } from "next/server";
import type { ReactNode } from "react";

import "./globals.css";
import { Providers } from "./providers";

export const metadata: Metadata = {
  title: { default: "WorkPulse AI", template: "%s | WorkPulse AI" },
  description: "Workforce monitoring that your team can see.",
};

export default async function RootLayout({ children }: { children: ReactNode }) {
  // The Content Security Policy uses a nonce, so every page has to render per request.
  await connection();
  return (
    <html lang="en">
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
