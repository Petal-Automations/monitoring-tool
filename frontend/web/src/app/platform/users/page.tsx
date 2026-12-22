"use client";

import { useDeferredValue, useState } from "react";

import { Button } from "@/components/ui/button";
import { DataTable } from "@/components/ui/data-table";
import { Badge } from "@/components/ui/feedback";
import { SelectField, TextField } from "@/components/ui/field";
import { PageHeader } from "@/components/ui/panel";
import type { Page, Schemas } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { usePlatformQuery } from "@/lib/use-platform";
import { ChangeDialog } from "../change-dialog";

type User = Schemas["AdminUser"];

export default function UsersPage() {
  const [text, setText] = useState("");
  const [disabled, setDisabled] = useState("");
  const [page, setPage] = useState(1);
  const [chosen, setChosen] = useState<User | null>(null);
  const search = useDeferredValue(text.trim());
  const rows = usePlatformQuery<Page<User>>("/users", { search, disabled, page });
  return (
    <>
      <PageHeader
        title="Accounts"
        description="Everyone who can sign in, in any organization. The staff of the platform is chosen on the server and not here."
      />
      <div className="mb-5 grid gap-4 sm:max-w-xl sm:grid-cols-2">
        <TextField
          label="Search by name or email"
          type="search"
          value={text}
          onChange={(event) => {
            setText(event.target.value);
            setPage(1);
          }}
        />
        <SelectField
          label="Status"
          value={disabled}
          onChange={(event) => {
            setDisabled(event.target.value);
            setPage(1);
          }}
        >
          <option value="">All</option>
          <option value="false">Can sign in</option>
          <option value="true">Disabled</option>
        </SelectField>
      </div>
      <DataTable
        label="Accounts"
        query={rows}
        rowKey={(row) => row.id}
        onPage={setPage}
        empty="No account matches."
        columns={[
          {
            header: "Name",
            cell: (row) => (
              <>
                <span className="font-medium">{row.full_name}</span>{" "}
                {row.is_platform_admin && <Badge tone="brand">Staff</Badge>}
                {row.disabled && <Badge>Disabled</Badge>}
                <span className="block text-sm text-muted">{row.email}</span>
              </>
            ),
          },
          {
            header: "Since",
            className: "whitespace-nowrap tabular-nums text-muted",
            cell: (row) => formatDateTime(row.created_at),
          },
          {
            header: "Last sign-in",
            className: "whitespace-nowrap tabular-nums text-muted",
            cell: (row) =>
              row.last_login_at
                ? formatDateTime(row.last_login_at)
                : row.email_verified
                  ? "Never"
                  : "Email not confirmed",
          },
          {
            header: "",
            className: "text-right",
            cell: (row) =>
              !row.is_platform_admin && (
                <Button
                  size="sm"
                  variant="secondary"
                  aria-label={`${row.disabled ? "Enable" : "Disable"} ${row.email}`}
                  onClick={() => setChosen(row)}
                >
                  {row.disabled ? "Enable" : "Disable"}
                </Button>
              ),
          },
        ]}
      />
      {chosen && (
        <ChangeDialog
          title={`${chosen.disabled ? "Enable" : "Disable"} ${chosen.email}?`}
          description={
            chosen.disabled
              ? "The person can sign in again."
              : "The person is signed out everywhere and cannot sign in, in any organization."
          }
          confirm={chosen.disabled ? "Enable account" : "Disable account"}
          danger={!chosen.disabled}
          askReason="staff"
          onClose={() => setChosen(null)}
          change={(reason) => ({
            method: "PATCH",
            path: `/users/${chosen.id}`,
            body: { disabled: !chosen.disabled, reason },
            message: chosen.disabled ? "Account enabled" : "Account disabled",
          })}
        />
      )}
    </>
  );
}
