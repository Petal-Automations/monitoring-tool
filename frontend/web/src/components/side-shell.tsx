"use client";

import { LogOut, Menu, X, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Dialog } from "radix-ui";
import { useEffect, useRef, useState, type ReactNode } from "react";

import { cn } from "@/lib/utils";
import { Avatar } from "./avatar";
import { Logo } from "./logo";
import { ThemeMenu } from "./theme-menu";

export type NavItem = { href: string; label: string; icon: LucideIcon };
export type NavGroup = { title?: string; items: NavItem[] };

type Props = {
  /** Name of the navigation for assistive technology. */
  label: string;
  /** The page that is current only on its own address, because all others are below it. */
  root: string;
  groups: NavGroup[];
  /** Whose data is on the screen. */
  place: ReactNode;
  person: { name: string; detail?: string };
  onSignOut: () => void;
  /** Links at the right end of the top bar. */
  tools?: ReactNode;
  children: ReactNode;
};

/** The frame of every page after sign-in: navigation at the side, or behind a button on a phone. */
export function SideShell({ children, tools, ...side }: Props) {
  const [open, setOpen] = useState(false);
  const pathname = usePathname();
  const isCurrent = (href: string) =>
    pathname === href || (href !== side.root && pathname.startsWith(`${href}/`));
  const current = side.groups.flatMap((g) => g.items).find((item) => isCurrent(item.href));
  const content = <Side {...side} isCurrent={isCurrent} onNavigate={() => setOpen(false)} />;
  return (
    <div className="lg:grid lg:min-h-dvh lg:grid-cols-[16rem_minmax(0,1fr)]">
      <aside className="hidden bg-deep text-white lg:sticky lg:top-0 lg:block lg:h-dvh">
        {content}
      </aside>
      <div className="min-w-0">
        <div className="sticky top-0 z-30 flex h-16 items-center gap-2 border-b border-line bg-canvas/85 px-4 backdrop-blur-md lg:px-8">
          <Dialog.Root open={open} onOpenChange={setOpen}>
            <Dialog.Trigger
              aria-label="Open the menu"
              className="-ml-2 grid size-10 place-items-center rounded-lg hover:bg-ink/6 lg:hidden"
            >
              <Menu className="size-5" aria-hidden />
            </Dialog.Trigger>
            <Dialog.Portal>
              <Dialog.Overlay className="fixed inset-0 z-40 bg-[#061a20]/60 lg:hidden" />
              <Dialog.Content
                aria-describedby={undefined}
                className="fixed inset-y-0 left-0 z-50 w-72 max-w-[85vw] bg-deep text-white shadow-float outline-none lg:hidden"
              >
                <Dialog.Title className="sr-only">Menu</Dialog.Title>
                {content}
                <Dialog.Close
                  aria-label="Close the menu"
                  className="absolute right-3 top-5 grid size-9 place-items-center rounded-lg text-deep-muted hover:bg-white/10 hover:text-white"
                >
                  <X className="size-5" aria-hidden />
                </Dialog.Close>
              </Dialog.Content>
            </Dialog.Portal>
          </Dialog.Root>
          <p className="min-w-0 truncate font-medium text-muted" aria-hidden>
            {current?.label}
          </p>
          <div className="ml-auto flex items-center gap-1">
            {tools}
            <ThemeMenu />
          </div>
        </div>
        {children}
      </div>
    </div>
  );
}

function Side(
  props: Omit<Props, "children" | "tools"> & {
    isCurrent: (href: string) => boolean;
    onNavigate: () => void;
  },
) {
  const { groups, person } = props;
  const nav = useRef<HTMLElement>(null);
  // On a low screen the current page can be below the end of the list.
  useEffect(() => {
    const link = nav.current?.querySelector<HTMLElement>("[aria-current]");
    if (link) nav.current!.scrollTop = link.offsetTop - nav.current!.clientHeight / 2;
  }, []);
  return (
    <div className="flex h-full flex-col [&_:focus-visible]:outline-deep-accent">
      <div className="px-5 pb-4 pt-5">
        <Logo onDeep />
        <div className="mt-4">{props.place}</div>
      </div>
      <nav
        ref={nav}
        aria-label={props.label}
        className="relative min-h-0 flex-1 overflow-y-auto px-3 pb-4 [scrollbar-color:var(--color-deep-line)_transparent] [scrollbar-width:thin]"
      >
        {groups.map((group, index) => (
          <div key={group.title ?? index} className={cn(index > 0 && "mt-4")}>
            {group.title && (
              <p className="px-3 pb-1 text-xs font-medium text-deep-muted/80">{group.title}</p>
            )}
            <ul className="grid gap-px">
              {group.items.map((item) => {
                const active = props.isCurrent(item.href);
                return (
                  <li key={item.href}>
                    <Link
                      href={item.href}
                      aria-current={active ? "page" : undefined}
                      onClick={props.onNavigate}
                      className={cn(
                        "flex items-center gap-3 rounded-lg px-3 py-2 font-medium transition-colors lg:py-1",
                        active
                          ? "bg-deep-raised text-white"
                          : "text-deep-muted hover:bg-white/5 hover:text-white",
                      )}
                    >
                      <item.icon
                        className={cn("size-[1.125rem] shrink-0", active && "text-deep-accent")}
                        aria-hidden
                      />
                      {item.label}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>
      <div className="flex items-center gap-3 border-t border-deep-line px-5 py-4">
        <Avatar name={person.name} />
        <div className="min-w-0 flex-1 text-sm">
          <p className="truncate font-medium">{person.name}</p>
          {person.detail && <p className="truncate text-deep-muted">{person.detail}</p>}
        </div>
        <button
          type="button"
          aria-label="Sign out"
          title="Sign out"
          onClick={props.onSignOut}
          className="grid size-9 shrink-0 place-items-center rounded-lg text-deep-muted transition-colors hover:bg-white/10 hover:text-white"
        >
          <LogOut className="size-[1.125rem]" aria-hidden />
        </button>
      </div>
    </div>
  );
}
