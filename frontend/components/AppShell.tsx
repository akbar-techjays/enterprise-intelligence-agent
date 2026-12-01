"use client";

import { Menu } from "lucide-react";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { Logo } from "./Logo";
import { Sidebar } from "./Sidebar";
import { useUser } from "./UserContext";

export function AppShell({ children }: { children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  const pathname = usePathname();
  const { apiDown } = useUser();
  useEffect(() => setOpen(false), [pathname]);

  return (
    <div className="flex h-dvh overflow-hidden">
      <aside className="hidden w-72 shrink-0 border-r border-zinc-200 bg-sidebar lg:block dark:border-zinc-800">
        <Sidebar />
      </aside>

      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-black/40" onClick={() => setOpen(false)} />
          <aside className="fade-up absolute inset-y-0 left-0 w-[85%] max-w-xs bg-sidebar shadow-xl">
            <Sidebar onClose={() => setOpen(false)} />
          </aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center gap-3 border-b border-zinc-200 px-4 py-2.5 lg:hidden dark:border-zinc-800">
          <button onClick={() => setOpen(true)} className="-ml-1 rounded-lg p-1.5 hover:bg-zinc-100 dark:hover:bg-zinc-800" aria-label="Open menu">
            <Menu className="h-5 w-5" />
          </button>
          <Logo className="h-7 w-7" />
          <span className="font-semibold tracking-tight">Northwind Knowledge</span>
        </header>
        {apiDown && (
          <div className="border-b border-rose-200 bg-rose-50 px-4 py-2 text-center text-sm text-rose-800 dark:border-rose-900 dark:bg-rose-950 dark:text-rose-200">
            Can&apos;t reach the agent. Start it with <code className="font-mono">./scripts/dev.sh</code>; this page reconnects on its own.
          </div>
        )}
        <main id="main" className="relative min-h-0 flex-1 overflow-y-auto">
          {children}
        </main>
      </div>
    </div>
  );
}
