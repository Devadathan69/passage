import Passage.Schedule
namespace Passage

def lastNode (u : String) : List String → String
  | [] => u
  | v :: vs => lastNode v vs

/-- The vertex sequence itself is part of the proposition. Every hop uses an
actual, direction-normalized edge and its source activity's duration. -/
inductive Walk (i : Instance) : String → List String → Int → Prop where
  | nil (u : String) : Walk i u [] 0
  | cons {u v : String} {vs : List String} {weight : Int}
      (a : Activity) (ha : a ∈ i.activities) (hu : a.id = u)
      (e : Edge) (he : e ∈ i.edges) (hb : e.before = u) (hf : e.after = v)
      (tail : Walk i v vs weight) : Walk i u (v :: vs) (a.duration + (e.lag : Int) + weight)

theorem Walk.propagates {i : Instance} {u : String} {vs : List String} {w : Int}
    (path : Walk i u vs w) {s : String → Int} (m : Model i s) :
    s u + w ≤ s (lastNode u vs) := by
  induction path with
  | nil => simp [lastNode]
  | cons a ha hu e he hb hf tail ih =>
    have step := m.precedence e he a ha (hu.trans hb.symm)
    rw [hb, hf] at step
    simp only [lastNode]
    omega

private def strongest (i : Instance) (u v : String) :
    Option {e : Edge // e ∈ i.edges ∧ e.before = u ∧ e.after = v} :=
  i.edges.attach.foldl (fun best candidate =>
    if correct : candidate.val.before = u ∧ candidate.val.after = v then
      let next := some ⟨candidate.val, candidate.property, correct⟩
      match best with
      | none => next
      | some old => if old.val.lag < candidate.val.lag then next else best
    else best) none

def certifyWalk (i : Instance) (u : String) :
    (vs : List String) → Option {w : Int // Walk i u vs w}
  | [] => some ⟨0, .nil u⟩
  | v :: vs => do
    let ⟨a, ha, hu⟩ ← witness (fun a : Activity => a.id = u) i.activities
    let ⟨e, he, hb, hf⟩ ← strongest i u v
    let ⟨_, tail⟩ ← certifyWalk i v vs
    return ⟨_, .cons a ha hu e he hb hf tail⟩

def PathClaim (i : Instance) (path : List String) : Prop :=
  WellFormed i ∧ ∃ u v vs w, path = u :: v :: vs ∧ Walk i u (v :: vs) w ∧
    ∀ s, Model i s → s u + w ≤ s (lastNode v vs)

def dependencyProof (i : Instance) (path : List String) : Option (PLift (PathClaim i path)) :=
  match path with
  | u :: v :: vs => do
    if wf : WellFormed i then
      let ⟨w, walk⟩ ← certifyWalk i u (v :: vs)
      return ⟨wf, u, v, vs, w, rfl, walk, fun _ m => walk.propagates m⟩
    else none
  | _ => none

theorem checked {p : Prop} (x : Option (PLift p)) (h : x.isSome = true) : p := by
  cases x with
  | none => contradiction
  | some proof => exact proof.down

def checkDependency (i : Instance) (path : List String) := (dependencyProof i path).isSome

theorem dependencyChecker_sound {i : Instance} {path : List String}
    (h : checkDependency i path = true) : PathClaim i path := checked _ h

end Passage
