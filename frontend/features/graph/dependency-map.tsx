"use client";

import cytoscape, { type Core, type ElementDefinition } from "cytoscape";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import type { World } from "../viewer/data";
import type { LinkTo } from "../viewer/panels";

export default function DependencyMap({
  world,
  href,
}: {
  world: World;
  href: LinkTo;
}) {
  const container = useRef<HTMLDivElement>(null);
  const canvas = useRef<Core | null>(null);
  const [type, setType] = useState("ALL"),
    [selected, setSelected] = useState("");
  const records = useMemo(
    () => [
      ...new Map(
        [
          ...(world.graph?.relationships ?? world.snapshot.relationships),
          ...(world.analysis?.discovery?.proposed_relationships ?? []),
        ].map((r) => [r.relationship_id, r]),
      ).values(),
    ],
    [world],
  );
  const labels = useMemo(
    () =>
      new Map(
        world.snapshot.entities.map((e) => [e.entity_id, e.canonical_tag]),
      ),
    [world.snapshot.entities],
  );
  const types = [...new Set(records.map((r) => r.type))];
  const visible = useMemo(
    () => records.filter((r) => type === "ALL" || r.type === type),
    [type, records],
  );
  const elements = useMemo(() => {
    const nodes = new Set(visible.flatMap((r) => [r.source_id, r.target_id]));
    const out: ElementDefinition[] = [...nodes].map((id) => ({
      data: { id, label: labels.get(id) ?? id },
    }));
    return out.concat(
      visible.map((r) => ({
        data: {
          id: r.relationship_id,
          source: r.source_id,
          target: r.target_id,
          label: r.type.toLowerCase().replaceAll("_", " "),
        },
        classes: r.proof_id ? "inferred" : "",
      })),
    );
  }, [visible, labels]);
  useEffect(() => {
    if (!container.current || !elements.length) return;
    const cy = cytoscape({
      container: container.current,
      elements,
      minZoom: 0.18,
      maxZoom: 3,
      layout: {
        name: "breadthfirst",
        directed: true,
        padding: 30,
        spacingFactor: 1.2,
      },
      style: [
        {
          selector: "node",
          style: {
            "background-color": "#285360",
            "border-color": "#79b5bb",
            "border-width": 1,
            width: 21,
            height: 21,
            label: "data(label)",
            color: "#e6eff1",
            "font-size": 11,
            "text-margin-y": -5,
            "text-background-color": "#14242e",
            "text-background-opacity": 1,
            "text-background-padding": "2px",
          },
        },
        {
          selector: "edge",
          style: {
            "curve-style": "bezier",
            "target-arrow-shape": "triangle",
            "target-arrow-color": "#91a8b5",
            "line-color": "#758b99",
            width: 1.5,
          },
        },
        {
          selector: "edge.inferred",
          style: {
            "line-style": "dashed",
            "line-color": "#edb66e",
            "target-arrow-color": "#edb66e",
            width: 3,
          },
        },
        {
          selector: ":selected",
          style: {
            "background-color": "#6cdbc5",
            "line-color": "#6cdbc5",
            "target-arrow-color": "#6cdbc5",
            "border-color": "#acffed",
            "border-width": 3,
          },
        },
      ],
    });
    canvas.current = cy;
    cy.on("tap", "node,edge", (event) => setSelected(event.target.id()));
    const resize = new ResizeObserver(() => {
      cy.resize();
      cy.fit(undefined, 32);
    });
    resize.observe(container.current);
    return () => {
      resize.disconnect();
      canvas.current = null;
      cy.destroy();
    };
  }, [elements]);
  function pick(id: string) {
    setSelected(id);
    const cy = canvas.current;
    if (cy) {
      cy.elements().unselect();
      cy.getElementById(id).select();
    }
  }
  if (!records.length) return null;
  const edge = visible.find((r) => r.relationship_id === selected);
  const label = labels.get(selected);
  return (
    <section className="panel">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h2>Relationship map</h2>
          <small>
            Arrows follow the stored relationship direction. Dashed amber edges
            carry a dependency proof.
          </small>
        </div>
        <Button onClick={() => canvas.current?.fit(undefined, 32)}>
          Fit graph
        </Button>
      </div>
      <div className="my-3 flex flex-wrap gap-3">
        <label className="label">
          Relationship type
          <select
            value={type}
            onChange={(e) => {
              setType(e.target.value);
              setSelected("");
            }}
          >
            <option value="ALL">All types</option>
            {types.map((t) => (
              <option key={t} value={t}>
                {t.toLowerCase().replaceAll("_", " ")}
              </option>
            ))}
          </select>
        </label>
        <label className="label">
          Inspect a connection
          <select
            value={edge ? selected : ""}
            onChange={(e) => pick(e.target.value)}
          >
            <option value="">Choose a connection</option>
            {visible.map((r) => (
              <option key={r.relationship_id} value={r.relationship_id}>
                {labels.get(r.source_id) ?? r.source_id} →{" "}
                {labels.get(r.target_id) ?? r.target_id}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div
        ref={container}
        role="img"
        aria-label="Directed project relationships"
        className="h-72 w-full rounded-md bg-[#14242e]"
      />
      {edge && (
        <p>
          {labels.get(edge.source_id) ?? edge.source_id} →{" "}
          {labels.get(edge.target_id) ?? edge.target_id} · {edge.type} ·{" "}
          {edge.review_status}{" "}
          {edge.proof_id && (
            <a className="source-link" href={"#proof-" + edge.proof_id}>
              Open dependency proof
            </a>
          )}
        </p>
      )}
      {label && (
        <p>
          <Link
            className="source-link"
            href={href("/twin", { entity: selected })}
          >
            Inspect {label} in the twin
          </Link>
        </p>
      )}
    </section>
  );
}
