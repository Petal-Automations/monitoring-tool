"use client";

import { useQuery } from "@tanstack/react-query";

import { LoadState } from "@/components/load-state";
import { RequirePermission } from "@/components/require-permission";
import { DataTable } from "@/components/ui/data-table";
import { PageHeader, Panel } from "@/components/ui/panel";
import { api, type Page, type Schemas } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { EVERY, formatMoney, formatStorage } from "@/lib/money";
import { useSession } from "@/lib/session";
import { ChangePlan } from "./change-plan";
import { CancelRenewal, Coming } from "./coming";
import { statusText } from "./status";

type Subscription = Schemas["SubscriptionOut"];

export default function BillingPage() {
  return (
    <RequirePermission permission="billing.read">
      <Billing />
    </RequirePermission>
  );
}

function Billing() {
  const { org, can } = useSession();
  const orgId = org.organization_id;
  const subscription = useQuery({
    queryKey: [orgId, "/billing/subscription"],
    queryFn: () => api<Subscription>("/billing/subscription", { orgId }),
    // While a payment page is open somewhere, the answer of the provider can come at any time.
    refetchInterval: (query) => (query.state.data?.next?.status === "checkout" ? 4000 : false),
  });
  return (
    <>
      <PageHeader
        title="Subscription"
        description="Your plan, how much of it you use, and your invoices."
      />
      <LoadState query={subscription}>
        {(found) => (
          <div className="grid grid-cols-1 gap-8">
            <Current found={found} />
            {found.next && <Coming next={found.next} />}
            {found.provider_name && can("billing.manage") && <ChangePlan current={found} />}
            {found.provider_name && <Invoices />}
          </div>
        )}
      </LoadState>
    </>
  );
}

function Current({ found }: { found: Subscription }) {
  const { can } = useSession();
  const count = new Intl.NumberFormat("en-IN");
  const renews = (found.status === "active" || found.status === "past_due") && !found.cancel_at_end;
  return (
    <Panel aria-label="Current plan">
      <div className="flex flex-wrap items-start justify-between gap-4 px-5 py-5">
        <div>
          <h2 className="text-xl font-semibold">{found.plan_name ?? "Everything included"}</h2>
          <p className="mt-1 max-w-prose text-muted">{statusText(found)}</p>
          {found.recurring !== null && found.currency && found.interval && (
            <p className="mt-1 tabular-nums">
              {formatMoney(found.recurring, found.currency)} {EVERY[found.interval]} for{" "}
              {found.seats.limit ?? 0} employees
            </p>
          )}
        </div>
        {renews && can("billing.manage") && <CancelRenewal until={found.access_until} />}
      </div>
      <dl className="grid divide-y divide-line border-t border-line sm:grid-cols-3 sm:divide-x sm:divide-y-0">
        <Meter label="Active employees" usage={found.seats} show={count.format} />
        <Meter label="Storage" usage={found.storage_bytes} show={formatStorage} />
        <Meter label="AI tokens this month" usage={found.ai_tokens} show={count.format} />
      </dl>
    </Panel>
  );
}

function Meter({
  label,
  usage,
  show,
}: {
  label: string;
  usage: Schemas["Usage"];
  show: (value: number) => string;
}) {
  const share = usage.limit ? Math.min(1, usage.used / usage.limit) : 0;
  return (
    <div className="px-5 py-4">
      <dt className="text-sm text-muted">{label}</dt>
      <dd className="mt-1 text-lg font-semibold tabular-nums">
        {usage.limit === 0 && usage.used === 0 ? (
          <span className="font-normal text-muted">Not included</span>
        ) : (
          <>
            {show(usage.used)}
            <span className="font-normal text-muted">
              {usage.limit === null ? ", no limit" : ` of ${show(usage.limit)}`}
            </span>
          </>
        )}
        {!!usage.limit && (
          <span aria-hidden className="mt-2 block h-1.5 rounded bg-brand-soft">
            <span
              className={`block h-full rounded ${share >= 0.9 ? "bg-danger" : "bg-brand"}`}
              style={{ width: `${share * 100}%` }}
            />
          </span>
        )}
      </dd>
    </div>
  );
}

const INVOICE_STATUS: Record<string, string> = {
  paid: "Paid",
  issued: "Open",
  partially_paid: "Partly paid",
  cancelled: "Cancelled",
  expired: "Expired",
};

function Invoices() {
  const orgId = useSession().org.organization_id;
  const invoices = useQuery({
    queryKey: [orgId, "/billing/invoices"],
    queryFn: async (): Promise<Page<Schemas["InvoiceOut"]>> => {
      const items = await api<Schemas["InvoiceOut"][]>("/billing/invoices", { orgId });
      return { items, total: items.length, page: 1, page_size: Math.max(items.length, 1) };
    },
  });
  return (
    <section aria-label="Invoices">
      <h2 className="mb-3 text-lg font-semibold">Invoices</h2>
      <DataTable
        label="Invoices"
        query={invoices}
        rowKey={(row) => row.id}
        empty="Nothing has been charged yet."
        onPage={() => undefined}
        columns={[
          { header: "Date", cell: (row) => formatDateTime(row.issued_at) },
          {
            header: "Amount",
            cell: (row) => formatMoney(row.amount, row.currency),
            className: "tabular-nums",
          },
          { header: "Status", cell: (row) => INVOICE_STATUS[row.status] ?? row.status },
          {
            header: "Invoice",
            cell: (row) =>
              row.url && (
                <a className="text-brand underline" href={row.url} target="_blank" rel="noreferrer">
                  Open
                </a>
              ),
          },
        ]}
      />
    </section>
  );
}
