import Link from "next/link";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

// The same person always gets the same pair. The color carries no meaning, the name is next to it.
const TONES = [
  "bg-[color:light-dark(#d9eef2,#164450)] text-[color:light-dark(#0a5262,#a4e2ec)]",
  "bg-[color:light-dark(#e6e0f5,#382e57)] text-[color:light-dark(#523a8c,#cfc0f2)]",
  "bg-[color:light-dark(#fbe9cc,#463511)] text-[color:light-dark(#7a4a05,#f2cd85)]",
  "bg-[color:light-dark(#dcefe2,#1a4030)] text-[color:light-dark(#1b6340,#9bdcb9)]",
  "bg-[color:light-dark(#fae0db,#50291f)] text-[color:light-dark(#8f3423,#f6b9ab)]",
  "bg-[color:light-dark(#dee6f7,#24365c)] text-[color:light-dark(#2d4d91,#b5caf5)]",
];
const SIZES = { sm: "size-8 text-xs", md: "size-9 text-sm", lg: "size-14 text-xl" };

export function initials(name: string) {
  const words = name.trim().split(/\s+/);
  const letters = [words[0], words.length > 1 ? words.at(-1)! : ""].map((word) => [...word][0]);
  return letters.join("").toUpperCase();
}

export function Avatar({ name, size = "md" }: { name: string; size?: keyof typeof SIZES }) {
  let sum = 0;
  for (const letter of name) sum += letter.codePointAt(0)!;
  return (
    <span
      aria-hidden
      className={cn(
        "inline-grid shrink-0 select-none place-items-center rounded-full font-semibold",
        SIZES[size],
        TONES[sum % TONES.length],
      )}
    >
      {initials(name)}
    </span>
  );
}

/** The name of a person in a table, with their picture and one more line. */
export function PersonName({
  name,
  detail,
  href,
}: {
  name: string;
  detail?: ReactNode;
  href?: string | false;
}) {
  return (
    <span className="flex min-w-40 items-center gap-3">
      <Avatar name={name} />
      <span className="min-w-0">
        {href ? (
          <Link href={href} className="font-medium hover:text-brand hover:underline">
            {name}
          </Link>
        ) : (
          <span className="font-medium">{name}</span>
        )}
        {detail && <span className="block text-sm sm:whitespace-nowrap text-muted">{detail}</span>}
      </span>
    </span>
  );
}
