"use client";

import Image from "next/image";
import { Download, ExternalLink } from "lucide-react";
import { datasetApi, displaySize, relationshipLabel, type DatasetDetail } from "./data";

export function EvidenceLocator({ locator }: { locator?: Record<string, unknown> }) {
  if (!locator) return null;
  const parts = Object.entries(locator).map(([key, value]) => `${relationshipLabel(key)} ${String(value)}`);
  return parts.length ? <small className="block text-muted-foreground">{parts.join(" · ")}</small> : null;
}

const inlineImages = new Set(["image/png", "image/jpeg", "image/webp", "image/gif"]);

export function SourcePreview({ project, dataset, item, onLink }: {
  project: string;
  dataset: string;
  item: DatasetDetail;
  onLink: (source: string, node?: string) => void;
}) {
  const preview = datasetApi.preview(project, dataset, item.source_id);
  const original = datasetApi.artifact(project, item.artifact_id);
  const items = item.preview?.items ?? [];
  const fileLinks = item.links.filter(({ kind }) => kind !== "IDENTICAL_CONTENT");
  const missingReferences = (item.file_references ?? []).filter((reference) => !fileLinks.some(({ locator }) =>
    JSON.stringify(locator) === JSON.stringify(reference.locator)));
  const metadata = Object.entries(item.metadata).filter(([, value]) =>
    typeof value === "number" || typeof value === "string" || typeof value === "boolean");
  return (
    <article className="min-w-0 space-y-4 p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="break-words text-lg font-semibold">{item.path.split("/").at(-1)}</h2>
          <p className="break-words text-sm text-muted-foreground">{item.path}</p>
          <p className="mt-2 text-sm">{item.format.toUpperCase()} · {displaySize(item.size_bytes)} · {relationshipLabel(item.status)}</p>
        </div>
        <a href={original} className="source-link"><Download size={16} aria-hidden="true" /> Download original</a>
      </div>
      {item.summary !== "Source preview available." && <p className="text-sm text-muted-foreground">{item.summary}</p>}
      {item.status === "parsed" && inlineImages.has(item.media_type) && (
        <Image src={preview} alt={`Preview of ${item.path.split("/").at(-1)}`} width={1280} height={720} unoptimized
          className="max-h-[40rem] w-full rounded-lg border border-border bg-background object-contain" />
      )}
      {item.status === "parsed" && ["video/mp4", "video/webm"].includes(item.media_type) && (
        <video src={preview} controls preload="metadata" aria-label="Source video" className="max-h-[40rem] w-full rounded-lg bg-black" />
      )}
      {item.status === "parsed" && item.media_type === "application/pdf" && (
        <a className="source-link" href={preview} target="_blank" rel="noopener noreferrer"><ExternalLink size={15} aria-hidden="true" /> Open PDF</a>
      )}
      {!!items.length && <div className="max-h-[34rem] overflow-auto rounded-lg border border-border text-sm" tabIndex={0} aria-label="Source excerpt">
        {item.preview?.kind === "table" ? (
          <table className="w-full text-left"><tbody>{items.map((row, index) => (
            <tr key={index} className="border-b border-border last:border-0">
              <th scope="row" className="whitespace-nowrap p-2 align-top text-muted-foreground">{String(row.sheet ?? "")} {String(row.row ?? "")}</th>
              {Array.isArray(row.cells) && row.cells.map((cell, column) => <td key={column} className="p-2 align-top">{String(cell)}</td>)}
            </tr>
          ))}</tbody></table>
        ) : <ul>{items.map((entry, index) => (
          <li key={index} className="border-b border-border p-3 last:border-0">
            <EvidenceLocator locator={Object.fromEntries(Object.entries(entry).filter(([key]) => ["page", "line", "row"].includes(key)))} />
            <p className="whitespace-pre-wrap break-words">{String(entry.text ?? entry.path ?? entry.name ?? "")}</p>
            {typeof entry.byte_size === "number" && <small className="text-muted-foreground">{displaySize(entry.byte_size)}</small>}
          </li>
        ))}</ul>}
      </div>}
      {metadata.length > 0 && <details className="text-sm">
        <summary className="cursor-pointer font-medium">Source metadata</summary>
        <dl className="mt-2 grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)] gap-x-5 gap-y-1 break-words">
          {metadata.map(([key, value]) => <MetadataField key={key} label={relationshipLabel(key)} value={String(value)} />)}
          <MetadataField label="SHA-256" value={item.sha256} />
        </dl>
      </details>}
      {(item.links.length > 0 || missingReferences.length > 0) && <section>
        <h3 className="text-sm font-semibold">Related sources</h3>
        <ul className="mt-2 divide-y divide-border text-sm">
          {item.links.map((link, index) => <li className="py-2" key={`${link.source_id}-${index}`}>
            <button className="text-left text-primary underline underline-offset-4" onClick={() => onLink(link.source_id, link.node_id)}>{link.path}</button>
            <p className="text-muted-foreground">{relationshipLabel(link.kind)}{link.status === "CANDIDATE" ? " · candidate" : ""}</p>
            <EvidenceLocator locator={link.locator} />
          </li>)}
          {missingReferences.map((reference, index) => <li className="break-words py-2" key={`${reference.path}-${index}`}>
            {reference.path} <small className="text-muted-foreground">· source path unresolved</small>
          </li>)}
        </ul>
      </section>}
    </article>
  );
}

function MetadataField({ label, value }: { label: string; value: string }) {
  return <><dt className="text-muted-foreground">{label}</dt><dd>{value}</dd></>;
}
