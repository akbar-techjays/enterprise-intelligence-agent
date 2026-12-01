"use client";

import { createContext, useContext, useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { DevUser, Project } from "@/lib/types";

const DEFAULT_USER = "engineer@northwind.example";
const KEY = "eia.user";

type Ctx = {
  user: string;
  setUser: (email: string) => void;
  users: DevUser[];
  projects: Project[];
  projectsError: string | null;
};

const UserContext = createContext<Ctx | null>(null);

export function UserProvider({ children }: { children: React.ReactNode }) {
  const [user, setUserState] = useState(DEFAULT_USER);
  const [users, setUsers] = useState<DevUser[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectsError, setProjectsError] = useState<string | null>(null);

  useEffect(() => {
    try {
      const saved = localStorage.getItem(KEY);
      if (saved) setUserState(saved);
    } catch {}
    api.users().then(setUsers).catch(() => setUsers([]));
  }, []);

  useEffect(() => {
    setProjectsError(null);
    api
      .projects(user)
      .then(setProjects)
      .catch((e: Error) => {
        setProjects([]);
        setProjectsError(e.message);
      });
  }, [user]);

  const setUser = (email: string) => {
    setUserState(email);
    try {
      localStorage.setItem(KEY, email);
    } catch {}
  };

  return (
    <UserContext.Provider value={{ user, setUser, users, projects, projectsError }}>{children}</UserContext.Provider>
  );
}

export function useUser(): Ctx {
  const ctx = useContext(UserContext);
  if (!ctx) throw new Error("useUser must be used inside UserProvider");
  return ctx;
}
