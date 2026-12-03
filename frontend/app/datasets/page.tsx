import { Suspense } from "react";
import { DatasetWorkspace } from "@/features/datasets/workspace";

export const metadata = { title: "Dataset workspace" };

export default function DatasetPage() {
  return <Suspense fallback={<p role="status">Loading dataset workspace…</p>}><DatasetWorkspace /></Suspense>;
}
