import type { SupportAccess } from "@/lib/api";
import { formatDateTime } from "@/lib/format";

export function supportStatus(access: SupportAccess) {
  if (access.status === "waiting") return "Waiting for an answer";
  if (access.status === "open") return `Open until ${formatDateTime(access.expires_at ?? "")}`;
  return "Ended";
}
