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
    <article className="mx-auto max-w-6xl px-5 pb-20 pt-10">
      <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">{title}</h1>
      <p className="mb-10 mt-3 max-w-prose text-lg text-muted">{intro}</p>
      {children}
    </article>
  );
}

/** Rows with the subject on the left and its facts on the right. */
export function PublicRows({ rows }: { rows: { title: string; points: string[] }[] }) {
  return (
    <div className="border-t border-line">
      {rows.map(({ title, points }) => (
        <section
          key={title}
          className="grid gap-x-10 gap-y-3 border-b border-line py-7 md:grid-cols-3"
        >
          <h2 className="text-lg font-semibold tracking-tight">{title}</h2>
          <ul className="space-y-2 md:col-span-2">
            {points.map((point) => (
              <li key={point} className="max-w-prose">
                {point}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
