"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Notice } from "@/components/ui/feedback";
import {
  api,
  ApiError,
  refreshSession,
  setAccessToken,
  type Me,
  type Membership,
  type Permission,
} from "./api";

type Session = {
  user: Me["user"];
  isStaff: boolean;
  memberships: Membership[];
  org: Membership;
  can: (permission: Permission) => boolean;
  selectOrg: (id: string) => void;
  signOut: () => Promise<void>;
};

const SessionContext = createContext<Session | null>(null);
const ORG_KEY = "wp.organization";

type Signed = { me: Me; signOut: () => Promise<void> };

/** Loads the signed-in user, or sends the visitor to the sign-in page. */
export function SignedIn({ children }: { children: (signed: Signed) => ReactNode }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const me = useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      try {
        return await api<Me>("/auth/me");
      } catch (error) {
        if (!(error instanceof ApiError) || error.status !== 401) throw error;
        if (!(await refreshSession())) return null;
        return api<Me>("/auth/me");
      }
    },
  });

  const signedOut = me.data === null;
  useEffect(() => {
    if (signedOut) router.replace("/login");
  }, [signedOut, router]);

  if (me.isError) {
    return (
      <main className="mx-auto mt-24 max-w-md px-4">
        <Notice tone="danger">{me.error.message}</Notice>
        <Button className="mt-4" onClick={() => me.refetch()}>
          Try again
        </Button>
      </main>
    );
  }
  if (!me.data) {
    return (
      <p role="status" className="mt-24 text-center text-muted">
        Loading your workspace…
      </p>
    );
  }

  async function signOut() {
    await api("/auth/logout", { method: "POST" });
    setAccessToken(null);
    queryClient.clear();
    router.replace("/login");
  }

  return children({ me: me.data, signOut });
}

export function SessionProvider({ children }: { children: ReactNode }) {
  return (
    <SignedIn>
      {(signed) => <OrganizationSession {...signed}>{children}</OrganizationSession>}
    </SignedIn>
  );
}

function OrganizationSession({ me, signOut, children }: Signed & { children: ReactNode }) {
  const { user, memberships } = me;
  // A hint for the next visit only. The server checks membership on every request.
  const [orgId, setOrgId] = useState<string | null>(() => localStorage.getItem(ORG_KEY));
  const org = memberships.find((m) => m.organization_id === orgId) ?? memberships[0];

  if (!org) {
    return (
      <main className="mx-auto mt-24 max-w-md px-4">
        <h1 className="text-xl font-semibold">You are not in an organization</h1>
        <p className="mt-2 text-muted">
          Your access may have been removed. Ask your administrator to add you again.
        </p>
        <Button className="mt-4" variant="secondary" onClick={signOut}>
          Sign out
        </Button>
      </main>
    );
  }

  return (
    <SessionContext.Provider
      value={{
        user,
        isStaff: me.is_platform_admin,
        memberships,
        org,
        can: (permission) => org.permissions.includes(permission),
        selectOrg: (id) => {
          localStorage.setItem(ORG_KEY, id);
          setOrgId(id);
        },
        signOut,
      }}
    >
      {children}
    </SessionContext.Provider>
  );
}

export function useSession(): Session {
  const session = useContext(SessionContext);
  if (!session) throw new Error("useSession needs a SessionProvider");
  return session;
}
