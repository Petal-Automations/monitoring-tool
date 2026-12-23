"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { EyeOff } from "lucide-react";
import { useState } from "react";

import { api, type Schemas, type Screenshot, type ScreenshotPage } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import { formatTime } from "@/lib/time";
import { useOrgQuery } from "@/lib/use-org";
import { DeleteButton } from "./delete-button";
import { LoadState } from "./load-state";
import { Button } from "./ui/button";
import { Dialog } from "./ui/dialog";
import { Notice } from "./ui/feedback";

type Path = "/screenshots" | "/employee/screenshots";
type Props = {
  path: Path;
  data: ScreenshotPage;
  onPage: (page: number) => void;
  byHour?: boolean;
  canDelete?: boolean;
};

/** Asks for addresses that work for one minute. The server writes each one into the access history. */
function useOpen(path: Path) {
  const orgId = useSession().org.organization_id;
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (ids: string[]) => {
      const opened = await api<Schemas["OpenOut"]>(`${path}/open`, {
        method: "POST",
        orgId,
        body: { ids },
      });
      return new Map(opened.images.map((image) => [image.id, image.url]));
    },
    onSuccess: (_, ids) =>
      Promise.all(
        ids.map((id) => queryClient.invalidateQueries({ queryKey: [orgId, `${path}/${id}`] })),
      ),
  });
}

/**
 * Pictures of one page of results. They stay closed until someone asks for them, so that the access
 * history says who really looked.
 */
export function Gallery({ path, data, onPage, byHour, canDelete }: Props) {
  const open = useOpen(path);
  const [selected, setSelected] = useState<Screenshot | null>(null);
  const zone = data.timezone;
  const groups = new Map<string, Screenshot[]>();
  for (const shot of data.items) {
    const hour = byHour ? `${formatTime(shot.taken_at, zone).slice(0, 2)}:00` : "";
    groups.set(hour, [...(groups.get(hour) ?? []), shot]);
  }
  const pages = Math.ceil(data.total / data.page_size);
  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap items-center gap-3">
        <Button
          disabled={open.isPending || open.isSuccess}
          onClick={() => open.mutate(data.items.map((shot) => shot.id))}
        >
          Show {data.items.length === 1 ? "this picture" : `these ${data.items.length} pictures`}
        </Button>
        <p className="text-sm text-muted">
          Whoever opens a picture appears in its access history, which the employee can see.
        </p>
      </div>
      {open.isError && <Notice tone="danger">{open.error.message}</Notice>}
      {[...groups].map(([hour, shots]) => (
        <section key={hour} aria-label={hour || "Pictures"}>
          {hour && <h2 className="mb-2 font-semibold tabular-nums">{hour}</h2>}
          <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {shots.map((shot) => (
              <li key={shot.id}>
                <button
                  type="button"
                  className="grid w-full gap-2 rounded-xl border border-line bg-surface p-2 text-left shadow-card transition-[border-color,box-shadow] hover:border-brand hover:shadow-float"
                  aria-label={`Open the picture of ${shot.employee_name} at ${formatTime(shot.taken_at, zone)}`}
                  onClick={() => setSelected(shot)}
                >
                  <Picture shot={shot} url={open.data?.get(shot.id)} />
                  <span className="px-1 pb-1">
                    <span className="flex justify-between gap-2 font-medium">
                      <span className="truncate">{shot.employee_name}</span>
                      <span className="tabular-nums">{formatTime(shot.taken_at, zone)}</span>
                    </span>
                    <span className="block truncate text-sm text-muted">
                      {[shot.program, shot.device_name].filter(Boolean).join(", ")}
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      ))}
      {pages > 1 && (
        <nav aria-label="Screenshot pages" className="flex items-center justify-between gap-3">
          <span className="text-sm tabular-nums text-muted">
            Page {data.page} of {pages}, {data.total} pictures
          </span>
          <span className="flex gap-2">
            <Button
              size="sm"
              variant="secondary"
              disabled={data.page <= 1}
              onClick={() => onPage(data.page - 1)}
            >
              Previous
            </Button>
            <Button
              size="sm"
              variant="secondary"
              disabled={data.page >= pages}
              onClick={() => onPage(data.page + 1)}
            >
              Next
            </Button>
          </span>
        </nav>
      )}
      {selected && (
        <Dialog
          open
          wide
          onOpenChange={(isOpen) => !isOpen && setSelected(null)}
          title={`${selected.employee_name}, ${formatDateTime(selected.taken_at, zone)}`}
          description={`Times are in ${zone}.`}
        >
          <Details
            path={path}
            shot={selected}
            zone={zone}
            canDelete={canDelete}
            onDeleted={() => setSelected(null)}
          />
        </Dialog>
      )}
    </div>
  );
}

function Picture({ shot, url }: { shot: Screenshot; url?: string }) {
  const [failed, setFailed] = useState(false);
  if (url && !failed) {
    return (
      // The address is signed and lasts one minute, so an image service could not keep it anyway.
      // eslint-disable-next-line @next/next/no-img-element
      <img
        src={url}
        alt={`Screens of ${shot.employee_name}`}
        width={shot.width}
        height={shot.height}
        className="h-auto w-full rounded-lg"
        onError={() => setFailed(true)}
      />
    );
  }
  return (
    <span
      className="grid place-content-center justify-items-center gap-2 rounded-lg bg-sunken text-sm text-muted"
      style={{ aspectRatio: `${shot.width} / ${shot.height}` }}
    >
      <EyeOff className="size-6 opacity-60" strokeWidth={1.5} aria-hidden />
      {failed ? "This picture could not be loaded." : "Not opened"}
    </span>
  );
}

function Details(props: {
  path: Path;
  shot: Screenshot;
  zone: string;
  canDelete?: boolean;
  onDeleted: () => void;
}) {
  const { path, shot, zone } = props;
  const open = useOpen(path);
  const url = open.data?.get(shot.id);
  return (
    <div className="grid gap-5">
      {open.isError && <Notice tone="danger">{open.error.message}</Notice>}
      <Picture shot={shot} url={url} />
      <div className="flex flex-wrap gap-3">
        {!url && (
          <Button disabled={open.isPending} onClick={() => open.mutate([shot.id])}>
            Show this picture
          </Button>
        )}
        {props.canDelete && (
          <DeleteButton
            path={`/screenshots/${shot.id}`}
            label="Delete this picture"
            message="Picture deleted"
            onDone={props.onDeleted}
          />
        )}
      </div>
      <div className="grid gap-6 sm:grid-cols-2">
        <dl className="grid grid-cols-[auto_1fr] content-start gap-x-6 gap-y-1">
          {[
            ["Computer", shot.device_name],
            ["Program in front", shot.program ?? "Not recorded"],
            ["Size", `${shot.width} × ${shot.height}, ${Math.ceil(shot.size_bytes / 1024)} KB`],
            ["Will be deleted", formatDateTime(shot.expires_at, zone)],
          ].map(([label, value]) => (
            <div key={label} className="contents">
              <dt className="text-muted">{label}</dt>
              <dd className="[overflow-wrap:anywhere]">{value}</dd>
            </div>
          ))}
        </dl>
        <Views path={`${path}/${shot.id}`} zone={zone} />
      </div>
    </div>
  );
}

function Views({ path, zone }: { path: string; zone: string }) {
  const detail = useOrgQuery<Schemas["ScreenshotDetail"]>(path);
  return (
    <section aria-label="Access history">
      <h3 className="font-semibold">Access history</h3>
      <LoadState query={detail}>
        {({ views }) =>
          views.length === 0 ? (
            <p className="mt-1 text-muted">Nobody has opened this picture.</p>
          ) : (
            <ul className="mt-1 grid gap-1">
              {views.map((view, i) => (
                <li key={i} className="flex flex-wrap justify-between gap-x-4">
                  <span>{view.viewer_name ?? "Someone who left"}</span>
                  <span className="tabular-nums text-muted">
                    {formatDateTime(view.viewed_at, zone)}
                  </span>
                </li>
              ))}
            </ul>
          )
        }
      </LoadState>
    </section>
  );
}
