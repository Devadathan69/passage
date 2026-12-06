"use client";

import cytoscape, { type ElementDefinition } from "cytoscape";
import { useEffect, useEffectEvent, useRef } from "react";
import type { DatasetGraph } from "./data";
import { relationshipLabel } from "./data";

export function DatasetGraphCanvas({ graph, selected, onSelect }: {
  graph: DatasetGraph;
  selected?: string;
  onSelect: (id: string) => void;
}) {
  const host = useRef<HTMLDivElement>(null);
  const select = useEffectEvent(onSelect);
  useEffect(() => {
    if (!host.current || !graph.edges.length) return;
    const related = new Set(graph.edges.flatMap(({ source, target }) => [source, target]));
    const elements: ElementDefinition[] = [
      ...graph.nodes.filter(({ id }) => related.has(id)).map(({ id, label }) => ({
        data: { id, label }, classes: selected === id ? "focused" : "",
      })),
      ...graph.edges.map(({ source, target, kind }, index) => ({
        data: { id: `relation-${index}`, source, target, label: relationshipLabel(kind) },
      })),
    ];
    const styles = getComputedStyle(host.current);
    const ink = styles.getPropertyValue("--foreground").trim();
    const border = styles.getPropertyValue("--muted-foreground").trim();
    const accent = styles.getPropertyValue("--primary").trim();
    const instance = cytoscape({
      container: host.current, elements, minZoom: 0.2, maxZoom: 2.5,
      layout: { name: "breadthfirst", directed: true, padding: 32, spacingFactor: 1.25, animate: false },
      style: [
        { selector: "node", style: {
          label: "data(label)", color: ink, "background-color": border, width: 16, height: 16,
          "font-size": 10, "text-wrap": "ellipsis", "text-max-width": "112px", "text-margin-y": -5,
        } },
        { selector: "node.focused", style: { "background-color": accent, width: 23, height: 23 } },
        { selector: "edge", style: {
          width: 1.2, "line-color": border, "target-arrow-color": border,
          "target-arrow-shape": "triangle", "curve-style": "bezier", "arrow-scale": 0.8,
        } },
      ],
    });
    instance.on("tap", "node", (event) => select(event.target.id()));
    return () => instance.destroy();
  }, [graph, selected]);
  return graph.edges.length > 0 ? (
    <div ref={host} className="h-[22rem] w-full border-b border-border" aria-hidden="true" />
  ) : null;
}
