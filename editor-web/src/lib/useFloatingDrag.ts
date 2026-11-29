import { useCallback, useRef, useState, type CSSProperties, type PointerEvent } from "react";

/** How far a floating card is moved from where the layout puts it (px). */
export type Offset = { x: number; y: number };
/** Where the card sits with no offset (its layout box), and the window. */
export type Box = { left: number; top: number; width: number; height: number };

/** The offset kept so the card stays reachable: at least `keep` px of it on screen left and right, its top (where the handle
 * is) never above the window and at least `keep` px above its bottom. */
export function clampToView(offset: Offset, base: Box, view: { width: number; height: number }, keep = 48): Offset {
  const clamp = (v: number, low: number, high: number) => Math.min(Math.max(v, low), Math.max(low, high));
  return {
    x: clamp(offset.x, keep - base.left - base.width, view.width - keep - base.left),
    y: clamp(offset.y, -base.top, view.height - keep - base.top),
  };
}

function read(key: string): Offset {
  try {
    const value = JSON.parse(window.localStorage.getItem(key) ?? "null") as Offset | null;
    return value && Number.isFinite(value.x) && Number.isFinite(value.y) ? value : { x: 0, y: 0 };
  } catch {
    return { x: 0, y: 0 };
  }
}

function save(key: string, offset: Offset): void {
  try {
    window.localStorage.setItem(key, JSON.stringify(offset));
  } catch {
    // storage blocked: the card stays where it is until the page reloads
  }
}

const view = () => ({ width: window.innerWidth, height: window.innerHeight });

/** A floating card the person can drag by its handle (an element inside it marked `data-drag-handle`, or the whole card when
 * `anywhere`), remembered in this browser and always kept on screen.  Buttons and fields inside the handle keep their clicks;
 * two quick presses on the handle put the card back.  Spread `bind` on the card. */
export function useFloatingDrag(key: string, { anywhere = false }: { anywhere?: boolean } = {}) {
  const [offset, setOffset] = useState<Offset>(() => read(key));
  const offsetRef = useRef(offset);
  offsetRef.current = offset;
  const drag = useRef<{ from: { x: number; y: number }; start: Offset; base: Box; id: number; moving: boolean } | null>(null);
  // the pointer is captured on press (so the card follows it anywhere), which retargets the browser's double-click to the
  // card: the double-click that puts it back is told here instead, from two presses on the handle close in time and place
  const lastPress = useRef<{ t: number; x: number; y: number } | null>(null);
  const putBack = () => {
    setOffset({ x: 0, y: 0 });
    save(key, { x: 0, y: 0 });
  };
  const onHandle = (target: EventTarget | null): boolean => {
    const element = target as HTMLElement | null;
    if (!element || element.closest("button, input, textarea, select, a, [role=slider]")) return false;
    return anywhere || !!element.closest("[data-drag-handle]");
  };
  /** The card's layout box: where it is now, less the offset it is moved by. */
  const baseOf = (element: HTMLElement, by: Offset): Box => {
    const r = element.getBoundingClientRect();
    return { left: r.left - by.x, top: r.top - by.y, width: r.width, height: r.height };
  };
  // A remembered offset from another window size could put the card out of reach: pull it back in once it is on screen.
  const ref = useCallback(
    (element: HTMLElement | null) => {
      if (!element) return;
      const current = offsetRef.current;
      if (!current.x && !current.y) return;
      const kept = clampToView(current, baseOf(element, current), view());
      if (kept.x !== current.x || kept.y !== current.y) {
        setOffset(kept);
        save(key, kept);
      }
    },
    [key],
  );
  const finish = (element: HTMLElement, pointerId: number) => {
    const d = drag.current;
    if (!d) return;
    drag.current = null;
    if (element.hasPointerCapture?.(pointerId)) element.releasePointerCapture(pointerId);
    if (!d.moving) return; // a click, not a drag
    save(key, offsetRef.current);
  };
  const style: CSSProperties = offset.x || offset.y ? { transform: `translate(${offset.x}px, ${offset.y}px)` } : {};
  return {
    offset,
    bind: {
      ref,
      style,
      onPointerDown: (event: PointerEvent<HTMLElement>) => {
        if (event.button !== 0 || !onHandle(event.target)) return;
        event.preventDefault();
        const now = performance.now();
        const before = lastPress.current;
        lastPress.current = { t: now, x: event.clientX, y: event.clientY };
        if (before && now - before.t < 400 && Math.hypot(event.clientX - before.x, event.clientY - before.y) < 6) {
          lastPress.current = null;
          drag.current = null;
          putBack();
          return;
        }
        event.currentTarget.setPointerCapture(event.pointerId);
        drag.current = { from: { x: event.clientX, y: event.clientY }, start: offset, base: baseOf(event.currentTarget, offset), id: event.pointerId, moving: false };
      },
      onPointerMove: (event: PointerEvent<HTMLElement>) => {
        const d = drag.current;
        if (!d || d.id !== event.pointerId) return;
        if (!d.moving) {
          if (Math.hypot(event.clientX - d.from.x, event.clientY - d.from.y) < 4) return; // a click, so far
          d.moving = true;
        }
        const next = { x: d.start.x + event.clientX - d.from.x, y: d.start.y + event.clientY - d.from.y };
        setOffset(clampToView(next, d.base, view()));
      },
      onPointerUp: (event: PointerEvent<HTMLElement>) => finish(event.currentTarget, event.pointerId),
      // a drag the system breaks off (another window takes the pointer) ends here, so the card does not keep following
      onPointerCancel: (event: PointerEvent<HTMLElement>) => finish(event.currentTarget, event.pointerId),
      onLostPointerCapture: (event: PointerEvent<HTMLElement>) => finish(event.currentTarget, event.pointerId),
    },
  };
}
