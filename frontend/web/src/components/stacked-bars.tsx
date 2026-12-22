"use client";

import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { Panel } from "./ui/panel";

export type Series = { key: string; label: string; color: string };
export type Bars = { label: string; title: string; values: Record<string, number> }[];

type Props = {
  title: string;
  description: string;
  series: Series[];
  bars: Bars;
  /** Writes a value, on the axis and in the table. */
  format: (value: number) => string;
  ticks?: number[];
};

const INK = "#55686d";

/** Stacked columns with a legend, exact values on hover, and the same numbers as a table. */
export function StackedBars({ title, description, series, bars, format, ticks }: Props) {
  const data = bars.map((bar) => ({ label: bar.label, title: bar.title, ...bar.values }));
  return (
    <Panel className="p-5" aria-label={title}>
      <h2 className="font-semibold">{title}</h2>
      <p className="mt-1 text-sm text-muted">{description}</p>
      <ul className="mt-3 flex flex-wrap gap-4 text-sm text-muted">
        {series.map((s) => (
          <li key={s.key} className="flex items-center gap-1.5">
            <Swatch color={s.color} />
            {s.label}
          </li>
        ))}
      </ul>
      {/* The table below has the same content for everyone who cannot see or point. */}
      <div aria-hidden className="mt-4 h-60">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} accessibilityLayer={false} margin={{ top: 4, right: 0, left: 0 }}>
            <CartesianGrid vertical={false} stroke="#d5dedf" />
            <XAxis
              dataKey="label"
              tickLine={false}
              axisLine={{ stroke: "#82959a" }}
              tick={{ fill: INK, fontSize: 12 }}
              minTickGap={14}
            />
            <YAxis
              width={44}
              tickLine={false}
              axisLine={false}
              ticks={ticks}
              domain={ticks ? [0, ticks.at(-1)!] : undefined}
              allowDecimals={false}
              tick={{ fill: INK, fontSize: 12 }}
              tickFormatter={ticks ? format : undefined}
            />
            <Tooltip
              isAnimationActive={false}
              cursor={{ fill: "#13262b", fillOpacity: 0.05 }}
              content={({ active, payload }) =>
                active && payload?.length ? (
                  <Values
                    series={series}
                    title={payload[0].payload.title}
                    values={payload[0].payload}
                    format={format}
                  />
                ) : null
              }
            />
            {series.map((s) => (
              <Bar
                key={s.key}
                dataKey={s.key}
                stackId="all"
                fill={s.color}
                maxBarSize={24}
                stroke="#ffffff"
                strokeWidth={1}
                isAnimationActive={false}
              />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
      <details className="mt-3">
        <summary className="cursor-pointer text-sm text-brand">Show as a table</summary>
        <div className="mt-2 max-h-72 overflow-auto" tabIndex={0}>
          <table className="w-full text-left text-sm tabular-nums">
            <thead className="text-muted">
              <tr>
                <th scope="col" className="py-1.5 pr-4 font-medium">
                  Period
                </th>
                {series.map((s) => (
                  <th key={s.key} scope="col" className="py-1.5 pr-4 text-right font-medium">
                    {s.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {bars.map((bar) => (
                <tr key={bar.title}>
                  <th scope="row" className="whitespace-nowrap py-1.5 pr-4 font-normal">
                    {bar.title}
                  </th>
                  {series.map((s) => (
                    <td key={s.key} className="py-1.5 pr-4 text-right">
                      {format(bar.values[s.key])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </Panel>
  );
}

function Swatch({ color }: { color: string }) {
  return <span className="size-3 rounded-sm" style={{ background: color }} />;
}

function Values({
  title,
  series,
  values,
  format,
}: {
  title: string;
  series: Series[];
  values: Record<string, number>;
  format: (value: number) => string;
}) {
  return (
    <div className="rounded-md border border-line bg-surface px-3 py-2 text-sm shadow-lg">
      <p className="font-medium">{title}</p>
      <dl className="mt-1 grid grid-cols-[auto_auto] gap-x-4">
        {series.map((s) => (
          <div key={s.key} className="contents">
            <dt className="flex items-center gap-1.5 text-muted">
              <Swatch color={s.color} />
              {s.label}
            </dt>
            <dd className="text-right tabular-nums">{format(values[s.key])}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
