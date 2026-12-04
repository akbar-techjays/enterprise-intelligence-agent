"use client";

import { ArrowUp, Square } from "lucide-react";
import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";

export type ComposerHandle = { focus: () => void; fill: (text: string) => void };

export const Composer = forwardRef<
  ComposerHandle,
  {
    onSubmit: (text: string) => void;
    onStop: () => void;
    running: boolean;
    placeholder?: string;
    large?: boolean;
  }
>(function Composer({ onSubmit, onStop, running, placeholder, large }, ref) {
  const [text, setText] = useState("");
  const area = useRef<HTMLTextAreaElement>(null);

  useImperativeHandle(ref, () => ({
    focus: () => area.current?.focus(),
    fill: (t) => {
      setText(t);
      area.current?.focus();
    },
  }));

  // Grow with the text, up to a limit.
  useEffect(() => {
    const el = area.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 220)}px`;
  }, [text]);

  const submit = () => {
    if (!text.trim() || running) return;
    onSubmit(text);
    setText("");
  };

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
      className="rounded-2xl border border-zinc-200 bg-white shadow-[0_2px_12px_-4px_rgba(0,0,0,0.08)] transition focus-within:border-indigo-300 focus-within:shadow-[0_2px_16px_-4px_rgba(99,102,241,0.25)] dark:border-zinc-700 dark:bg-zinc-900 dark:focus-within:border-indigo-700"
    >
      <textarea
        ref={area}
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            submit();
          }
        }}
        rows={1}
        placeholder={placeholder ?? "Ask anything about policies, projects or code…"}
        className={`block w-full resize-none bg-transparent px-4 pt-3.5 text-[15px] outline-none placeholder:text-zinc-400 focus-visible:outline-none ${large ? "min-h-[64px]" : "min-h-[48px]"}`}
        aria-label="Your question"
        autoFocus
      />
      <div className="flex items-center gap-2 px-3 pb-3 pt-1">
        <div className="ml-auto flex items-center gap-3">
        <span className="hidden text-[11px] text-zinc-400 sm:inline">
          <kbd className="font-sans">Enter</kbd> to send · <kbd className="font-sans">Shift+Enter</kbd> new line
        </span>
        {running ? (
          <button
            type="button"
            onClick={onStop}
            className="grid h-9 w-9 place-items-center rounded-full bg-zinc-900 text-white hover:bg-zinc-700 dark:bg-zinc-100 dark:text-zinc-900"
            aria-label="Stop"
            title="Stop"
          >
            <Square className="h-3.5 w-3.5 fill-current" />
          </button>
        ) : (
          <button
            type="submit"
            disabled={!text.trim()}
            className="grid h-9 w-9 place-items-center rounded-full bg-indigo-600 text-white shadow-sm transition hover:bg-indigo-500 disabled:bg-zinc-200 disabled:text-zinc-400 dark:disabled:bg-zinc-800 dark:disabled:text-zinc-600"
            aria-label="Send"
            title="Send"
          >
            <ArrowUp className="h-4.5 w-4.5" strokeWidth={2.4} />
          </button>
        )}
        </div>
      </div>
    </form>
  );
});
