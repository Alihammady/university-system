"use client";

import { useEffect, useRef, type CSSProperties, type ReactNode } from "react";

// Lightweight 3D objects built from CSS 3D transforms: no WebGL, no downloads, composited even
// without a GPU. They are the sign-in panel's fallback when the WebGL scene is unsuitable, so
// every device gets interactive 3D. Purely decorative.

type Vars = CSSProperties & Record<`--${string}`, string>;

/** A rectangular prism of six faces. Face classes let callers colour covers, spines and pages. */
function Box({ w, h, d, className = "", style }: { w: number; h: number; d: number; className?: string; style?: CSSProperties }) {
  const vars: Vars = { "--w": `${w}px`, "--h": `${h}px`, "--d": `${d}px`, ...style };
  return (
    <div className={`c3-box ${className}`} style={vars}>
      <i className="c3-front" />
      <i className="c3-back" />
      <i className="c3-right" />
      <i className="c3-left" />
      <i className="c3-top" />
      <i className="c3-bottom" />
    </div>
  );
}

function Cap() {
  return (
    <div className="c3-model c3-cap">
      <Box w={96} h={12} d={96} className="c3-band" style={{ transform: "translateY(26px)" }} />
      <Box w={88} h={44} d={88} className="c3-skull" style={{ transform: "translateY(2px)" }} />
      <Box w={168} h={8} d={168} className="c3-board" style={{ transform: "translateY(-24px) rotateY(45deg)" }} />
      <Box w={16} h={6} d={16} className="c3-gold" style={{ transform: "translateY(-31px)" }} />
      <Box w={84} h={3} d={3} className="c3-gold" style={{ transform: "translate(42px, -30px)" }} />
      <div className="c3-tassel" />
    </div>
  );
}

function Books() {
  return (
    <div className="c3-model c3-books">
      <Box w={150} h={24} d={104} className="c3-book c3-teal" style={{ transform: "translateY(30px)" }} />
      <Box w={136} h={20} d={96} className="c3-book c3-blue" style={{ transform: "translateY(8px) rotateY(16deg)" }} />
      <Box w={142} h={24} d={100} className="c3-book c3-brown" style={{ transform: "translateY(-14px) rotateY(-9deg)" }} />
      <Box w={104} h={7} d={7} className="c3-pencil" style={{ transform: "translate(4px, -30px) rotateY(34deg)" }} />
    </div>
  );
}

function Orbit() {
  return (
    <div className="c3-model c3-orbit">
      <div className="c3-core" />
      <div className="c3-ring c3-ring-1"><span /></div>
      <div className="c3-ring c3-ring-2"><span /></div>
      <div className="c3-ring c3-ring-3"><span /></div>
    </div>
  );
}

function Item({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div className={`c3-item c3-at-${name}`}>
      <div className="c3-float">
        <div className="c3-view">
          <div className="c3-spin">{children}</div>
        </div>
      </div>
    </div>
  );
}

/** Tilts the set toward the pointer over the nearest `area` ancestor (eased by a CSS transition). */
function useTilt(area: string, strength: number) {
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = root.current;
    const panel = element?.closest<HTMLElement>(area);
    if (!element || !panel) return;
    let frame = 0;
    const move = (event: PointerEvent) => {
      if (frame) return;
      frame = requestAnimationFrame(() => {
        frame = 0;
        const box = panel.getBoundingClientRect();
        const x = (event.clientX - box.left) / box.width - 0.5;
        const y = (event.clientY - box.top) / box.height - 0.5;
        element.style.setProperty("--tilt-y", `${(x * 26 * strength).toFixed(1)}deg`);
        element.style.setProperty("--tilt-x", `${(-y * 18 * strength).toFixed(1)}deg`);
      });
    };
    const leave = () => {
      element.style.setProperty("--tilt-y", "0deg");
      element.style.setProperty("--tilt-x", "0deg");
    };
    panel.addEventListener("pointermove", move);
    panel.addEventListener("pointerleave", leave);
    return () => {
      cancelAnimationFrame(frame);
      panel.removeEventListener("pointermove", move);
      panel.removeEventListener("pointerleave", leave);
    };
  }, [area, strength]);
  return root;
}

/** The sign-in panel composition: cap, books and a knowledge orbit along the end edge. */
export function LoginObjects() {
  const root = useTilt(".login-visual", 1);
  return (
    <div ref={root} className="c3d">
      <Item name="cap">
        <Cap />
      </Item>
      <Item name="books">
        <Books />
      </Item>
      <Item name="orbit">
        <Orbit />
      </Item>
    </div>
  );
}

/** One object for a dashboard banner: cap (students), books (instructors) or orbit (admins). */
export function BannerObject({ kind }: { kind: "cap" | "books" | "globe" }) {
  const root = useTilt(".dashboard-heading", 1.4);
  return (
    <div ref={root} className={`c3d c3-banner c3-banner-${kind}`}>
      <Item name="banner">{kind === "cap" ? <Cap /> : kind === "books" ? <Books /> : <Orbit />}</Item>
    </div>
  );
}
