"use client";

import { Canvas, useThree } from "@react-three/fiber";
import { Bounds, Line, OrbitControls } from "@react-three/drei";
import { useEffect, useMemo } from "react";
import { BufferGeometry, DoubleSide, Float32BufferAttribute } from "three";
import { toRenderCoordinates } from "./coordinates";
import type { Element, Frame, MeshData } from "./data";

export const fills: Record<string, string> = {
  FLOOR: "#375565",
  SPACE: "#263f4f",
  EQUIPMENT: "#41b8ae",
  OBSTACLE: "#9aabb6",
  OPENING: "#e4b87b",
};

function Part({
  mesh,
  role,
  selected,
  blocked,
  select,
}: {
  mesh: MeshData;
  role: string;
  selected: boolean;
  blocked: boolean;
  select: (id: string) => void;
}) {
  const geometry = useMemo(() => {
    const result = new BufferGeometry();
    result.setAttribute(
      "position",
      new Float32BufferAttribute(
        mesh.vertices_m.flatMap((p) => [...toRenderCoordinates(p)]),
        3,
      ),
    );
    result.setIndex(mesh.triangles.flat());
    result.computeVertexNormals();
    return result;
  }, [mesh]);
  useEffect(() => () => geometry.dispose(), [geometry]);
  return (
    <mesh
      geometry={geometry}
      onClick={(e) => {
        e.stopPropagation();
        select(mesh.entity_id);
      }}
    >
      <meshStandardMaterial
        color={
          selected
            ? "#66f0d7"
            : blocked
              ? "#ee9380"
              : (fills[role] ?? "#b7cbd2")
        }
        flatShading
        roughness={0.84}
        side={DoubleSide}
        transparent={role === "FLOOR"}
        opacity={role === "FLOOR" ? 0.92 : 1}
      />
    </mesh>
  );
}

function ContextLoss({ fallback }: { fallback: () => void }) {
  const renderer = useThree((s) => s.gl);
  useEffect(() => {
    const canvas = renderer.domElement;
    canvas.addEventListener("webglcontextlost", fallback);
    return () => canvas.removeEventListener("webglcontextlost", fallback);
  }, [renderer, fallback]);
  return null;
}

export default function Scene({
  meshes,
  elements,
  frame,
  selected,
  select,
  fallback,
}: {
  meshes: MeshData[];
  elements: Element[];
  frame?: Frame;
  selected: string;
  select: (id: string) => void;
  fallback: () => void;
}) {
  const roles = new Map(elements.map((e) => [e.entity_id, e.planning_role]));
  const nodes = new Set(elements.flatMap((e) => e.mesh_node_ids));
  const blocked = new Set(frame?.motion.blocking_geometry_ids);
  const path =
    frame?.motion.status === "FEASIBLE_IN_MODEL" ? frame.motion.poses : [];
  return (
    <Canvas
      frameloop="demand"
      dpr={[1, 1.5]}
      camera={{ position: [12, 13, 13], fov: 40 }}
      fallback={<p>WebGL unavailable. Select Plan.</p>}
    >
      <color attach="background" args={["#14242e"]} />
      <ambientLight intensity={1.55} />
      <directionalLight position={[6, 15, 8]} intensity={2.3} />
      <ContextLoss fallback={fallback} />
      <Bounds fit clip observe margin={1.25}>
        {meshes
          .filter((m) => roles.has(m.entity_id) && nodes.has(m.node_id))
          .map((m) => (
            <Part
              key={m.node_id}
              mesh={m}
              role={roles.get(m.entity_id)!}
              blocked={blocked.has(m.entity_id)}
              selected={selected === m.entity_id}
              select={select}
            />
          ))}
        {elements
          .filter((e) => e.state === "OBSERVED" && !e.mesh_node_ids.length)
          .map((e, i) => (
            <Line
              key={e.entity_id + i}
              color="#efbd77"
              lineWidth={3}
              points={[...e.footprint, e.footprint[0]].map(([x, y]) => [
                x,
                e.z_min + 0.025,
                -y,
              ])}
            />
          ))}
        {path.length > 1 && (
          <Line
            color="#70eed8"
            lineWidth={3}
            points={path.map((p) => [p.x_m, 0.09, -p.y_m])}
          />
        )}
      </Bounds>
      <OrbitControls makeDefault enableDamping />
    </Canvas>
  );
}
