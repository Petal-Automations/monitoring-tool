"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { api } from "./api";
import type { Change } from "./use-org";

type Query = Record<string, string | number | undefined>;

/** Loads something of the platform's own area, which belongs to no organization. */
export function usePlatformQuery<T>(path: string, query?: Query) {
  return useQuery({
    queryKey: ["platform", path, query],
    queryFn: () => api<T>(`/admin${path}`, { query }),
    placeholderData: keepPreviousData,
  });
}

export function usePlatformChange(onDone: () => void) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ method, path, body, message }: Change & { message: string }) => {
      await api(`/admin${path}`, { method, body });
      await queryClient.invalidateQueries({ queryKey: ["platform"] });
      toast.success(message);
    },
    onSuccess: onDone,
  });
}
