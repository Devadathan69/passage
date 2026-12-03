import Passage.Dependencies
import Passage.Reachability
open Lean
namespace Passage

private def fields (j : Json) (expected : List String) : Except String Unit := do
  let o ← j.getObj?
  let keys := o.fold (fun (ks : List String) k _ => k :: ks) []
  unless keys.length = expected.length && expected.all (fun k => keys.contains k) do
    throw "Unknown or missing protocol field"

private def parseInstance (j : Json) : Except String Instance := do
  fields j ["activities", "edges"]
  for a in ← (← j.getObjVal? "activities").getArr? do
    fields a ["id", "duration", "releases", "fixedStarts", "fixedFinishes", "deadlines", "windows"]
    let ws ← a.getObjVal? "windows"
    if ws != Json.null then
      for w in ← ws.getArr? do fields w ["start", "finish"]
  for e in ← (← j.getObjVal? "edges").getArr? do fields e ["source", "target", "kind", "lag"]
  fromJson? j

def evaluate (j : Json) : Except String (Bool × String) := do
  fields j ["kind", "instance", "certificate"]
  let kind ← (← j.getObjVal? "kind").getStr?
  let i ← parseInstance (← j.getObjVal? "instance")
  let c ← j.getObjVal? "certificate"
  match kind with
  | "schedule" | "recovery" =>
    fields c ["assignments"]
    let assignments ← c.getObjVal? "assignments"
    for a in ← assignments.getArr? do fields a ["id", "start", "finish"]
    let xs ← fromJson? assignments
    return (checkSchedule i xs, if kind = "recovery" then "Passage.recoveryChecker_sound"
                               else "Passage.scheduleChecker_sound")
  | "dependency" | "infeasibility" =>
    fields c ["path"]
    let path ← c.getObjValAs? (List String) "path"
    if kind = "dependency" then return (checkDependency i path, "Passage.dependencyChecker_sound")
    else return (checkInfeasibility i path, "Passage.infeasibilityChecker_sound")
  | "reachable" =>
    fields c ["origin", "paths"]
    let origin ← c.getObjValAs? String "origin"
    let paths ← c.getObjValAs? (List (List String)) "paths"
    return (checkReachable i origin paths, "Passage.reachableChecker_sound")
  | "access" =>
    fields c ["movement", "closure"]
    let movement ← c.getObjValAs? String "movement"
    let closure ← c.getObjValAs? String "closure"
    return (checkAccess i movement closure, "Passage.accessChecker_sound")
  | _ => throw "Unsupported certificate kind"

def response (accepted : Bool) (thm : String) : Json := Json.mkObj [
  ("accepted", toJson accepted), ("theorem", toJson thm), ("version", toJson "1"),
  ("toolchain", toJson Lean.versionString)]

end Passage
