"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { readReplay } from "./data";

export function ReplayFile() {
  const [message, setMessage] = useState("");
  const client = useQueryClient(),
    router = useRouter();
  async function open(file: File) {
    try {
      if (file.size > 16 * 1024 * 1024)
        throw new Error("Choose a replay smaller than 16 MiB.");
      const result = await readReplay(JSON.parse(await file.text()));
      const id = crypto.randomUUID();
      client.setQueryData(["imported-replay", id], result);
      router.push("/twin?example=local&file=" + id);
      setMessage("");
    } catch {
      setMessage(
        "This file could not be opened. Use a version 1.0 Atlas replay with consistent project and world IDs.",
      );
    }
  }
  return (
    <details className="panel">
      <summary>Open a recomputed Atlas run</summary>
      <p>
        Set a new arrival, closure date or cabinet width with the Python
        exporter. Load its JSON here to inspect the new result in this session.
      </p>
      <pre>
        python -m benchmarks.workspace --arrival 2026-12-12T08:00:00+05:30
        --output var/earlier.json
      </pre>
      <label className="label">
        Local replay file
        <input
          type="file"
          accept=".json"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) void open(f);
          }}
        />
      </label>
      {message && <p role="alert">{message}</p>}
    </details>
  );
}
