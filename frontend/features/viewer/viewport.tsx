"use client";

import dynamic from "next/dynamic";
import { Box, Layers3, Map as MapIcon, RotateCcw } from "lucide-react";
import { Component, useCallback, useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import type { Element, Frame, MeshData, Snapshot } from "./data";

const Scene = dynamic(() => import("./scene"), {
  ssr: false,
  loading: () => <p className="p-4">Loading 3D viewer…</p>,
});
const colors: Record<string, string> = {
  FLOOR: "#284652",
  SPACE: "#263f4f",
  OBSTACLE: "#aab9be",
  EQUIPMENT: "#50caba",
  OPENING: "#cca167",
};

class SceneBoundary extends Component<
  { children: ReactNode; fallback: () => void },
  { failed: boolean }
> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch() {
    this.props.fallback();
  }
  render() {
    return this.state.failed ? null : this.props.children;
  }
}

function Plan({
  elements,
  frame,
  selected,
  select,
  snapshot,
}: {
  elements: Element[];
  frame?: Frame;
  selected: string;
  select: (id: string) => void;
  snapshot: Snapshot;
}) {
  let x0 = Infinity,
    y0 = Infinity,
    x1 = -Infinity,
    y1 = -Infinity;
  for (const e of elements)
    for (const [x, y] of e.footprint) {
      x0 = Math.min(x0, x);
      x1 = Math.max(x1, x);
      y0 = Math.min(y0, y);
      y1 = Math.max(y1, y);
    }
  if (!Number.isFinite(x0))
    return <p className="p-5 text-sm">No geometry available at this time.</p>;
  const span = Math.max(x1 - x0, y1 - y0, 1),
    pad = span * 0.1;
  const path =
    frame?.motion.status === "FEASIBLE_IN_MODEL" ? frame.motion.poses : [];
  const ring = (p: number[][]) =>
    p.map(([x, y], i) => `${i ? "L" : "M"}${x} ${y}`).join(" ") + " Z";
  const sorted = [...elements].sort(
    (a, b) =>
      (a.planning_role === "FLOOR"
        ? -2
        : a.planning_role === "SPACE"
          ? -1
          : 0) -
      (b.planning_role === "FLOOR" ? -2 : b.planning_role === "SPACE" ? -1 : 0),
  );
  const envelope = snapshot.equipment.find(
    (e) => e.entity_id === snapshot.movements[0]?.equipment_id,
  );
  return (
    <svg
      className="h-full w-full"
      role="img"
      aria-label="Selectable top-down IFC floor plan in metres"
      viewBox={`${x0 - pad} ${-y1 - pad} ${x1 - x0 + 2 * pad} ${y1 - y0 + 2 * pad}`}
    >
      <defs>
        <pattern
          id="metre-grid"
          width="1"
          height="1"
          patternUnits="userSpaceOnUse"
        >
          <path
            d="M 1 0 L 0 0 0 1"
            fill="none"
            stroke="#85a8b7"
            strokeWidth=".018"
            opacity=".35"
          />
        </pattern>
      </defs>
      <g transform="scale(1,-1)">
        {sorted.map((e, i) => (
          <path
            key={e.entity_id + i}
            d={[ring(e.footprint), ...e.holes.map(ring)].join(" ")}
            fillRule="evenodd"
            fill={
              frame?.motion.blocking_geometry_ids.includes(e.entity_id)
                ? "#df907d"
                : (colors[e.planning_role] ?? "#879da5")
            }
            stroke={selected === e.entity_id ? "#a4ffeb" : "#577280"}
            strokeWidth={selected === e.entity_id ? 0.075 : 0.026}
            style={{ cursor: "pointer" }}
            onClick={() => select(e.entity_id)}
          >
            <title>
              {snapshot.entities.find((x) => x.entity_id === e.entity_id)
                ?.canonical_tag ?? e.entity_id}
            </title>
          </path>
        ))}
        <rect
          x={x0}
          y={y0}
          width={x1 - x0}
          height={y1 - y0}
          fill="url(#metre-grid)"
          pointerEvents="none"
        />
        {path.length > 1 && (
          <g pointerEvents="none">
            <polyline
              fill="none"
              stroke="#81eedb"
              strokeWidth={0.065}
              strokeDasharray=".16 .08"
              points={path.map((p) => `${p.x_m},${p.y_m}`).join(" ")}
            />
            {envelope &&
              path.map((p, i) => (
                <rect
                  key={i}
                  transform={`translate(${p.x_m} ${p.y_m}) rotate(${(p.theta_rad * 180) / Math.PI})`}
                  x={-envelope.length_m / 2}
                  y={-envelope.width_m / 2}
                  width={envelope.length_m}
                  height={envelope.width_m}
                  fill="#67dfc8"
                  fillOpacity=".09"
                  stroke="#96efdc"
                  strokeWidth=".028"
                />
              ))}
          </g>
        )}
      </g>
    </svg>
  );
}

export function Viewport({
  snapshot,
  meshes,
  frame,
  selected,
  select,
}: {
  snapshot: Snapshot;
  meshes: MeshData[];
  frame?: Frame;
  selected: string;
  select: (id: string) => void;
}) {
  const [view, setView] = useState<"plan" | "3d">("plan");
  const [spaces, setSpaces] = useState(false);
  const [reset, setReset] = useState(0);
  const [gpuError, setGpuError] = useState(false);
  const fallback = useCallback(() => {
    setGpuError(true);
    setView("plan");
  }, []);
  const active = frame ? new Set(frame.active_ids) : null;
  const at = Date.parse(frame?.effective_at ?? snapshot.effective_at);
  const elements = (
    frame?.elements ??
    snapshot.geometry?.elements ??
    []
  ).filter(
    (e) =>
      (!active || active.has(e.entity_id)) &&
      (!e.valid_from || Date.parse(e.valid_from) <= at) &&
      (!e.valid_to || at < Date.parse(e.valid_to)) &&
      (e.planning_role !== "SPACE" || spaces) &&
      (e.planning_role !== "OPENING" || spaces),
  );
  return (
    <section className="model-stage">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border p-3">
        <div className="flex gap-1">
          <Button
            aria-pressed={view === "plan"}
            onClick={() => setView("plan")}
          >
            <MapIcon size={15} />
            Plan
          </Button>
          <Button
            aria-pressed={view === "3d"}
            disabled={!meshes.length || gpuError}
            onClick={() => setView("3d")}
          >
            <Box size={15} />
            3D
          </Button>
        </div>
        <div className="flex gap-1">
          <Button aria-pressed={spaces} onClick={() => setSpaces(!spaces)}>
            <Layers3 size={15} />
            Spaces
          </Button>
          {view === "3d" && (
            <Button
              aria-label="Fit entire model"
              onClick={() => setReset(reset + 1)}
            >
              <RotateCcw size={15} />
            </Button>
          )}
        </div>
      </div>
      <div className="model-canvas">
        {view === "plan" ? (
          <Plan {...{ elements, frame, selected, select, snapshot }} />
        ) : (
          <SceneBoundary fallback={fallback}>
            <Scene
              key={reset}
              {...{ meshes, elements, frame, selected, select, fallback }}
            />
          </SceneBoundary>
        )}
      </div>
      <div className="stage-legend">
        <span>
          <i className="swatch equipment" />
          Equipment
        </span>
        <span>
          <i className="swatch solid" />
          Site geometry
        </span>
        {frame && (
          <span>
            <i className="swatch route" />
            {frame.motion.status === "FEASIBLE_IN_MODEL"
              ? "Checked trajectory"
              : "Model check"}
          </span>
        )}
        {gpuError && <span>WebGL unavailable · plan view</span>}
      </div>
    </section>
  );
}
