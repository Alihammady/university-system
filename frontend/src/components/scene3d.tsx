"use client";

import { useLocale } from "next-intl";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { INTRO_DONE, INTRO_EVENT } from "@/lib/intro-script";
import { can3D, markSlow3D } from "@/lib/motion";
import type { SceneKind } from "./three/scenes";

type IdleWindow = Window & {
  requestIdleCallback?: (callback: () => void, options?: { timeout: number }) => number;
  cancelIdleCallback?: (handle: number) => void;
};

/**
 * Decorative interactive 3D object. The children are the static fallback and are what renders
 * first, on the server, and whenever 3D is unsuitable (reduced motion, data saver, low-end or
 * software-rendered graphics, a lost GPU context or a frame rate that cannot stay smooth).
 * three.js is downloaded only once the element is on screen, the page is idle and the device
 * qualifies. `track` is a CSS selector for the ancestor whose pointer movement tilts the scene.
 */
export function Scene3D({ kind, track, className = "", children }: { kind: SceneKind; track?: string; className?: string; children?: ReactNode }) {
  const rtl = useLocale() === "ar";
  const root = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const [mode, setMode] = useState<"static" | "3d">("static");
  const [live, setLive] = useState(false);

  // Decide once the element is actually visible (a hidden panel never loads three.js).
  useEffect(() => {
    const element = root.current;
    if (!element) return;
    const win = window as IdleWindow;
    let idle = 0;
    let stopWaiting = () => {};
    const observer = new IntersectionObserver(([entry]) => {
      if (!entry.isIntersecting) return;
      observer.disconnect();
      const decide = () => {
        if (can3D()) setMode("3d");
      };
      const start = () => {
        idle = win.requestIdleCallback ? win.requestIdleCallback(decide, { timeout: 1500 }) : window.setTimeout(decide, 300);
      };
      // Never compete with the welcome intro for the main thread: start once it has finished.
      if (document.querySelector(".intro") && !document.documentElement.classList.contains(INTRO_DONE)) {
        window.addEventListener(INTRO_EVENT, start, { once: true });
        stopWaiting = () => window.removeEventListener(INTRO_EVENT, start);
      } else start();
    });
    observer.observe(element);
    return () => {
      stopWaiting();
      observer.disconnect();
      if (win.cancelIdleCallback) win.cancelIdleCallback(idle);
      else window.clearTimeout(idle);
    };
  }, []);

  useEffect(() => {
    if (mode !== "3d") return;
    let dispose: (() => void) | undefined;
    let cancelled = false;
    const fallBack = () => {
      markSlow3D();
      setLive(false);
      setMode("static");
    };
    import("./three/scenes")
      .then(({ mountScene }) => {
        const element = root.current;
        if (cancelled || !canvas.current || !element) return;
        const area = (track && element.closest<HTMLElement>(track)) || element;
        dispose = mountScene(canvas.current, area, kind, { rtl, onReady: () => !cancelled && setLive(true), onFail: fallBack });
      })
      .catch(fallBack);
    return () => {
      cancelled = true;
      dispose?.();
    };
  }, [mode, kind, rtl, track]);

  return (
    <div ref={root} aria-hidden className={`scene3d ${className}`} data-scene={live ? "live" : "static"}>
      {children}
      {mode === "3d" && <canvas ref={canvas} className="scene3d-canvas" />}
    </div>
  );
}
