"use client";

import { z } from "zod";

import { ApiForm } from "@/components/auth-form";
import { DeleteButton } from "@/components/delete-button";
import { LoadState } from "@/components/load-state";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { controlStyles, SelectField, TextField } from "@/components/ui/field";
import type { Category, CategoryRule } from "@/lib/api";
import { useOrgAction, useOrgChange, useOrgQuery } from "@/lib/use-org";
import { cn } from "@/lib/utils";

export const RATINGS: Record<Category["rating"], string> = {
  work: "Work",
  neutral: "Neutral",
  other: "Not work",
};

const ratingOptions = Object.entries(RATINGS).map(([value, label]) => (
  <option key={value} value={value}>
    {label}
  </option>
));

const categorySchema = z.object({
  name: z.string().trim().min(1, "Enter a name").max(60),
  rating: z.enum(["work", "neutral", "other"]),
});

const ruleSchema = z.object({
  kind: z.enum(["application", "website"]),
  name: z.string().trim().min(1, "Enter a program or domain").max(253),
  category_id: z.string().min(1, "Choose a category"),
});

export function CategoriesDialog(props: { categories: Category[]; onClose: () => void }) {
  const rules = useOrgQuery<CategoryRule[]>("/categories/rules");
  const change = useOrgChange();
  const act = useOrgAction();
  return (
    <Dialog
      open
      wide
      onOpenChange={props.onClose}
      title="Categories"
      description="Changes apply to past days as well. A category describes the program or website, not the person who uses it."
    >
      <div className="grid gap-8 lg:grid-cols-2">
        <section aria-label="Categories" className="grid content-start gap-5">
          <ul className="grid gap-2">
            {props.categories.map((c) => (
              <li key={c.id} className="flex items-center gap-2">
                <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">{c.name}</span>
                <select
                  aria-label={`Meaning of ${c.name}`}
                  className={cn(controlStyles, "h-8 w-28 px-2 text-sm")}
                  value={c.rating}
                  disabled={act.isPending}
                  onChange={(event) =>
                    act.mutate({
                      method: "PATCH",
                      path: `/categories/${c.id}`,
                      body: { rating: event.target.value },
                      message: "Category changed",
                    })
                  }
                >
                  {ratingOptions}
                </select>
                <DeleteButton
                  path={`/categories/${c.id}`}
                  label={`Delete ${c.name}`}
                  message="Category deleted"
                />
              </li>
            ))}
          </ul>
          <ApiForm
            schema={categorySchema}
            defaults={{ name: "", rating: "work" }}
            submitLabel="Add category"
            onSubmit={async (body, form) => {
              await change({ method: "POST", path: "/categories", body }, "Category added");
              form.reset();
            }}
          >
            {(form, error) => (
              <div className="grid grid-cols-[1fr_8rem] items-start gap-3">
                <TextField label="New category" error={error("name")} {...form.register("name")} />
                <SelectField label="Meaning" {...form.register("rating")}>
                  {ratingOptions}
                </SelectField>
              </div>
            )}
          </ApiForm>
        </section>
        <section aria-label="Programs and websites" className="grid content-start gap-5">
          <ApiForm
            schema={ruleSchema}
            defaults={{ kind: "website", name: "", category_id: "" }}
            submitLabel="Add"
            onSubmit={async (body, form) => {
              await change(
                { method: "POST", path: "/categories/rules", body },
                `${body.name} added`,
              );
              form.resetField("name");
            }}
          >
            {(form, error) => (
              <div className="grid grid-cols-2 items-start gap-3">
                <SelectField label="Kind" {...form.register("kind")}>
                  <option value="website">Website</option>
                  <option value="application">Program</option>
                </SelectField>
                <SelectField
                  label="Category"
                  error={error("category_id")}
                  {...form.register("category_id")}
                >
                  <option value="">Choose</option>
                  {props.categories.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </SelectField>
                <div className="col-span-2">
                  <TextField
                    label="Name"
                    placeholder="example.com"
                    hint="A domain includes its subdomains. A program needs its full name as shown on the page."
                    error={error("name")}
                    {...form.register("name")}
                  />
                </div>
              </div>
            )}
          </ApiForm>
          <LoadState query={rules}>
            {(rows) => (
              <ul className="grid max-h-72 gap-2 overflow-y-auto" tabIndex={0}>
                {rows.map((rule) => (
                  <li key={rule.id} className="flex items-center gap-3">
                    <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">
                      {rule.name}
                      <span className="block text-sm text-muted">
                        {props.categories.find((c) => c.id === rule.category_id)?.name}
                      </span>
                    </span>
                    <Button
                      size="sm"
                      variant="secondary"
                      aria-label={`Remove ${rule.name}`}
                      disabled={act.isPending}
                      onClick={() =>
                        act.mutate({
                          method: "POST",
                          path: "/categories/rules",
                          body: { kind: rule.kind, name: rule.name, category_id: null },
                          message: `${rule.name} removed`,
                        })
                      }
                    >
                      Remove
                    </Button>
                  </li>
                ))}
              </ul>
            )}
          </LoadState>
        </section>
      </div>
    </Dialog>
  );
}
