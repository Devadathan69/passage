import Passage.Graph
namespace Passage

inductive Reachable (i : Instance) (origin : String) : String → Prop where
  | refl : Reachable i origin origin
  | step (e : Edge) (he : e ∈ i.edges) : Reachable i origin e.before → Reachable i origin e.after

theorem Walk.reachableFrom {i : Instance} {origin u : String} {vs : List String} {w : Int}
    (path : Walk i u vs w) (first : Reachable i origin u) :
    Reachable i origin (lastNode u vs) := by
  induction path with
  | nil => exact first
  | cons _ _ _ e he hb hf _ ih =>
    apply ih
    rw [← hf]
    apply Reachable.step e he
    rwa [hb]

def endpoint (origin : String) : List String → String
  | [] => origin
  | u :: vs => lastNode u vs

private def memberProof (i : Instance) (origin : String) (path : List String) :
    Option (PLift (Reachable i origin (endpoint origin path))) :=
  match path with
  | [] => none
  | u :: vs => do
    if h : origin = u then
      let ⟨_, walk⟩ ← certifyWalk i u vs
      return ⟨walk.reachableFrom (h ▸ Reachable.refl)⟩
    else none

def CompleteReachability (i : Instance) (origin : String) (paths : List (List String)) : Prop :=
  WellFormed i ∧ origin ∈ activityIds i ∧
  ∀ v, v ∈ paths.map (endpoint origin) ↔ Reachable i origin v

def reachableProof (i : Instance) (origin : String) (paths : List (List String)) :
    Option (PLift (CompleteReachability i origin paths)) := do
  let nodes := paths.map (endpoint origin)
  if wf : WellFormed i ∧ origin ∈ activityIds i then
    if exactPaths : ∀ p ∈ paths, (memberProof i origin p).isSome = true then
      if closed : origin ∈ nodes ∧ nodes.Nodup ∧
          ∀ e ∈ i.edges, e.before ∈ nodes → e.after ∈ nodes then
        return ⟨wf.1, wf.2, by
          intro v
          constructor
          · intro hv
            obtain ⟨p, hp, rfl⟩ := List.mem_map.mp hv
            exact checked _ (exactPaths p hp)
          · intro reached
            induction reached with
            | refl => exact closed.1
            | step e he _ ih => exact closed.2.2 e he ih⟩
      else none
    else none
  else none

def checkReachable (i : Instance) (origin : String) (paths : List (List String)) :=
  (reachableProof i origin paths).isSome

theorem reachableChecker_sound {i : Instance} {origin : String} {paths : List (List String)}
    (h : checkReachable i origin paths = true) : CompleteReachability i origin paths := checked _ h

end Passage
