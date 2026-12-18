// Canvas scatterplot with d3-zoom. Draws thousands of points in batches per style; selection tools work in
// screen space (lasso / rectangle), hover uses a quadtree in layout space.
import { quadtree, select, zoom as d3zoom, zoomIdentity, type D3ZoomEvent, type Quadtree, type ZoomBehavior, type ZoomTransform } from "d3";
import { forwardRef, useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState, type ReactNode } from "react";

import type { ProjectionPoints } from "@/types/api";

import { pointsInPolygon, pointsInRect, type Palette, type PointStyle, type SelectOp } from "./model";

export type Tool = "pan" | "lasso" | "rect";

export interface ScatterHandle {
  fitVisible: () => void;
  fitSelection: () => void;
  resetZoom: () => void;
  zoomBy: (factor: number) => void;
}

interface Props {
  points: ProjectionPoints;
  styles: PointStyle[];
  visible: Uint8Array;
  highlight: Uint8Array | null;
  selected: Set<number>;
  focused: number | null;
  tool: Tool;
  pal: Palette;
  clusterLabels?: { x: number; y: number; label: string; size?: number }[];
  onSelect: (indices: number[], op: SelectOp) => void;
  onPointClick: (index: number | null, additive: boolean) => void;
  renderTooltip: (index: number) => ReactNode;
}

const PADDING = 28;

export const ScatterCanvas = forwardRef<ScatterHandle, Props>(function ScatterCanvas(props, ref) {
  const { points, styles, visible, highlight, selected, focused, tool, pal, clusterLabels } = props;
  const wrapRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const overlayRef = useRef<HTMLCanvasElement>(null);
  const [size, setSize] = useState({ w: 0, h: 0 });
  const transformRef = useRef<ZoomTransform>(zoomIdentity);
  const zoomRef = useRef<ZoomBehavior<HTMLCanvasElement, unknown> | null>(null);
  const [hover, setHover] = useState<{ i: number; x: number; y: number } | null>(null);
  const toolRef = useRef(tool);
  const spaceRef = useRef(false);
  const frame = useRef(0);
  toolRef.current = tool;

  // ------------------------------------------------------------------------------------ layout space
  const n = points.answer_ids.length;
  const base = useMemo(() => {
    const bx = new Float32Array(n);
    const by = new Float32Array(n);
    if (!size.w || !size.h || !n) return { bx, by };
    // Coordinates arrive in [-1, 1]. Fitting that box (not the data's own bounds) keeps the server's scale:
    // a group of near-identical answers stays a compact group instead of being stretched across the plot.
    let minX = -1, maxX = 1, minY = -1, maxY = 1;
    for (let i = 0; i < n; i++) {
      minX = Math.min(minX, points.x[i]); maxX = Math.max(maxX, points.x[i]);
      minY = Math.min(minY, points.y[i]); maxY = Math.max(maxY, points.y[i]);
    }
    const dx = maxX - minX || 1, dy = maxY - minY || 1;
    const s = Math.min((size.w - 2 * PADDING) / dx, (size.h - 2 * PADDING) / dy);
    const ox = (size.w - dx * s) / 2, oy = (size.h - dy * s) / 2;
    for (let i = 0; i < n; i++) {
      bx[i] = ox + (points.x[i] - minX) * s;
      by[i] = size.h - (oy + (points.y[i] - minY) * s); // y grows upwards in the data
    }
    return { bx, by, toBase: (x: number, y: number) => [ox + (x - minX) * s, size.h - (oy + (y - minY) * s)] as const };
  }, [points, n, size.w, size.h]);

  // Answers typed identically by several people share one position. Draw that stack as one bigger square
  // so 20 identical answers do not look like a single dot.
  const stack = useMemo(() => {
    const counts = new Map<string, number>();
    const keys: string[] = new Array(n);
    for (let i = 0; i < n; i++) {
      keys[i] = `${points.x[i].toFixed(5)},${points.y[i].toFixed(5)}`;
      counts.set(keys[i], (counts.get(keys[i]) ?? 0) + 1);
    }
    const scale = new Float32Array(n);
    for (let i = 0; i < n; i++) scale[i] = Math.min(2.4, 1 + 0.4 * Math.log2(counts.get(keys[i])!));
    return scale;
  }, [points, n]);

  const tree = useMemo<Quadtree<number>>(
    () => quadtree<number>().x((i) => base.bx[i]).y((i) => base.by[i]).addAll(Array.from({ length: n }, (_, i) => i)),
    [base, n],
  );

  // Points grouped by identical style so each group is one canvas path.
  const batches = useMemo(() => {
    const map = new Map<string, { style: PointStyle; idx: number[] }>();
    styles.forEach((st, i) => {
      const key = `${st.fill}|${st.ring}|${st.predicted}`;
      let b = map.get(key);
      if (!b) map.set(key, (b = { style: st, idx: [] }));
      b.idx.push(i);
    });
    // human labels on top of predictions on top of unlabelled
    return [...map.values()].sort((a, b) => rank(a.style, pal) - rank(b.style, pal));
  }, [styles, pal]);

  const screen = useRef({ sx: new Float32Array(0), sy: new Float32Array(0) });

  // ---------------------------------------------------------------------------------------- drawing
  const draw = useCallback(() => {
    const canvas = canvasRef.current;
    if (!canvas || !size.w) return;
    const ctx = canvas.getContext("2d")!;
    const dpr = window.devicePixelRatio || 1;
    const t = transformRef.current;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = pal.canvas;
    ctx.fillRect(0, 0, size.w, size.h);
    // measuring grid, fixed to the screen like graph paper under the plot
    ctx.beginPath();
    for (let gx = 64; gx < size.w; gx += 64) {
      ctx.moveTo(gx + 0.5, 0);
      ctx.lineTo(gx + 0.5, size.h);
    }
    for (let gy = 64; gy < size.h; gy += 64) {
      ctx.moveTo(0, gy + 0.5);
      ctx.lineTo(size.w, gy + 0.5);
    }
    ctx.strokeStyle = pal.grid;
    ctx.lineWidth = 1;
    ctx.stroke();

    const sx = new Float32Array(n), sy = new Float32Array(n);
    for (let i = 0; i < n; i++) {
      sx[i] = t.applyX(base.bx[i]);
      sy[i] = t.applyY(base.by[i]);
    }
    screen.current = { sx, sy };
    // r = half the side of a square point
    const baseR = n > 6000 ? 1.8 : n > 2500 ? 2.3 : n > 600 ? 3 : 4;
    const r = Math.min(8, baseR * Math.sqrt(Math.min(t.k, 9)));
    const inView = (i: number) => sx[i] > -10 && sx[i] < size.w + 10 && sy[i] > -10 && sy[i] < size.h + 10;

    const pass = (dim: boolean) => {
      for (const { style, idx } of batches) {
        ctx.beginPath();
        let any = false;
        for (const i of idx) {
          if (!visible[i] || !inView(i)) continue;
          const isDim = highlight ? !highlight[i] : false;
          if (isDim !== dim) continue;
          const ri = r * stack[i];
          ctx.rect(sx[i] - ri, sy[i] - ri, 2 * ri, 2 * ri);
          any = true;
        }
        if (!any) continue;
        // predictions are hollow squares: canvas-coloured fill, outline in the label colour
        ctx.globalAlpha = dim ? 0.12 : 1;
        ctx.fillStyle = style.predicted ? pal.canvas : style.fill;
        ctx.fill();
        if (style.ring) {
          ctx.globalAlpha = dim ? 0.15 : 1;
          ctx.strokeStyle = style.ring;
          ctx.lineWidth = 1.4;
          ctx.stroke();
        }
      }
      ctx.globalAlpha = 1;
    };
    pass(true);
    pass(false);

    if (selected.size) {
      ctx.beginPath();
      for (const i of selected) {
        if (!visible[i] || !inView(i)) continue;
        const o = r * stack[i] + 2.5;
        ctx.rect(sx[i] - o, sy[i] - o, 2 * o, 2 * o);
      }
      ctx.strokeStyle = pal.selected;
      ctx.lineWidth = 1.4;
      ctx.stroke();
    }
    if (focused !== null && focused < n) {
      const o = r * stack[focused] + 5;
      ctx.strokeStyle = pal.ink;
      ctx.lineWidth = 2;
      ctx.strokeRect(sx[focused] - o, sy[focused] - o, 2 * o, 2 * o);
      ctx.beginPath();
      ctx.moveTo(sx[focused] - o - 6, sy[focused]);
      ctx.lineTo(sx[focused] - o, sy[focused]);
      ctx.moveTo(sx[focused] + o, sy[focused]);
      ctx.lineTo(sx[focused] + o + 6, sy[focused]);
      ctx.stroke();
    }
    if (clusterLabels?.length && base.toBase) {
      ctx.font = "700 10.5px 'JetBrains Mono', monospace";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      const placed: [number, number, number, number][] = [];
      for (const c of clusterLabels) {
        const [bx, by] = base.toBase(c.x, c.y);
        const x = t.applyX(bx), y = t.applyY(by);
        const label = c.label.toUpperCase();
        const w = ctx.measureText(label).width + 12;
        // skip a label that would collide with one already drawn (zoom in to reveal it)
        const box: [number, number, number, number] = [x - w / 2 - 3, y - 12, x + w / 2 + 3, y + 12];
        if (placed.some((q) => box[0] < q[2] && box[2] > q[0] && box[1] < q[3] && box[3] > q[1])) continue;
        placed.push(box);
        ctx.fillStyle = pal.canvas;
        ctx.fillRect(x - w / 2, y - 9, w, 18);
        ctx.strokeStyle = pal.ink;
        ctx.lineWidth = 1.5;
        ctx.strokeRect(x - w / 2, y - 9, w, 18);
        ctx.fillStyle = pal.ink;
        ctx.fillText(label, x, y + 0.5);
      }
    }
  }, [base, batches, stack, n, size, visible, highlight, selected, focused, pal, clusterLabels]);

  const schedule = useCallback(() => {
    cancelAnimationFrame(frame.current);
    frame.current = requestAnimationFrame(draw);
  }, [draw]);

  useEffect(schedule, [schedule]);

  // ----------------------------------------------------------------------------------- size + zoom
  useEffect(() => {
    const el = wrapRef.current!;
    const ro = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      setSize({ w: Math.floor(width), h: Math.floor(height) });
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  useEffect(() => {
    const dpr = window.devicePixelRatio || 1;
    for (const c of [canvasRef.current, overlayRef.current]) {
      if (!c) continue;
      c.width = size.w * dpr;
      c.height = size.h * dpr;
      c.style.width = `${size.w}px`;
      c.style.height = `${size.h}px`;
    }
    schedule();
  }, [size, schedule]);

  useEffect(() => {
    const canvas = canvasRef.current!;
    const behaviour = d3zoom<HTMLCanvasElement, unknown>()
      .scaleExtent([0.4, 80])
      .filter((event: Event & { button?: number; type: string; touches?: TouchList }) => {
        if (event.type === "wheel") return true;
        if (event.type === "dblclick") return false;
        // touch screens: two fingers always pinch-zoom / pan; one finger follows the selected tool
        if (event.type === "touchstart") return (event.touches?.length ?? 0) > 1 || toolRef.current === "pan";
        return toolRef.current === "pan" || event.button === 1 || spaceRef.current;
      })
      .on("zoom", (event: D3ZoomEvent<HTMLCanvasElement, unknown>) => {
        transformRef.current = event.transform;
        setHover(null);
        cancelAnimationFrame(frame.current);
        frame.current = requestAnimationFrame(drawRef.current);
      });
    zoomRef.current = behaviour;
    select(canvas).call(behaviour);
    return () => {
      select(canvas).on(".zoom", null);
    };
  }, []);
  const drawRef = useRef(draw);
  drawRef.current = draw;

  // Reset the view whenever a different projection is shown.
  useEffect(() => {
    if (canvasRef.current && zoomRef.current) select(canvasRef.current).call(zoomRef.current.transform, zoomIdentity);
  }, [points.projection_set_id]);

  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      if (e.code === "Space" && !(e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement)) spaceRef.current = true;
    };
    const up = (e: KeyboardEvent) => {
      if (e.code === "Space") spaceRef.current = false;
    };
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    return () => {
      window.removeEventListener("keydown", down);
      window.removeEventListener("keyup", up);
    };
  }, []);

  const fitTo = useCallback(
    (indices: number[]) => {
      if (!indices.length || !zoomRef.current || !canvasRef.current) return;
      let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
      for (const i of indices) {
        minX = Math.min(minX, base.bx[i]); maxX = Math.max(maxX, base.bx[i]);
        minY = Math.min(minY, base.by[i]); maxY = Math.max(maxY, base.by[i]);
      }
      const w = Math.max(maxX - minX, 20), h = Math.max(maxY - minY, 20);
      const k = Math.min(60, 0.9 * Math.min(size.w / w, size.h / h));
      const t = zoomIdentity.translate(size.w / 2, size.h / 2).scale(k).translate(-(minX + maxX) / 2, -(minY + maxY) / 2);
      select(canvasRef.current).transition().duration(350).call(zoomRef.current.transform, t);
    },
    [base, size],
  );

  useImperativeHandle(
    ref,
    () => ({
      fitVisible: () => fitTo(Array.from({ length: n }, (_, i) => i).filter((i) => visible[i])),
      fitSelection: () => fitTo([...selected]),
      resetZoom: () => {
        if (canvasRef.current && zoomRef.current) select(canvasRef.current).transition().duration(300).call(zoomRef.current.transform, zoomIdentity);
      },
      zoomBy: (factor) => {
        if (canvasRef.current && zoomRef.current) select(canvasRef.current).transition().duration(200).call(zoomRef.current.scaleBy, factor);
      },
    }),
    [fitTo, n, visible, selected],
  );

  // ------------------------------------------------------------------------------- pointer handling
  const nearest = useCallback(
    (mx: number, my: number, radius = 10): number | null => {
      const t = transformRef.current;
      const [bx, by] = t.invert([mx, my]);
      let best: number | null = null;
      let bestD = (radius / t.k) ** 2;
      tree.visit((node, x0, y0, x1, y1) => {
        if (!("length" in node)) {
          let leaf: typeof node | undefined = node;
          while (leaf) {
            const i = leaf.data;
            if (visible[i]) {
              const d = (base.bx[i] - bx) ** 2 + (base.by[i] - by) ** 2;
              if (d < bestD) {
                bestD = d;
                best = i;
              }
            }
            leaf = leaf.next;
          }
        }
        const rr = Math.sqrt(bestD);
        return x0 > bx + rr || x1 < bx - rr || y0 > by + rr || y1 < by - rr;
      });
      return best;
    },
    [tree, visible, base],
  );

  const drag = useRef<{ x0: number; y0: number; path: [number, number][]; active: boolean } | null>(null);

  const drawOverlay = () => {
    const c = overlayRef.current;
    if (!c) return;
    const ctx = c.getContext("2d")!;
    const dpr = window.devicePixelRatio || 1;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, size.w, size.h);
    const d = drag.current;
    if (!d?.active) return;
    ctx.strokeStyle = pal.selected;
    ctx.fillStyle = pal.selected;
    ctx.lineWidth = 1.5;
    ctx.setLineDash([6, 3]);
    ctx.beginPath();
    if (toolRef.current === "rect") {
      const [x1, y1] = d.path[d.path.length - 1];
      ctx.rect(d.x0, d.y0, x1 - d.x0, y1 - d.y0);
    } else {
      d.path.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
      ctx.closePath();
    }
    ctx.globalAlpha = 0.05;
    ctx.fill();
    ctx.globalAlpha = 1;
    ctx.stroke();
  };

  const local = (e: React.PointerEvent) => {
    const rect = canvasRef.current!.getBoundingClientRect();
    return [e.clientX - rect.left, e.clientY - rect.top] as [number, number];
  };

  const opFor = (e: { shiftKey: boolean; altKey: boolean; metaKey: boolean; ctrlKey: boolean }): SelectOp =>
    e.altKey ? "subtract" : e.shiftKey || e.metaKey || e.ctrlKey ? "add" : "replace";

  const onPointerDown = (e: React.PointerEvent) => {
    if (e.button !== 0) return;
    const [x, y] = local(e);
    const selecting = toolRef.current !== "pan" && !spaceRef.current;
    drag.current = { x0: x, y0: y, path: [[x, y]], active: false };
    if (selecting) (e.target as Element).setPointerCapture(e.pointerId);
  };

  const onPointerMove = (e: React.PointerEvent) => {
    const [x, y] = local(e);
    const d = drag.current;
    if (d && toolRef.current !== "pan" && !spaceRef.current && e.buttons & 1) {
      d.path.push([x, y]);
      if (!d.active && Math.hypot(x - d.x0, y - d.y0) > 4) d.active = true;
      drawOverlay();
      return;
    }
    if (e.buttons) return;
    const i = nearest(x, y);
    setHover(i === null ? null : { i, x, y });
  };

  const onPointerUp = (e: React.PointerEvent) => {
    const d = drag.current;
    drag.current = null;
    if (!d) return;
    const [x, y] = local(e);
    const moved = Math.hypot(x - d.x0, y - d.y0) > 4;
    if (d.active && toolRef.current !== "pan") {
      const { sx, sy } = screen.current;
      const idx = toolRef.current === "rect" ? pointsInRect(sx, sy, d.x0, d.y0, x, y, visible) : pointsInPolygon(sx, sy, d.path, visible);
      props.onSelect(idx, opFor(e));
      drawOverlay();
      return;
    }
    drawOverlay();
    if (!moved) props.onPointClick(nearest(x, y, 8), e.shiftKey || e.metaKey || e.ctrlKey);
  };

  const cursor = tool === "pan" ? "grab" : "crosshair";

  return (
    <div ref={wrapRef} className="relative h-full w-full overflow-hidden bg-canvas" onPointerLeave={() => setHover(null)}>
      <canvas ref={canvasRef} className="absolute inset-0 touch-none" style={{ cursor }} onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp} aria-label="Semantic map of answers" role="img" />
      <canvas ref={overlayRef} className="pointer-events-none absolute inset-0" />
      {hover && (
        <div
          className="hard-shadow pointer-events-none absolute z-10 w-[300px] border-[1.5px] border-ink bg-surface px-3 py-2.5 text-[12.5px]"
          style={{ left: Math.min(hover.x + 14, size.w - 310), top: hover.y + 14 > size.h - 130 ? hover.y - 120 : hover.y + 14 }}
        >
          {props.renderTooltip(hover.i)}
        </div>
      )}
    </div>
  );
});

function rank(style: PointStyle, pal: Palette): number {
  if (style.fill === pal.unlabelled && !style.ring) return 0;
  if (style.predicted) return 1;
  return 2;
}
