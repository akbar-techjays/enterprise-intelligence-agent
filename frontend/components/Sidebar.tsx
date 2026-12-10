"use client";

import { Activity, Boxes, Check, ChevronsUpDown, ClipboardCheck, Layers, MessageSquare, PanelLeftClose, SquarePen, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useChat } from "./ChatContext";
import { Logo } from "./Logo";
import { shortProject, useUser } from "./UserContext";

export function accessLabel(projects?: string[]) {
  if (!projects) return "";
  if (!projects.length) return "Company policies only";
  return projects.length === 1 ? `Policies + ${shortProject(projects[0])}` : `Policies + ${projects.length} projects`;
}

export function initials(name: string) {
  return name
    .split(/[\s@.]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]!.toUpperCase())
    .join("");
}

const AVATAR = ["bg-indigo-500", "bg-emerald-500", "bg-amber-500", "bg-rose-500", "bg-sky-500", "bg-violet-500"];
function avatarColor(email: string) {
  let h = 0;
  for (const ch of email) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return AVATAR[h % AVATAR.length];
}

export function Avatar({ name, email, size = "h-8 w-8 text-xs" }: { name: string; email: string; size?: string }) {
  return <span className={`grid shrink-0 place-items-center rounded-full font-semibold text-white ${size} ${avatarColor(email)}`}>{initials(name)}</span>;
}

function Status() {
  const { health, apiDown } = useUser();
  const s = apiDown
    ? { dot: "bg-rose-500", text: "Agent offline", tip: "Start it with ./scripts/dev.sh" }
    : !health
      ? { dot: "bg-zinc-400", text: "Connecting…", tip: "" }
      : !health.index_ready
        ? { dot: "bg-amber-500", text: "No data indexed", tip: "Run the indexer" }
        : health.llm_configured
          ? { dot: "bg-emerald-500", text: "AI ready", tip: `${health.llm_provider} · ${health.llm_model}` }
          : { dot: "bg-amber-500", text: "Basic mode", tip: "No AI model configured: keyword search and rules only" };
  return (
    <div className="flex items-center gap-2 px-2 text-xs text-zinc-500" title={s.tip}>
      <span className="relative flex h-2 w-2">
        {s.dot === "bg-emerald-500" && <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-50" />}
        <span className={`relative inline-flex h-2 w-2 rounded-full ${s.dot}`} />
      </span>
      {s.text}
    </div>
  );
}

function AccountMenu() {
  const { user, setUser, users, currentUser } = useUser();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);
  const name = currentUser?.name ?? user;

  return (
    <div ref={ref} className="relative">
      {open && (
        <div className="absolute bottom-full left-0 right-0 mb-2 overflow-hidden rounded-xl border border-zinc-200 bg-white p-1 shadow-lg dark:border-zinc-800 dark:bg-zinc-900">
          <div className="px-2.5 pb-1 pt-2 text-[11px] font-medium uppercase tracking-wide text-zinc-400">Switch demo user</div>
          {users.map((u) => (
            <button
              key={u.email}
              onClick={() => {
                setUser(u.email);
                setOpen(false);
              }}
              className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left hover:bg-zinc-100 dark:hover:bg-zinc-800"
            >
              <Avatar name={u.name ?? u.email} email={u.email} size="h-7 w-7 text-[11px]" />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium">{u.name ?? u.email}</span>
                <span className="block truncate text-xs text-zinc-500">{accessLabel(u.projects)}</span>
              </span>
              {u.email === user && <Check className="h-4 w-4 text-indigo-600" />}
            </button>
          ))}
          <p className="border-t border-zinc-100 px-2.5 py-2 text-[11px] leading-snug text-zinc-400 dark:border-zinc-800">
            Each user sees different projects. Use this to check access rules.
          </p>
        </div>
      )}
      <button
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="flex w-full items-center gap-2.5 rounded-xl p-2 text-left hover:bg-zinc-200/60 dark:hover:bg-zinc-800"
      >
        <Avatar name={name} email={user} />
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-medium">{name}</span>
          <span className="block truncate text-xs text-zinc-500">{accessLabel(currentUser?.projects)}</span>
        </span>
        <ChevronsUpDown className="h-4 w-4 text-zinc-400" />
      </button>
    </div>
  );
}

function ago(ts: number) {
  const m = Math.round((Date.now() - ts) / 60000);
  if (m < 1) return "now";
  if (m < 60) return `${m}m`;
  const h = Math.round(m / 60);
  return h < 24 ? `${h}h` : `${Math.round(h / 24)}d`;
}

/** Reviews waiting for this user as a project owner; refreshed on user change, navigation and every 30s. */
function useWaitingReviews() {
  const { user } = useUser();
  const pathname = usePathname();
  const [count, setCount] = useState(0);
  useEffect(() => {
    const load = () =>
      api
        .reviews(user)
        .then((l) => setCount(l.items.filter((i) => i.to_review && i.status === "pending").length))
        .catch(() => setCount(0));
    load();
    const t = setInterval(load, 30000);
    return () => clearInterval(t);
  }, [user, pathname]);
  return count;
}

export function Sidebar({ onClose }: { onClose?: () => void }) {
  const pathname = usePathname();
  const router = useRouter();
  const { chats, active, newChat, openChat, deleteChat } = useChat();
  const waiting = useWaitingReviews();
  const nav = [
    { href: "/", label: "Ask", icon: MessageSquare, badge: 0 },
    { href: "/discover", label: "Find reusable work", icon: Layers, badge: 0 },
    { href: "/systems", label: "Systems", icon: Boxes, badge: 0 },
    { href: "/reviews", label: "Reuse reviews", icon: ClipboardCheck, badge: waiting },
    { href: "/runs", label: "Run log", icon: Activity, badge: 0 },
  ];

  return (
    <div className="flex h-full flex-col gap-1 p-3">
      <div className="flex items-center justify-between px-1.5 pb-3 pt-1">
        <Link href="/" className="flex items-center gap-2.5" onClick={onClose}>
          <Logo />
          <span className="leading-tight">
            <span className="block text-[15px] font-semibold tracking-tight">Northwind</span>
            <span className="block text-[11px] text-zinc-500">Knowledge Agent</span>
          </span>
        </Link>
        {onClose && (
          <button onClick={onClose} className="rounded-lg p-1.5 text-zinc-500 hover:bg-zinc-200/60 dark:hover:bg-zinc-800" aria-label="Close menu">
            <PanelLeftClose className="h-5 w-5" />
          </button>
        )}
      </div>

      <button
        onClick={() => {
          newChat();
          router.push("/");
          onClose?.();
        }}
        className="mb-2 flex items-center gap-2 rounded-xl border border-zinc-200 bg-white px-3 py-2 text-sm font-medium shadow-sm hover:border-zinc-300 hover:bg-zinc-50 dark:border-zinc-800 dark:bg-zinc-900 dark:hover:bg-zinc-800"
      >
        <SquarePen className="h-4 w-4" /> New question
      </button>

      <nav className="space-y-0.5" aria-label="Main">
        {nav.map((n) => {
          const on = pathname === n.href;
          return (
            <Link
              key={n.href}
              href={n.href}
              onClick={onClose}
              aria-current={on ? "page" : undefined}
              className={`flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm ${
                on ? "bg-zinc-200/70 font-medium text-zinc-900 dark:bg-zinc-800 dark:text-zinc-50" : "text-zinc-600 hover:bg-zinc-200/50 dark:text-zinc-400 dark:hover:bg-zinc-800/60"
              }`}
            >
              <n.icon className="h-4 w-4" />
              <span className="flex-1">{n.label}</span>
              {n.badge > 0 && (
                <span className="rounded-full bg-amber-500 px-1.5 text-[11px] font-semibold text-white" aria-label={`${n.badge} waiting for you`}>
                  {n.badge}
                </span>
              )}
            </Link>
          );
        })}
      </nav>

      <div className="mt-4 min-h-0 flex-1 overflow-y-auto">
        <div className="px-3 pb-1 text-[11px] font-medium uppercase tracking-wide text-zinc-400">Recent</div>
        {chats.length === 0 ? (
          <p className="px-3 py-1 text-xs text-zinc-400">Your questions will show up here.</p>
        ) : (
          <ul className="space-y-0.5">
            {chats.map((c) => {
              const on = active?.id === c.id && pathname === "/";
              return (
                <li key={c.id} className="group relative">
                  <button
                    onClick={() => {
                      openChat(c.id);
                      router.push("/");
                      onClose?.();
                    }}
                    className={`flex w-full items-center gap-2 rounded-lg py-1.5 pl-3 pr-8 text-left text-[13px] ${
                      on ? "bg-zinc-200/70 text-zinc-900 dark:bg-zinc-800 dark:text-zinc-50" : "text-zinc-600 hover:bg-zinc-200/50 dark:text-zinc-400 dark:hover:bg-zinc-800/60"
                    }`}
                    title={c.title}
                  >
                    <span className="min-w-0 flex-1 truncate">{c.title}</span>
                    <span className="text-[10px] text-zinc-400 group-hover:hidden">{ago(c.updated)}</span>
                  </button>
                  <button
                    onClick={() => deleteChat(c.id)}
                    className="absolute right-1.5 top-1/2 hidden -translate-y-1/2 rounded p-1 text-zinc-400 hover:text-rose-600 group-hover:block"
                    aria-label={`Delete "${c.title}"`}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </div>

      <div className="space-y-2 border-t border-zinc-200 pt-3 dark:border-zinc-800">
        <Status />
        <AccountMenu />
      </div>
    </div>
  );
}
