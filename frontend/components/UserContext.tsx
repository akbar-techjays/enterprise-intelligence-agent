"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { DevUser, Health, Project } from "@/lib/types";

const DEFAULT_USER = "engineer@northwind.example";
const KEY = "eia.user";

type Ctx = {
  user: string;
  setUser: (email: string) => void;
  users: DevUser[];
  currentUser: DevUser | undefined;
  projects: Project[];
  projectName: (slug?: string | null) => string;
  health: Health | null;
  apiDown: boolean;
};

const UserContext = createContext<Ctx | null>(null);

const KNOWN_NAMES: Record<string, string> = {
  "project-a": "Customer Notification Platform",
  "project-b": "E-commerce Platform",
  "project-c": "HR Platform",
};

/** A project's display name. Users see names, never internal ids such as "project-a". */
export function shortProject(slug?: string | null): string {
  if (!slug) return "";
  return KNOWN_NAMES[slug] ?? slug.replace(/^(project-|gh-)/, "").replace(/[-_]/g, " ");
}

export function UserProvider({ children }: { children: React.ReactNode }) {
  const [user, setUserState] = useState(DEFAULT_USER);
  const [users, setUsers] = useState<DevUser[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [health, setHealth] = useState<Health | null>(null);
  const [apiDown, setApiDown] = useState(false);

  useEffect(() => {
    try {
      const saved = localStorage.getItem(KEY);
      if (saved) setUserState(saved);
    } catch {}
    const check = () =>
      api
        .health()
        .then((h) => {
          setHealth(h);
          setApiDown(false);
        })
        .catch(() => setApiDown(true));
    check();
    api.users().then(setUsers).catch(() => setUsers([]));
    const t = setInterval(check, 15000);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {
    api.projects(user).then(setProjects).catch(() => setProjects([]));
  }, [user, apiDown]);

  const setUser = (email: string) => {
    setUserState(email);
    try {
      localStorage.setItem(KEY, email);
    } catch {}
  };

  const projectName = useCallback(
    (slug?: string | null) => {
      if (!slug) return "";
      return projects.find((p) => p.id === slug)?.name ?? shortProject(slug);
    },
    [projects],
  );

  return (
    <UserContext.Provider
      value={{ user, setUser, users, currentUser: users.find((u) => u.email === user), projects, projectName, health, apiDown }}
    >
      {children}
    </UserContext.Provider>
  );
}

export function useUser(): Ctx {
  const ctx = useContext(UserContext);
  if (!ctx) throw new Error("useUser must be used inside UserProvider");
  return ctx;
}
