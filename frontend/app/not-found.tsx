import Link from "next/link";

export default function NotFound() {
  return (
    <div className="space-y-3">
      <h1 className="text-2xl font-semibold">Page unavailable</h1>
      <Link className="text-primary underline underline-offset-4" href="/">Project overview</Link>
    </div>
  );
}
