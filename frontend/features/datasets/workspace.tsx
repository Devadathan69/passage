"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Box, FileStack, Network, Search } from "lucide-react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useDeferredValue, useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api/client";
import { datasetApi, displaySize, relationshipLabel, type DatasetGraph, type DatasetSource } from "./data";
import { DatasetGraphCanvas } from "./dependency-graph";
import { DatasetImportPanel } from "./import-panel";
import { EvidenceLocator, SourcePreview } from "./source-preview";

const DatasetModel = dynamic(() => import("./model").then(({ DatasetModel }) => DatasetModel), {
  ssr: false, loading: () => <p className="p-5 text-sm" role="status">Opening 3D viewer…</p>,
});

const views = [
  { key: "sources", label: "Sources", icon: FileStack },
  { key: "twin", label: "Digital twin", icon: Box },
  { key: "graph", label: "Dependencies", icon: Network },
] as const;
type View = typeof views[number]["key"];

export function DatasetWorkspace() {
  const params = useSearchParams();
  const router = useRouter();
  const cache = useQueryClient();
  const projects = useQuery({ queryKey: ["projects", 0], queryFn: ({ signal }) => api.projects(0, signal) });
  const project = params.get("project") ?? projects.data?.projects[0]?.project_id ?? "";
  const requestedDataset = params.get("dataset");
  const collections = useQuery({ queryKey: ["datasets", project], enabled: !!project,
    queryFn: ({ signal }) => datasetApi.list(project, signal) });
  const dataset = requestedDataset ?? collections.data?.[0]?.dataset_id ?? "";
  const view = views.find(({ key }) => key === params.get("view"))?.key ?? "sources";
  const source = params.get("source");
  const node = params.get("node");
  function navigate(values: Record<string, string | null>) {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(values)) {
      if (value) next.set(key, value); else next.delete(key);
    }
    if (next.toString() !== params.toString()) router.push(`/datasets?${next}`, { scroll: false });
  }

  return (
    <div className="dataset-workspace space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight">Dataset workspace</h1>
          <p className="mt-1 text-sm text-muted-foreground">Project sources, model geometry and recorded relationships.</p>
        </div>
        {project && <div className="flex min-w-0 max-w-full flex-wrap gap-3">
          <label className="label min-w-40 max-w-full">Project
            <select value={project} onChange={(event) => navigate({ project: event.target.value, dataset: null, source: null, node: null })}>
              {projects.data?.projects.every((item) => item.project_id !== project) && <option value={project}>Current project</option>}
              {projects.data?.projects.map((item) => <option key={item.project_id} value={item.project_id}>{item.name}</option>)}
            </select>
          </label>
          {(collections.data?.length ?? 0) > 1 && <label className="label min-w-40 max-w-full">Dataset
            <select value={dataset} onChange={(event) => navigate({ project, dataset: event.target.value, source: null, node: null })}>
              {collections.data?.map((item) => <option key={item.dataset_id} value={item.dataset_id}>{item.name}</option>)}
            </select>
          </label>}
        </div>}
      </header>
      {projects.isError && !project && <QueryError message={projects.error.message} retry={projects.refetch} />}
      {projects.isPending && !project && <p role="status" className="text-sm">Loading projects…</p>}
      {projects.isSuccess && !project && <p className="text-sm"><Link className="source-link" href="/">Create a project</Link> to get started.</p>}
      {project && <DatasetImportPanel key={project} project={project} onComplete={(id) => {
        void cache.invalidateQueries({ queryKey: ["datasets", project] });
        navigate({ project, dataset: id, source: null, node: null, view: "sources" });
      }} />}
      {collections.isError && <QueryError message={collections.error.message} retry={collections.refetch} />}
      {project && collections.isPending && !dataset && <p role="status" className="text-sm">Loading datasets…</p>}
      {collections.isSuccess && !dataset && <p className="text-sm text-muted-foreground">Import the first dataset to explore its sources and models.</p>}
      {dataset && <DatasetContent key={dataset} project={project} dataset={dataset} view={view} selection={source} node={node}
        onChange={(source, node, view) => navigate({ project, dataset, source, node, view })} />}
    </div>
  );
}

function DatasetContent({ project, dataset, selection, node, view, onChange }: {
  project: string; dataset: string; selection: string | null; node: string | null; view: View;
  onChange: (source: string | null, node: string | null, view: View) => void;
}) {
  const [filter, setFilter] = useState("");
  const [graphSearch, setGraphSearch] = useState("");
  const [page, setPage] = useState(0);
  const [overlayId, setOverlayId] = useState("");
  const preview = useRef<HTMLDivElement>(null);
  const focusPreview = useRef(false);
  const deferredFilter = useDeferredValue(filter);
  const deferredGraphSearch = useDeferredValue(graphSearch);
  const catalog = useQuery({ queryKey: ["dataset", project, dataset],
    queryFn: ({ signal }) => datasetApi.catalog(project, dataset, signal),
    refetchInterval: (query) => ["QUEUED", "RUNNING", "FAILED_RETRYABLE"].includes(query.state.data?.job.status ?? "") ? 1800 : false,
  });
  const allSources = catalog.data?.sources ?? [];
  const sources = allSources.filter((item) => view === "sources" || (view === "twin" ? !!item.model_artifact_id : item.node_count > 0));
  const selected = sources.find(({ source_id }) => source_id === selection) ?? sources[0];
  const sourceId = selected?.source_id ?? "";
  const activeNode = selection === sourceId ? node ?? undefined : undefined;
  useEffect(() => {
    if (!focusPreview.current || !preview.current) return;
    focusPreview.current = false;
    preview.current.focus();
    preview.current.scrollIntoView({ block: "start" });
  }, [sourceId]);
  const sourceQuery = useQuery({ queryKey: ["dataset-source", project, dataset, sourceId], enabled: !!sourceId,
    queryFn: ({ signal }) => datasetApi.source(project, dataset, sourceId, signal) });
  const graph = useQuery({ queryKey: ["dataset-graph", project, dataset, sourceId, activeNode ?? null, activeNode ? "" : deferredGraphSearch],
    enabled: !!sourceId && !!selected?.node_count && (view === "graph" || !!activeNode ||
      (view === "twin" && deferredGraphSearch.trim().length >= 2)),
    queryFn: ({ signal }) => datasetApi.graph(project, dataset, sourceId, deferredGraphSearch, activeNode, signal) });

  const alignments = useQuery({ queryKey: ["dataset-alignments", project, dataset, sourceId],
    enabled: view === "twin" && !!selected?.model_artifact_id && selected.format.toLowerCase() === "ifc",
    queryFn: ({ signal }) => datasetApi.alignments(project, dataset, sourceId, signal) });
  const overlay = alignments.data?.find(({ source_id }) => source_id === overlayId);

  function changeSource(id: string | null, nextNode: string | null, nextView: View) {
    if (nextView !== view) { setFilter(""); setPage(0); }
    if (id !== sourceId) { setGraphSearch(""); setOverlayId(""); }
    onChange(id, nextNode, nextView);
  }
  if (catalog.isError) return <QueryError message={catalog.error.message} retry={catalog.refetch} />;
  if (catalog.isPending) return <p role="status" className="text-sm">Loading dataset…</p>;
  const item = catalog.data;
  const running = ["QUEUED", "RUNNING", "FAILED_RETRYABLE"].includes(item.job.status);
  const modelCount = allSources.filter(({ model_artifact_id }) => model_artifact_id).length;
  const edgeCount = allSources.reduce((total, entry) => total + entry.edge_count, 0);
  const filtered = sources.filter(({ path, format }) => `${path} ${format}`.toLowerCase().includes(deferredFilter.trim().toLowerCase()));
  const pageSize = 30;
  const lastPage = Math.max(0, Math.ceil(filtered.length / pageSize) - 1);
  const actualPage = Math.min(page, lastPage);

  return (
    <section className="dataset-shell overflow-hidden rounded-lg border border-border bg-card" aria-label={`${item.name} dataset`}>
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-border p-4 sm:px-5">
        <div>
          <h2 className="text-xl font-semibold tracking-tight">{item.name}</h2>
          <p className="mt-1 text-sm text-muted-foreground">
            {allSources.length.toLocaleString()} / {item.source_count.toLocaleString()} sources · {modelCount} model views · {edgeCount.toLocaleString()} recorded relationships
          </p>
        </div>
        <div className="min-w-28 text-sm" role="status">
          <p>{item.job.status === "SUCCEEDED" ? "Import complete" : relationshipLabel(item.job.status)}</p>
          {running && <progress aria-label="Import progress" className="w-full accent-primary" value={item.job.progress ?? 0} max={1} />}
          {item.job.error && <p className="text-destructive">{item.job.error.message}</p>}
        </div>
      </header>
      <nav aria-label="Dataset views" className="flex flex-wrap gap-4 border-b border-border px-4 sm:px-5">
        {views.map(({ key, label, icon: Icon }) => (
          <button key={key} className={`inline-flex min-h-11 items-center gap-2 border-b-2 px-1 text-sm ${view === key ? "border-primary font-semibold text-primary" : "border-transparent text-muted-foreground"}`}
            aria-current={view === key ? "page" : undefined} onClick={() => changeSource(sourceId, activeNode ?? null, key)}>
            <Icon size={16} aria-hidden="true" /> {label}
          </button>
        ))}
      </nav>
      <div className="grid min-w-0 lg:grid-cols-[16rem_minmax(0,1fr)] xl:grid-cols-[16.5rem_minmax(0,1fr)]">
        <aside className="min-w-0 border-b border-border lg:border-r lg:border-b-0">
          <a href="#dataset-preview" className="sr-only focus:not-sr-only focus:mx-3 focus:my-2 focus:block">Skip to dataset preview</a>
          <div className="border-b border-border p-3">
            <label className="label relative">
              <span>{view === "sources" ? "Find a source" : view === "twin" ? "Find a model" : "Find a graph source"}</span>
              <Search className="pointer-events-none absolute bottom-3 left-2.5" size={15} aria-hidden="true" />
              <input className="!pl-8" type="search" value={filter} onChange={(event) => { setFilter(event.target.value); setPage(0); }} />
            </label>
          </div>
          <ul className="max-h-56 overflow-y-auto lg:max-h-[40rem]">
            {filtered.slice(actualPage * pageSize, (actualPage + 1) * pageSize).map((entry) => (
              <SourceRow key={entry.source_id} entry={entry} selected={entry.source_id === sourceId}
                onSelect={() => {
                  if (window.matchMedia("(max-width: 1023px)").matches) {
                    if (sourceId === entry.source_id) preview.current?.focus();
                    else focusPreview.current = true;
                  }
                  changeSource(entry.source_id, null, view);
                }} />
            ))}
          </ul>
          {!filtered.length && <p className="p-3 text-sm text-muted-foreground">{running ? "Sources appear as the worker finishes them." : "No matching sources."}</p>}
          {lastPage > 0 && <div className="flex items-center justify-between gap-2 border-t border-border p-2 text-xs">
            <Button onClick={() => setPage(actualPage - 1)} disabled={actualPage === 0}>Previous</Button>
            <span>{actualPage + 1} / {lastPage + 1}</span>
            <Button onClick={() => setPage(actualPage + 1)} disabled={actualPage === lastPage}>Next</Button>
          </div>}
        </aside>
        <div id="dataset-preview" ref={preview} tabIndex={-1} className="min-w-0">
          {!selected && <p className="p-5 text-sm text-muted-foreground">{running ? "The worker is preparing this view." : "This dataset has no material for this view."}</p>}
          {sourceQuery.isError && <QueryError message={sourceQuery.error.message} retry={sourceQuery.refetch} />}
          {selected && sourceQuery.isPending && <p className="p-5 text-sm" role="status">Loading source…</p>}
          {sourceQuery.data && view === "sources" && <SourcePreview project={project} dataset={dataset} item={sourceQuery.data}
            onLink={(id, targetNode) => changeSource(id, targetNode ?? null, targetNode ? "graph" : "sources")} />}
          {selected?.model_artifact_id && view === "twin" && (
            <div className="dataset-model-layout">
              <section className="min-w-0" aria-label="Model viewport">
                <div className="flex flex-wrap items-end justify-between gap-2 border-b border-border px-4 py-3 text-sm">
                  <div className="min-w-0">
                    <h3 className="break-words font-semibold">{selected.path.split("/").at(-1)}</h3>
                    <p className="text-muted-foreground">Drag or use arrow keys to orbit · Scroll or press +/− to zoom</p>
                  </div>
                  {!!alignments.data?.length && <label className="label min-w-0 max-w-full">Aligned model overlay
                    <select className="max-w-64" value={overlay?.source_id ?? ""} onChange={(event) => setOverlayId(event.target.value)}>
                      <option value="">None</option>
                      {alignments.data.map((item) => <option key={item.source_id} value={item.source_id}>{item.path.split("/").at(-1)}</option>)}
                    </select>
                  </label>}
                </div>
                <DatasetModel key={selected.model_artifact_id} url={datasetApi.artifact(project, selected.model_artifact_id)}
                  selected={activeNode ?? null} onSelect={(id) => changeSource(sourceId, id, view)}
                  overlay={overlay ? { url: datasetApi.artifact(project, overlay.model_artifact_id), offset: overlay.offset } : undefined} />
              </section>
              <aside aria-label="Model inspector" className="dataset-model-inspector min-w-0 space-y-4 p-4">
                <h3 className="text-sm font-semibold">Model inspector</h3>
                {overlay && <p className="text-sm text-muted-foreground">Shared IFC frame · {overlay.matching_controls} matching placement controls within 1 mm.</p>}
                {!activeNode && selected.node_count > 0 && <p className="text-sm text-muted-foreground">Select geometry to inspect the original IFC element and its relationships.</p>}
                {activeNode && graph.data && <NodeInspector graph={graph.data} nodeId={activeNode}
                  onSelect={(id) => changeSource(sourceId, id, view)} onLink={(id, target) => changeSource(id, target ?? null, target ? "graph" : "sources")} />}
                {graph.isError && <QueryError message={graph.error.message} retry={graph.refetch} />}
                {sourceQuery.data && <ModelCoverage metadata={sourceQuery.data.metadata} />}
                {selected.node_count > 0 && <details className="text-sm">
                  <summary className="cursor-pointer font-medium">Find a model element</summary>
                  <label className="label mt-2 max-w-sm">Element name, type or IFC ID
                    <input type="search" value={graphSearch} onChange={(event) => {
                      setGraphSearch(event.target.value);
                      if (activeNode) changeSource(sourceId, null, view);
                    }} />
                  </label>
                  {!activeNode && deferredGraphSearch.trim().length >= 2 && graph.data && <GraphNodeList graph={graph.data}
                    onSelect={(id) => changeSource(sourceId, id, view)} />}
                </details>}
                <div className="flex flex-wrap gap-2 border-t border-border pt-3">
                  <Button onClick={() => changeSource(sourceId, null, "sources")}>Open source</Button>
                  {selected.node_count > 0 && <Button onClick={() => changeSource(sourceId, activeNode ?? null, "graph")}>Open dependencies</Button>}
                </div>
              </aside>
            </div>
          )}
          {selected && view === "graph" && <>
            <div className="flex flex-wrap items-end justify-between gap-3 p-4">
              <div>
                <h3 className="break-words font-semibold">{selected.path.split("/").at(-1)}</h3>
                <p className="text-sm text-muted-foreground">{selected.node_count.toLocaleString()} nodes · {selected.edge_count.toLocaleString()} relationships</p>
              </div>
              {!activeNode ? <label className="label">Find a node <input type="search" value={graphSearch} onChange={(event) => setGraphSearch(event.target.value)} /></label>
                : <Button onClick={() => changeSource(sourceId, null, view)}>Back to nodes</Button>}
            </div>
            {graph.isError && <QueryError message={graph.error.message} retry={graph.refetch} />}
            {graph.isPending && <p className="p-4 text-sm" role="status">Loading relationships…</p>}
            {graph.data && <>
              <DatasetGraphCanvas graph={graph.data} selected={activeNode} onSelect={(id) => changeSource(sourceId, id, view)} />
              <div className="space-y-3 p-4">
                {graph.data.truncated && <p className="text-sm text-muted-foreground">Showing a bounded view. Search to find more nodes.</p>}
                {activeNode ? <NodeInspector graph={graph.data} nodeId={activeNode}
                  onSelect={(id) => changeSource(sourceId, id, view)} onLink={(id, target) => changeSource(id, target ?? null, target ? "graph" : "sources")} />
                  : <GraphNodeList graph={graph.data} onSelect={(id) => changeSource(sourceId, id, view)} />}
                <div className="flex flex-wrap gap-2">
                  <Button onClick={() => changeSource(sourceId, null, "sources")}>Open source</Button>
                  {selected.model_artifact_id && <Button onClick={() => changeSource(sourceId, activeNode ?? null, "twin")}>Open 3D model</Button>}
                </div>
              </div>
            </>}
          </>}
        </div>
      </div>
    </section>
  );
}

function SourceRow({ entry, selected, onSelect }: { entry: DatasetSource; selected: boolean; onSelect: () => void }) {
  return (
    <li className="border-b border-border last:border-b-0">
      <button aria-current={selected ? "true" : undefined} title={entry.path} onClick={onSelect}
        className={`w-full px-3 py-2.5 text-left text-sm focus-visible:outline-offset-[-2px] ${selected ? "bg-muted text-primary" : "hover:bg-muted"}`}>
        <span className="line-clamp-2 break-words font-medium">{entry.path.split("/").at(-1)}</span>
        <small className="block truncate text-muted-foreground">{entry.path.split("/").slice(0, -1).join("/") || "Dataset root"}</small>
        <small className="block text-muted-foreground">{entry.format.toUpperCase()} · {displaySize(entry.size_bytes)} · {relationshipLabel(entry.status)}</small>
      </button>
    </li>
  );
}

function QueryError({ message, retry }: { message: string; retry: () => unknown }) {
  return <div className="flex flex-wrap items-center gap-3 p-3 text-sm" role="alert">
    <span className="break-words text-destructive">{message}</span><Button onClick={() => retry()}>Try again</Button>
  </div>;
}

function ModelCoverage({ metadata }: { metadata: Record<string, unknown> }) {
  const geometry = metadata.geometry;
  if (!geometry || typeof geometry !== "object") return null;
  const data = geometry as Record<string, unknown>;
  const count = typeof data.mesh_count === "number" ? `${data.mesh_count.toLocaleString()} display meshes` :
    typeof data.sampled_point_count === "number" ? `${data.sampled_point_count.toLocaleString()} sampled points` :
    typeof data.triangle_count === "number" ? `${data.triangle_count.toLocaleString()} triangles` : "Geometry preview";
  const limitations = Array.isArray(metadata.limitations) ? metadata.limitations.filter((item): item is string => typeof item === "string") : [];
  return <details className="text-sm text-muted-foreground">
    <summary className="cursor-pointer">Model coverage · {count}</summary>
    <ul className="ml-4 mt-2 list-disc space-y-1">{limitations.map((item) => <li key={item}>{item}</li>)}</ul>
  </details>;
}

function GraphNodeList({ graph, onSelect }: { graph: DatasetGraph; onSelect: (id: string) => void }) {
  return <ul className="max-h-80 divide-y divide-border overflow-y-auto" aria-label="Graph nodes">
    {graph.nodes.map((record) => <li key={record.id}>
      <button onClick={() => onSelect(record.id)} className="w-full py-2 text-left text-sm hover:text-primary">
        <span className="block break-words font-medium">{record.label}</span>
        <small className="text-muted-foreground">{record.kind}</small>
      </button>
    </li>)}
    {!graph.nodes.length && <li className="py-2 text-sm text-muted-foreground">No matching graph nodes.</li>}
  </ul>;
}

function NodeInspector({ graph, nodeId, onSelect, onLink }: {
  graph: DatasetGraph; nodeId: string;
  onSelect: (id: string) => void;
  onLink: (sourceId: string, nodeId?: string) => void;
}) {
  const node = graph.nodes.find(({ id }) => id === nodeId);
  if (!node) return null;
  const labels = new Map(graph.nodes.map(({ id, label }) => [id, label]));
  const edges = graph.edges.filter(({ source, target }) => source === nodeId || target === nodeId);
  return (
    <section className="space-y-2 text-sm" aria-label="Selected graph node">
      <h3 className="break-words text-base font-semibold">{node.label}</h3>
      <p className="text-muted-foreground">{node.kind}{node.step_id ? ` · STEP #${node.step_id}` : ""}{node.global_id ? ` · ${node.global_id}` : ""}</p>
      <EvidenceLocator locator={node.locator} />
      {!!node.attributes && <EvidenceLocator locator={node.attributes} />}
      {node.mesh_node_id === null && <p className="text-muted-foreground">This element has no mesh in the display preview.</p>}
      {edges.length > 0 && <ul className="max-h-56 divide-y divide-border overflow-y-auto" aria-label="Recorded relationships">
        {edges.map((edge, i) => {
          const outgoing = edge.source === nodeId;
          const counterpart = outgoing ? edge.target : edge.source;
          return <li className="py-2" key={`${edge.source}-${edge.target}-${i}`}>
            <p>{relationshipLabel(edge.kind)} <span className="text-muted-foreground">{outgoing ? "→" : "←"}</span>{" "}
              <button className="break-words text-left font-medium text-primary underline-offset-4 hover:underline"
                onClick={() => onSelect(counterpart)}>{labels.get(counterpart) ?? counterpart}</button></p>
            {edge.step_id && <small className="block text-muted-foreground">{edge.ifc_type} · STEP #{edge.step_id}</small>}
            <EvidenceLocator locator={edge.locator} />
            {edge.attributes && <EvidenceLocator locator={edge.attributes} />}
          </li>;
        })}
      </ul>}
      {!edges.length && <p className="text-muted-foreground">No recorded relationships for this node.</p>}
      {!!graph.cross_links.length && <>
        <h4 className="font-medium">Candidate links across sources</h4>
        <ul className="max-h-56 divide-y divide-border overflow-y-auto">
          {graph.cross_links.map((link, index) => <li className="py-2" key={`${link.source_id}-${link.node_id}-${index}`}>
            <button className="break-words text-left text-primary underline-offset-4 hover:underline" onClick={() => onLink(link.source_id, link.node_id)}>{link.path}</button>
            <p className="text-muted-foreground">{relationshipLabel(link.kind)} · {link.value}</p>
            <EvidenceLocator locator={link.locator} />
          </li>)}
        </ul>
      </>}
    </section>
  );
}
