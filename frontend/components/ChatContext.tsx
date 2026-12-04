"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { AgentResponse, StepEvent } from "@/lib/types";
import { useUser } from "./UserContext";

export type Turn = {
  id: number;
  question: string;
  project: string;
  steps: StepEvent[];
  res?: AgentResponse;
  error?: string;
  running: boolean;
};

export type Chat = { id: number; title: string; updated: number; turns: Turn[] };

type Ctx = {
  chats: Chat[];
  active: Chat | null;
  running: boolean;
  ask: (question: string, project: string) => void;
  stop: () => void;
  newChat: () => void;
  openChat: (id: number) => void;
  deleteChat: (id: number) => void;
};

const ChatContext = createContext<Ctx | null>(null);
const MAX_CHATS = 30;
const storeKey = (user: string) => `eia.chats.${user}`;

function load(user: string): Chat[] {
  try {
    const raw = localStorage.getItem(storeKey(user));
    const chats = raw ? (JSON.parse(raw) as Chat[]) : [];
    // A run interrupted by a reload can't resume; mark it so it doesn't spin forever.
    return chats.map((c) => ({
      ...c,
      turns: c.turns.map((t) => (t.running ? { ...t, running: false, error: t.error ?? "Interrupted before it finished." } : t)),
    }));
  } catch {
    return [];
  }
}

function save(user: string, chats: Chat[]) {
  try {
    localStorage.setItem(storeKey(user), JSON.stringify(chats.slice(0, MAX_CHATS)));
  } catch {
    // Storage full or blocked: history just won't survive a reload.
  }
}

/** Conversations live above the pages so a running answer survives switching tabs. */
export function ChatProvider({ children }: { children: React.ReactNode }) {
  const { user } = useUser();
  const [chats, setChats] = useState<Chat[]>([]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [loadedFor, setLoadedFor] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    abortRef.current?.abort();
    setChats(load(user));
    setActiveId(null);
    setLoadedFor(user);
  }, [user]);

  useEffect(() => {
    if (loadedFor === user) save(user, chats);
  }, [chats, user, loadedFor]);

  const running = chats.some((c) => c.turns.some((t) => t.running));
  const active = chats.find((c) => c.id === activeId) ?? null;

  const patchTurn = useCallback((chatId: number, turnId: number, patch: (t: Turn) => Partial<Turn>) => {
    setChats((cs) =>
      cs.map((c) =>
        c.id === chatId ? { ...c, updated: Date.now(), turns: c.turns.map((t) => (t.id === turnId ? { ...t, ...patch(t) } : t)) } : c,
      ),
    );
  }, []);

  const ask = useCallback(
    async (question: string, project: string) => {
      const q = question.trim();
      if (!q || running) return;
      const turn: Turn = { id: Date.now(), question: q, project, steps: [], running: true };
      let chatId = activeId;
      if (chatId === null || !chats.some((c) => c.id === chatId)) {
        chatId = turn.id;
        setChats((cs) => [{ id: chatId!, title: q, updated: Date.now(), turns: [turn] }, ...cs]);
        setActiveId(chatId);
      } else {
        const id = chatId;
        setChats((cs) => {
          const c = cs.find((x) => x.id === id)!;
          return [{ ...c, updated: Date.now(), turns: [...c.turns, turn] }, ...cs.filter((x) => x.id !== id)];
        });
      }
      const ctrl = new AbortController();
      abortRef.current = ctrl;
      try {
        const res = await api.ask(user, q, project || undefined, (s) => patchTurn(chatId!, turn.id, (t) => ({ steps: [...t.steps, s] })), ctrl.signal, `chat-${chatId}`);
        patchTurn(chatId, turn.id, () => ({ res, running: false }));
      } catch (e) {
        const aborted = (e as Error).name === "AbortError";
        patchTurn(chatId, turn.id, () => ({ error: aborted ? "Stopped." : (e as Error).message, running: false }));
      }
    },
    [activeId, chats, running, user, patchTurn],
  );

  const value: Ctx = {
    chats,
    active,
    running,
    ask,
    stop: () => abortRef.current?.abort(),
    newChat: () => setActiveId(null),
    openChat: (id) => setActiveId(id),
    deleteChat: (id) => {
      if (chats.find((c) => c.id === id)?.turns.some((t) => t.running)) abortRef.current?.abort();
      setChats((cs) => cs.filter((c) => c.id !== id));
      if (activeId === id) setActiveId(null);
    },
  };
  return <ChatContext.Provider value={value}>{children}</ChatContext.Provider>;
}

export function useChat(): Ctx {
  const ctx = useContext(ChatContext);
  if (!ctx) throw new Error("useChat must be used inside ChatProvider");
  return ctx;
}
