"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useState, type ReactNode } from "react";

import { LoadState } from "@/components/load-state";
import { supportStatus } from "@/components/support-status";
import { Button } from "@/components/ui/button";
import { SelectField, TextField } from "@/components/ui/field";
import { PageHeader, Panel } from "@/components/ui/panel";
import type { Schemas } from "@/lib/api";
import { formatDateTime, formatDay } from "@/lib/format";
import { formatMoney, formatStorage } from "@/lib/money";
import { addDays, today } from "@/lib/time";
import { usePlatformQuery } from "@/lib/use-platform";
import { ChangeDialog } from "../../change-dialog";
import { describeState, SUBSCRIPTION_STATUS } from "../../labels";

type Detail = Schemas["AdminOrganizationDetail"];
type Open = "status" | "plan" | "end" | "support" | null;

export default function OrganizationPage() {
  return (
    <Suspense>
      <Organization />
    </Suspense>
  );
}

function Organization() {
  const id = useSearchParams().get("id") ?? "";
  const found = usePlatformQuery<Detail>(`/organizations/${encodeURIComponent(id)}`);
  return <LoadState query={found}>{(row) => <Details row={row} />}</LoadState>;
}

function Details({ row }: { row: Detail }) {
  const [open, setOpen] = useState<Open>(null);
  const close = () => setOpen(null);
  const suspended = row.status === "suspended";
  const limited = row.plan.status !== "unlimited";
  const ownPlan = row.plan.status === "trial" || row.plan.status === "granted";
  const facts: [string, ReactNode][] = [
    ["Status", suspended ? "Suspended" : "Active"],
    ["Since", formatDateTime(row.created_at)],
    ["Members", row.members],
    ["Active employees", row.employees],
    ["Computers", row.devices],
    ["Last contact", row.last_contact ? formatDateTime(row.last_contact) : "Never"],
    ["Storage", formatStorage(row.storage_bytes)],
    [
      "Owners",
      row.owners.map((o) => (
        <span key={o.email} className="block [overflow-wrap:anywhere]">
          {o.full_name}, {o.email}
        </span>
      )),
    ],
  ];
  return (
    <>
      <PageHeader
        title={row.name}
        description="Numbers and settings only. To see more, ask the organization for support access."
        action={
          <Button variant={suspended ? "primary" : "secondary"} onClick={() => setOpen("status")}>
            {suspended ? "End suspension" : "Suspend"}
          </Button>
        }
      />
      <div className="grid grid-cols-1 gap-8">
        <Panel aria-label="Facts">
          <dl className="grid overflow-hidden rounded-lg sm:grid-cols-2 lg:grid-cols-4">
            {facts.map(([label, value]) => (
              <div key={label} className="-mb-px -mr-px border-b border-r border-line px-5 py-3">
                <dt className="text-sm text-muted">{label}</dt>
                <dd className="mt-0.5 tabular-nums">{value}</dd>
              </div>
            ))}
          </dl>
        </Panel>

        <Section
          title="Plan"
          action={
            limited && (
              <div className="flex gap-2">
                {ownPlan && (
                  <Button size="sm" variant="secondary" onClick={() => setOpen("end")}>
                    End now
                  </Button>
                )}
                <Button size="sm" onClick={() => setOpen("plan")}>
                  Give a plan
                </Button>
              </div>
            )
          }
        >
          <p className="px-5 py-4">
            <span className="font-medium">{row.plan.plan_name ?? "No plan"}</span>{" "}
            <span className="text-muted">{describeState(row.plan)}</span>
          </p>
          <Rows
            head={["Plan", "Status", "Seats", "From", "Until"]}
            rows={row.subscriptions.map((s) => [
              s.plan_name,
              SUBSCRIPTION_STATUS[s.status] ?? s.status,
              s.seats,
              s.access_from ? formatDateTime(s.access_from) : "Not yet",
              s.access_until ? formatDateTime(s.access_until) : "Not yet",
            ])}
          />
        </Section>

        {row.invoices.length > 0 && (
          <Section title="Invoices">
            <Rows
              head={["Date", "Amount", "Status"]}
              rows={row.invoices.map((i) => [
                formatDateTime(i.issued_at),
                formatMoney(i.amount, i.currency),
                i.status.replaceAll("_", " "),
              ])}
            />
          </Section>
        )}

        <Section
          title="Support access"
          action={
            <Button size="sm" onClick={() => setOpen("support")}>
              Ask for access
            </Button>
          }
        >
          {row.support.length === 0 ? (
            <p className="px-5 py-4 text-muted">Nobody has asked.</p>
          ) : (
            <Rows
              head={["Asked", "By", "Reason", "Status"]}
              rows={row.support.map((s) => [
                formatDateTime(s.created_at),
                s.requested_by,
                s.reason,
                supportStatus(s),
              ])}
            />
          )}
        </Section>

        <Section title="Use on each day">
          {row.usage.length === 0 ? (
            <p className="px-5 py-4 text-muted">Counted once an hour. Nothing is there yet.</p>
          ) : (
            <Rows
              head={["Day", "Employees", "Seats", "Storage", "API calls"]}
              rows={row.usage
                .toReversed()
                .map((u) => [
                  formatDay(u.day),
                  u.employees,
                  u.seats ?? "No limit",
                  formatStorage(u.storage_bytes),
                  u.api_requests.toLocaleString("en-US"),
                ])}
            />
          )}
        </Section>
      </div>

      {open === "status" && (
        <ChangeDialog
          title={suspended ? "End the suspension?" : `Suspend ${row.name}?`}
          description={
            suspended
              ? "Everyone can use it again, and computers record again."
              : "Nobody can open the organization, and computers stop recording. Nothing is deleted. A paid subscription goes on and has to be cancelled separately."
          }
          confirm={suspended ? "End suspension" : "Suspend"}
          danger={!suspended}
          askReason="organization"
          onClose={close}
          change={(reason) => ({
            method: "PATCH",
            path: `/organizations/${row.id}`,
            body: { status: suspended ? "active" : "suspended", reason },
            message: suspended ? "The suspension has ended" : "Suspended",
          })}
        />
      )}
      {open === "plan" && <GivePlan row={row} onClose={close} />}
      {open === "end" && (
        <ChangeDialog
          title="End this plan now?"
          description="From this moment nothing new is recorded. What exists stays readable."
          confirm="End plan"
          danger
          askReason="organization"
          onClose={close}
          change={(reason) => ({
            method: "POST",
            path: `/organizations/${row.id}/plan/end`,
            body: { reason },
            message: "The plan has ended",
          })}
        />
      )}
      {open === "support" && <AskForAccess row={row} onClose={close} />}
    </>
  );
}

function GivePlan({ row, onClose }: { row: Detail; onClose: () => void }) {
  const plans = usePlatformQuery<Schemas["AdminPlan"][]>("/plans");
  const [plan, setPlan] = useState("");
  const [seats, setSeats] = useState(String(Math.max(row.employees, 10)));
  const [until, setUntil] = useState(() => addDays(today(), 365));
  return (
    <ChangeDialog
      title="Give a plan"
      description="For agreements outside the price list, such as Enterprise, or for a longer trial. Nothing is charged, and it ends by itself."
      confirm="Give plan"
      askReason="organization"
      onClose={onClose}
      change={(reason) => ({
        method: "POST",
        path: `/organizations/${row.id}/plan`,
        body: {
          plan,
          seats: Number(seats),
          until: new Date(`${until}T23:59:59`).toISOString(),
          reason,
        },
        message: "The plan is active",
      })}
    >
      {(errors) => (
        <>
          <SelectField
            label="Plan"
            required
            value={plan}
            error={errors.plan}
            onChange={(event) => setPlan(event.target.value)}
          >
            <option value="">Choose a plan</option>
            {plans.data?.map((p) => (
              <option key={p.key} value={p.key}>
                {p.name}
              </option>
            ))}
          </SelectField>
          <TextField
            label="Employees"
            type="number"
            min={1}
            max={100000}
            required
            value={seats}
            error={errors.seats}
            onChange={(event) => setSeats(event.target.value)}
          />
          <TextField
            label="Last day"
            type="date"
            min={today()}
            required
            value={until}
            error={errors.until}
            onChange={(event) => setUntil(event.target.value)}
          />
        </>
      )}
    </ChangeDialog>
  );
}

function AskForAccess({ row, onClose }: { row: Detail; onClose: () => void }) {
  const [hours, setHours] = useState("4");
  return (
    <ChangeDialog
      title="Ask for support access"
      description={`The administrators of ${row.name} get a message and decide. You can then look at their setup, but not at the work of employees, and you cannot change anything.`}
      confirm="Ask"
      askReason="organization"
      onClose={onClose}
      change={(reason) => ({
        method: "POST",
        path: `/organizations/${row.id}/support-access`,
        body: { hours: Number(hours), reason },
        message: "The administrators have been asked",
      })}
    >
      <SelectField label="How long" value={hours} onChange={(e) => setHours(e.target.value)}>
        {[1, 4, 8, 24, 72].map((h) => (
          <option key={h} value={h}>
            {h} {h === 1 ? "hour" : "hours"} after they allow it
          </option>
        ))}
      </SelectField>
    </ChangeDialog>
  );
}

function Section({
  title,
  action,
  children,
}: {
  title: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section aria-label={title}>
      <div className="mb-3 flex items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">{title}</h2>
        {action}
      </div>
      <Panel>{children}</Panel>
    </section>
  );
}

function Rows({ head, rows }: { head: string[]; rows: ReactNode[][] }) {
  if (rows.length === 0) return null;
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-xl text-left">
        <thead className="border-b border-line text-sm text-muted">
          <tr>
            {head.map((h) => (
              <th key={h} scope="col" className="whitespace-nowrap px-5 py-3 font-medium">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-line">
          {rows.map((cells, i) => (
            <tr key={i}>
              {cells.map((cell, j) => (
                <td key={j} className="px-5 py-3 align-top tabular-nums">
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
