import type { World } from "../viewer/data";
import { when } from "../viewer/data";

export function ActivityTimeline({ world }: { world: World }) {
  const s = world.snapshot,
    impact = world.analysis?.impact,
    zone = s.project.timezone;
  const tags = new Map(s.entities.map((e) => [e.entity_id, e.canonical_tag]));
  const projections = new Map(impact?.schedule.map((a) => [a.activity_id, a]));
  const rows = s.activities.map((a) => ({
    activity: a,
    projection: projections.get(a.activity_id),
  }));
  let start = Infinity,
    end = -Infinity;
  for (const { activity, projection } of rows) {
    for (const t of [
      activity.planned?.start,
      activity.planned?.end,
      projection?.projected_start,
      projection?.projected_finish,
    ])
      if (t) {
        const time = Date.parse(t);
        start = Math.min(start, time);
        end = Math.max(end, time);
      }
  }
  if (!rows.length) return <p>No scheduled activities in this version.</p>;
  function bar(from?: string | null, to?: string | null, planned = true) {
    if (!from || !to || !Number.isFinite(start)) return null;
    const offset =
      (100 * (Date.parse(from) - start)) / Math.max(end - start, 1);
    const width =
      (100 * (Date.parse(to) - Date.parse(from))) / Math.max(end - start, 1);
    return (
      <div
        className="relative my-1 h-1.5 rounded bg-[#263742]"
        aria-hidden="true"
      >
        <div
          className={
            "absolute h-full min-w-px rounded " +
            (planned ? "bg-[#8999a5]" : "bg-[#67d4c1]")
          }
          style={{ left: offset + "%", width: width + "%" }}
        />
      </div>
    );
  }
  return (
    <div className="my-3">
      {Number.isFinite(start) && (
        <p className="flex flex-wrap justify-between gap-2">
          <span>{when(new Date(start).toISOString(), zone)}</span>
          <span>{when(new Date(end).toISOString(), zone)}</span>
        </p>
      )}
      {rows.map(({ activity: a, projection: p }) => (
        <div key={a.activity_id} className="border-b border-border py-2">
          <h3>{tags.get(a.activity_id) ?? a.activity_id}</h3>
          {a.planned && (
            <>
              <small>
                Planned · {when(a.planned.start, zone)} to{" "}
                {when(a.planned.end, zone)}
              </small>
              {bar(a.planned.start, a.planned.end)}
            </>
          )}
          {p?.projected_start && p.projected_finish && (
            <>
              <small>
                Projected · {when(p.projected_start, zone)} to{" "}
                {when(p.projected_finish, zone)}
                {p.total_float_s != null &&
                  " · " + (p.total_float_s / 86400).toFixed(1) + " d float"}
              </small>
              {bar(p.projected_start, p.projected_finish, false)}
            </>
          )}
        </div>
      ))}
      {!!impact?.critical_path_ids.length && (
        <div className="mt-3">
          <h3>Computed critical path</h3>
          <p>
            {impact.critical_path_ids
              .map((id) => tags.get(id) ?? id)
              .join(" → ")}
          </p>
        </div>
      )}
      {impact?.status === "INFEASIBLE_IN_MODEL" && (
        <p>Projected dates are unavailable for this infeasible schedule.</p>
      )}
    </div>
  );
}
