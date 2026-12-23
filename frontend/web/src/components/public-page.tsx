import { Check } from "lucide-react";
import type { ReactNode } from "react";

/** The frame of a page that anybody can read without an account. */
export function PublicPage({
  title,
  intro,
  children,
}: {
  title: string;
  intro: ReactNode;
  children: ReactNode;
}) {
  return (
    <article>
      <div className="bg-deep text-white">
        <div className="mx-auto max-w-6xl px-5 pb-14 pt-10 sm:pt-14">
          <h1 className="text-4xl font-semibold tracking-tight sm:text-5xl">{title}</h1>
          <p className="mt-4 max-w-prose text-lg text-deep-muted">{intro}</p>
        </div>
      </div>
      <div className="mx-auto max-w-6xl px-5 pb-20 pt-10">{children}</div>
    </article>
  );
}

/** Rows with the subject on the left and its facts on the right. */
export function PublicRows({ rows }: { rows: { title: string; points: string[] }[] }) {
  return (
    <div className="-mt-10 divide-y divide-line">
      {rows.map(({ title, points }) => (
        <section key={title} className="grid gap-x-10 gap-y-3 py-8 md:grid-cols-3">
          <h2 className="text-xl font-semibold tracking-tight">{title}</h2>
          <ul className="space-y-3 md:col-span-2">
            {points.map((point) => (
              <li key={point} className="flex max-w-prose gap-3">
                <Check className="mt-1 size-4 shrink-0 text-brand" aria-hidden />
                <span>{point}</span>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
