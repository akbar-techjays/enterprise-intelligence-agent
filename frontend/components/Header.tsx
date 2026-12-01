"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useUser } from "./UserContext";

const NAV = [
  { href: "/", label: "Assistant" },
  { href: "/discover", label: "Feature Discovery" },
];

export function Header() {
  const pathname = usePathname();
  const { user, setUser, users, projects } = useUser();
  const options = users.length ? users : [{ email: user, role: "" }];
  return (
    <header className="sticky top-0 z-20 border-b border-zinc-200 bg-white/90 backdrop-blur dark:border-zinc-800 dark:bg-zinc-950/90">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3">
        <div className="font-semibold tracking-tight">Northwind Knowledge Agent</div>
        <nav className="flex gap-1">
          {NAV.map((n) => (
            <Link
              key={n.href}
              href={n.href}
              className={`rounded-md px-3 py-1.5 text-sm ${
                pathname === n.href
                  ? "bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900"
                  : "text-zinc-600 hover:bg-zinc-100 dark:text-zinc-400 dark:hover:bg-zinc-800"
              }`}
            >
              {n.label}
            </Link>
          ))}
        </nav>
        <div className="ml-auto flex items-center gap-2 text-sm">
          <label htmlFor="user" className="text-zinc-500">
            Signed in as
          </label>
          <select
            id="user"
            value={user}
            onChange={(e) => setUser(e.target.value)}
            className="rounded-md border border-zinc-300 bg-white px-2 py-1 text-sm dark:border-zinc-700 dark:bg-zinc-900"
          >
            {options.map((u) => (
              <option key={u.email} value={u.email}>
                {u.email}
              </option>
            ))}
          </select>
          <span className="hidden text-xs text-zinc-500 sm:inline" title="Projects this user can read">
            {projects.length ? projects.map((p) => p.id.replace("project-", "").toUpperCase()).join(" · ") : "policies only"}
          </span>
        </div>
      </div>
    </header>
  );
}
