import Link from "next/link";
import type { ReactNode } from "react";

import { Logo } from "@/components/logo";

export default function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="mx-auto flex min-h-dvh max-w-md flex-col px-5 py-10">
      <Link href="/" className="self-start rounded">
        <Logo />
      </Link>
      <main className="mt-10 rounded-lg border border-line bg-surface p-6 sm:p-8">{children}</main>
    </div>
  );
}
