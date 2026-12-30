"use client";

import { useTranslations } from "next-intl";
import { useCallback, useEffect, useRef, useState, type PointerEvent } from "react";
import { INTRO_DONE, INTRO_EVENT, INTRO_KEY } from "@/lib/intro-script";

const PLAY_MS = 2900;
const LEAVE_MS = 520;

/**
 * Short welcome sequence shown over the sign-in page on a visitor's first visit (and on demand
 * with `replay`). The animation is CSS only, so it plays and ends even before hydration; the
 * pre-paint INTRO_SCRIPT hides it for returning visitors and for reduced motion. Skippable by
 * the button, a click or tap anywhere, Escape, Enter or Space. Purely presentational.
 */
export function Intro({ replay = false }: { replay?: boolean }) {
  const t = useTranslations("platform.intro");
  const ta = useTranslations("app");
  const tp = useTranslations("platform.login");
  const [state, setState] = useState<"play" | "leave" | "gone">("play");
  const logo = useRef<HTMLDivElement>(null);
  const skipButton = useRef<HTMLButtonElement>(null);
  const timers = useRef<number[]>([]);

  const finish = useCallback(() => {
    setState("gone");
    document.documentElement.classList.add(INTRO_DONE);
    window.dispatchEvent(new Event(INTRO_EVENT));
  }, []);

  const skip = useCallback(() => {
    setState((current) => (current === "play" ? "leave" : current));
    timers.current.push(window.setTimeout(finish, LEAVE_MS));
  }, [finish]);

  useEffect(() => {
    const html = document.documentElement;
    if (!replay && html.classList.contains(INTRO_DONE)) {
      setState("gone");
      return;
    }
    html.classList.remove(INTRO_DONE);
    try {
      localStorage.setItem(INTRO_KEY, "1");
    } catch {
      // Private mode: the intro may show again next time.
    }
    skipButton.current?.focus({ preventScroll: true });
    const list = timers.current;
    list.push(window.setTimeout(() => setState((s) => (s === "play" ? "leave" : s)), PLAY_MS));
    list.push(window.setTimeout(finish, PLAY_MS + LEAVE_MS));
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" || event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        skip();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      list.forEach(window.clearTimeout);
      list.length = 0;
    };
  }, [replay, finish, skip]);

  // The logo tilts toward the pointer (or finger), a small parallax that confirms interactivity.
  const tilt = (event: PointerEvent<HTMLDivElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    const x = (event.clientX - box.left) / box.width - 0.5;
    const y = (event.clientY - box.top) / box.height - 0.5;
    logo.current?.style.setProperty("--ry", `${(x * 34).toFixed(1)}deg`);
    logo.current?.style.setProperty("--rx", `${(-y * 26).toFixed(1)}deg`);
  };

  if (state === "gone") return null;
  const words = ta("name").split(" ");
  return (
    <div className="intro" data-state={state} role="dialog" aria-modal="true" aria-label={t("label")} onClick={skip} onPointerMove={tilt}>
      <button
        ref={skipButton}
        type="button"
        className="intro-skip"
        onClick={(event) => {
          event.stopPropagation();
          skip();
        }}
      >
        {t("skip")}
        <kbd aria-hidden>Esc</kbd>
      </button>
      <div className="intro-stage">
        <div ref={logo} aria-hidden className="intro-logo">
          <span className="intro-tile" />
          <svg viewBox="0 0 32 32" className="intro-layer intro-layer-3" focusable="false">
            <path d="M6 20l10 5 10-5" />
          </svg>
          <svg viewBox="0 0 32 32" className="intro-layer intro-layer-2" focusable="false">
            <path d="m6 16 10 5 10-5" />
          </svg>
          <svg viewBox="0 0 32 32" className="intro-layer intro-layer-1" focusable="false">
            <path d="m6 12 10-5 10 5-10 5z" className="intro-fill" />
          </svg>
          <span className="intro-spark" />
        </div>
        <p className="intro-name">
          {words.map((word, i) => (
            <span key={i} style={{ animationDelay: `${520 + i * 110}ms` }}>
              {word}
            </span>
          ))}
        </p>
        <p className="intro-tagline">{tp("tagline")}</p>
        <div aria-hidden className="intro-progress">
          <span />
        </div>
      </div>
    </div>
  );
}
