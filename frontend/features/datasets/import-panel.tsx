"use client";

import { FilePlus2, FolderOpen, Upload } from "lucide-react";
import { useState, type InputHTMLAttributes } from "react";
import { Button } from "@/components/ui/button";
import { datasetApi, displaySize, type DatasetFile } from "./data";

const directoryMode = { webkitdirectory: "" } as InputHTMLAttributes<HTMLInputElement>;

export function DatasetImportPanel({ project, onComplete }: {
  project: string;
  onComplete: (datasetId: string) => void;
}) {
  const [files, setFiles] = useState<DatasetFile[]>([]);
  const [name, setName] = useState("");
  const [key, setKey] = useState("");
  const [count, setCount] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  function select(list: FileList | null) {
    if (!list?.length) return;
    const picked = Array.from(list);
    const folderName = picked[0].webkitRelativePath.split("/")[0];
    const entries = picked.map((file) => ({ file, path: file.webkitRelativePath.split("/").slice(1).join("/") || file.name }));
    setError(new Set(entries.map(({ path }) => path)).size < entries.length ? "The selection contains duplicate paths." : "");
    setName((folderName || "Dataset").slice(0, 120));
    setKey(crypto.randomUUID());
    setFiles(entries);
    setCount(0);
  }

  async function run() {
    setBusy(true);
    setError("");
    // Retain successful artifact IDs when any upload fails so retry only sends missing files.
    const entries = files.map((file) => ({ ...file }));
    const pending = entries.filter((file) => !file.artifactId);
    let next = 0;
    let failure: unknown;
    async function transfer() {
      while (next < pending.length && !failure) {
        const item = pending[next++];
        try {
          item.artifactId = (await datasetApi.upload(project, item.file)).artifact_id;
          setCount((value) => value + 1);
        } catch (error) { failure = error; }
      }
    }
    try {
      await Promise.all(Array.from({ length: Math.min(3, pending.length) }, transfer));
      if (failure) throw failure;
      const job = await datasetApi.start(project, name.trim(), entries, key);
      setFiles([]);
      setCount(0);
      onComplete(job.job_id);
    } catch (error) {
      setFiles(entries);
      setError(error instanceof Error ? error.message : "Import could not start.");
    } finally { setBusy(false); }
  }

  return (
    <details className="rounded-lg border border-border bg-card p-4">
      <summary className="cursor-pointer text-sm font-semibold">Import dataset</summary>
      <div className="mt-4 grid gap-3 text-sm">
        <p className="text-muted-foreground">Choose a folder or files. PASSAGE catalogs the sources and builds available model and graph previews.</p>
        <div className="flex flex-wrap gap-3">
          <label className="inline-flex min-h-10 cursor-pointer items-center gap-2 rounded-lg border border-border px-3 focus-within:outline-2">
            <FolderOpen size={16} aria-hidden="true" /> Choose folder
            <input {...directoryMode} className="sr-only" type="file" multiple disabled={busy} onChange={(event) => select(event.target.files)} />
          </label>
          <label className="inline-flex min-h-10 cursor-pointer items-center gap-2 rounded-lg border border-border px-3 focus-within:outline-2">
            <FilePlus2 size={16} aria-hidden="true" /> Choose files
            <input className="sr-only" type="file" multiple disabled={busy} onChange={(event) => select(event.target.files)} />
          </label>
        </div>
        {files.length > 0 && <>
          <label className="label">Dataset name <input value={name} onChange={(event) => setName(event.target.value)} maxLength={120} disabled={busy} /></label>
          <p>{files.length.toLocaleString()} files · {displaySize(files.reduce((total, item) => total + item.file.size, 0))}</p>
          {busy && <div role="status">
            <progress className="w-full accent-primary" value={count} max={files.length} />
            {count} of {files.length} files uploaded
          </div>}
          <Button className="w-fit" disabled={busy || !name.trim() || new Set(files.map(({ path }) => path)).size < files.length}
            onClick={() => void run()}>
            <Upload size={16} aria-hidden="true" /> {busy ? "Importing…" : error ? "Retry import" : "Start import"}
          </Button>
        </>}
        {error && <p className="text-destructive" role="alert">{error}</p>}
      </div>
    </details>
  );
}
