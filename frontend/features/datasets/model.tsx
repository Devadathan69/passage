"use client";

import { Bounds, OrbitControls, useBounds } from "@react-three/drei";
import { Canvas, useThree, type ThreeEvent } from "@react-three/fiber";
import { RotateCcw } from "lucide-react";
import { useEffect, useRef, useState, type RefObject } from "react";
import { DoubleSide, type Material, Mesh, MeshBasicMaterial, Object3D, Points, PointsMaterial, Spherical, Vector3 } from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { Button } from "@/components/ui/button";

function disposeModel(object: Object3D) {
  const materials = new Set<Material>();
  object.traverse((child) => {
    if (child instanceof Mesh || child instanceof Points) {
      child.geometry.dispose();
      for (const material of [child.material].flat()) materials.add(material);
    }
  });
  materials.forEach((material) => material.dispose());
}

function selectionId(object: Object3D): string | null {
  for (let target: Object3D | null = object; target; target = target.parent) {
    const id: unknown = target.userData.entity_id;
    if (typeof id === "string") return id;
  }
  return null;
}

function ModelScene({ object, selected, fit, viewport, onSelect }: {
  object: Object3D; selected: string | null; fit: number;
  viewport: RefObject<HTMLDivElement | null>; onSelect: (id: string | null) => void;
}) {
  const bounds = useBounds();
  const camera = useThree((state) => state.camera);
  const invalidate = useThree((state) => state.invalidate);
  const { width, height } = useThree((state) => state.size);
  const controls = useThree((state) => state.controls) as { target: Vector3; update: () => void } | null;
  useEffect(() => {
    if (!controls) return;
    const { center, distance } = bounds.refresh(object).getSize();
    const direction = new Vector3(1, 0.75, 1).normalize();
    controls.target.copy(center);
    camera.position.copy(center).addScaledVector(direction, distance);
    bounds.clip();
  }, [bounds, camera, controls, object, fit, width, height]);
  useEffect(() => {
    const element = viewport.current;
    if (!element || !controls) return;
    function keyboard(event: KeyboardEvent) {
      if (event.target !== element || !controls) return;
      const orbit = new Spherical().setFromVector3(camera.position.clone().sub(controls.target));
      switch (event.key) {
        case "ArrowLeft": orbit.theta -= 0.15; break;
        case "ArrowRight": orbit.theta += 0.15; break;
        case "ArrowUp": orbit.phi -= 0.15; break;
        case "ArrowDown": orbit.phi += 0.15; break;
        case "=": case "+": orbit.radius *= 0.85; break;
        case "-": orbit.radius /= 0.85; break;
        default: return;
      }
      event.preventDefault();
      orbit.makeSafe();
      camera.position.copy(controls.target).add(new Vector3().setFromSpherical(orbit));
      controls.update();
    }
    element.addEventListener("keydown", keyboard);
    return () => element.removeEventListener("keydown", keyboard);
  }, [camera, controls, viewport]);
  useEffect(() => {
    if (!selected) return;
    const highlight = new MeshBasicMaterial({ color: 0x42d9bf, polygonOffset: true, polygonOffsetFactor: -1 });
    const replaced: { mesh: Mesh; material: Mesh["material"] }[] = [];
    object.traverse((child) => {
      if (child instanceof Mesh && selectionId(child) === selected) {
        replaced.push({ mesh: child, material: child.material });
        child.material = highlight;
      }
    });
    invalidate();
    return () => {
      for (const { mesh, material } of replaced) mesh.material = material;
      highlight.dispose();
      invalidate();
    };
  }, [invalidate, object, selected]);
  function select(event: ThreeEvent<MouseEvent>) {
    const id = selectionId(event.object);
    if (id) {
      event.stopPropagation();
      onSelect(id);
    }
  }
  return <primitive object={object} onClick={select} />;
}

function ModelOverlay({ url, offset }: { url: string; offset: [number, number, number] }) {
  const [data, setData] = useState<{ model: Object3D; url: string }>();
  useEffect(() => {
    const controller = new AbortController();
    let loaded: Object3D | undefined;
    void (async () => {
      try {
        const response = await fetch(url, { signal: controller.signal });
        if (!response.ok) throw Error("Overlay could not be loaded.");
        loaded = (await new GLTFLoader().parseAsync(await response.arrayBuffer(), "")).scene;
        if (controller.signal.aborted) { disposeModel(loaded); return; }
        const materials = new Set<Material>();
        const overlay = new MeshBasicMaterial({ color: 0xe6b979, transparent: true, opacity: 0.50, depthWrite: false });
        loaded.traverse((child) => {
          if (child instanceof Mesh) {
            for (const material of [child.material].flat()) materials.add(material);
            child.material = overlay;
            child.renderOrder = 1;
          }
        });
        materials.forEach((material) => material.dispose());
        setData({ model: loaded, url });
      } catch {
        // Primary geometry stays visible if an optional overlay is unavailable.
      }
    })();
    return () => { controller.abort(); if (loaded) disposeModel(loaded); };
  }, [url]);
  return data?.url === url ? <primitive object={data.model} position={offset} /> : null;
}

export function DatasetModel({ url, selected, onSelect, overlay }: {
  url: string;
  selected: string | null;
  onSelect: (id: string | null) => void;
  overlay?: { url: string; offset: [number, number, number] };
}) {
  const [scene, setScene] = useState<{ url: string; object: Object3D }>();
  const [error, setError] = useState<string>();
  const [fit, setFit] = useState(0);
  const viewport = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const controller = new AbortController();
    let loaded: Object3D | undefined;
    void (async () => {
      try {
        const response = await fetch(url, { signal: controller.signal });
        if (!response.ok) throw Error(`The model returned HTTP ${response.status}.`);
        const gltf = await new GLTFLoader().parseAsync(await response.arrayBuffer(), "");
        loaded = gltf.scene;
        if (controller.signal.aborted) {
          disposeModel(loaded);
          return;
        }
        loaded.traverse((child) => {
          if (child instanceof Mesh && !child.geometry.getAttribute("normal")) {
            child.geometry.computeVertexNormals();
            for (const material of [child.material].flat()) material.side = DoubleSide;
          }
          if (child instanceof Points && child.material instanceof PointsMaterial) {
            child.material.size = 2;
            child.material.sizeAttenuation = false;
          }
        });
        setScene({ url, object: loaded });
      } catch {
        if (!controller.signal.aborted) setError(url);
      }
    })();
    return () => { controller.abort(); if (loaded) disposeModel(loaded); };
  }, [url]);

  if (error === url) return <p className="p-5 text-sm" role="alert">The 3D model could not be loaded. Its source and graph are still available.</p>;
  if (scene?.url !== url) return <p className="p-5 text-sm" role="status">Loading model geometry…</p>;
  return (
    <div ref={viewport} tabIndex={0} className="relative h-[clamp(21rem,62vh,50rem)] bg-[#172b33] text-white [--primary:#91e6d5] [--ring:#91e6d5] focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring"
      role="region" aria-label="Interactive 3D model. Arrow keys orbit. Plus and minus zoom.">
      <Canvas frameloop="demand" dpr={[1, 1.5]} camera={{ position: [8, 6, 8], fov: 45, near: 0.01, far: 100_000 }}
        onPointerMissed={() => onSelect(null)}
        fallback={<p className="p-5 text-sm">WebGL is unavailable. Use Dependencies to inspect the model elements.</p>}>
        <color attach="background" args={["#172b33"]} />
        <hemisphereLight args={["#f0f8ff", "#687c88", 2]} />
        <directionalLight position={[8, 16, 9]} intensity={2.2} />
        <directionalLight position={[-10, 4, -8]} intensity={0.85} />
        <OrbitControls makeDefault />
        <Bounds margin={1.28}>
          <ModelScene object={scene.object} selected={selected} fit={fit} viewport={viewport} onSelect={onSelect} />
        </Bounds>
        {overlay && <ModelOverlay key={overlay.url} {...overlay} />}
      </Canvas>
      <Button className="absolute bottom-3 right-3 border-[#647d83] bg-[#243d47] text-white" onClick={() => setFit((value) => value + 1)}>
        <RotateCcw size={15} aria-hidden="true" /> Fit model
      </Button>
    </div>
  );
}
