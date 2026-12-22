"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { api } from "./api";
import { useSession } from "./session";

/** Loads a list or record of the current organization. */
export function useOrgQuery<T>(path: string, query?: Record<string, string | number>) {
  const orgId = useSession().org.organization_id;
  return useQuery({
    queryKey: [orgId, path, query],
    queryFn: () => api<T>(path, { orgId, query }),
  });
}

export type Change = { method: "POST" | "PATCH" | "DELETE"; path: string; body?: unknown };

/** Changes something in the current organization and reloads what is on screen. */
export function useOrgChange() {
  const orgId = useSession().org.organization_id;
  const queryClient = useQueryClient();
  return async ({ method, path, body }: Change, message: string) => {
    await api(path, { method, orgId, body });
    await queryClient.invalidateQueries({ queryKey: [orgId] });
    toast.success(message);
  };
}

/** The same, for a button that has no form to show an error in. */
export function useOrgAction(onDone?: () => void) {
  const change = useOrgChange();
  return useMutation({
    mutationFn: ({ message, ...request }: Change & { message: string }) => change(request, message),
    onSuccess: onDone,
    onError: (error) => toast.error(error.message),
  });
}

/** The API uses null for "not set", and a form control uses an empty string. */
export function blankToNull<T extends Record<string, unknown>>(values: T) {
  return Object.fromEntries(
    Object.entries(values).map(([key, value]) => [key, value === "" ? null : value]),
  );
}
