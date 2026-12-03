import Lean
namespace Passage

structure Window where
  start : Int
  finish : Int
  deriving DecidableEq, Lean.FromJson, Repr

structure Activity where
  id : String
  duration : Nat
  releases : List Int
  fixedStarts : List Int
  fixedFinishes : List Int
  deadlines : List Int
  windows : Option (List Window)
  deriving DecidableEq, Lean.FromJson, Repr

structure Edge where
  source : String
  target : String
  kind : String
  lag : Nat
  deriving DecidableEq, Lean.FromJson, Repr

def Edge.before (e : Edge) := if e.kind = "REQUIRES" then e.target else e.source
def Edge.after (e : Edge) := if e.kind = "REQUIRES" then e.source else e.target

structure Instance where
  activities : List Activity
  edges : List Edge
  deriving Lean.FromJson, Repr

structure Assignment where
  id : String
  start : Int
  finish : Int
  deriving DecidableEq, Lean.FromJson, Repr

def activityIds (i : Instance) := i.activities.map Activity.id

abbrev WellFormed (i : Instance) : Prop :=
  i.activities ≠ [] ∧ (activityIds i).Nodup ∧
  (∀ a ∈ i.activities, a.id ≠ "" ∧
    ∀ w ∈ a.windows.getD [], w.start ≤ w.finish) ∧
  (∀ e ∈ i.edges, (e.kind = "PRECEDES" ∨ e.kind = "REQUIRES") ∧
    e.source ∈ activityIds i ∧ e.target ∈ activityIds i)

/-- Search a finite list, retaining the checked facts for subsequent proof construction. -/
def witness {α : Type} (p : α → Prop) [DecidablePred p] :
    (xs : List α) → Option {x // x ∈ xs ∧ p x}
  | [] => none
  | a :: rest =>
    if h : p a then some ⟨a, by simp, h⟩
    else (witness p rest).map fun ⟨b, hb, hp⟩ => ⟨b, List.mem_cons_of_mem _ hb, hp⟩

end Passage
