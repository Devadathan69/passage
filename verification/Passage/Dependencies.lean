import Passage.Constraints
namespace Passage

/-- A nonempty modeled window union suffices to imply finish-before-closure even
if the edge claimed by discovery has never been inserted in the graph. -/
def AccessClaim (i : Instance) (movement closure : String) : Prop :=
  WellFormed i ∧ movement ≠ closure ∧ ∃ a ∈ i.activities, a.id = movement ∧
    ∀ s, Model i s → s movement + a.duration ≤ s closure

abbrev EndsBefore (a b : Activity) : Prop :=
  ∀ wa ∈ alternatives a, ∀ wb ∈ alternatives b,
    ∃ lo ∈ lowers b wb, ∀ w ∈ wa.toList, w.finish ≤ lo

def accessProof (i : Instance) (movement closure : String) :
    Option (PLift (AccessClaim i movement closure)) := do
  let ⟨a, ha, hm⟩ ← witness (fun a : Activity => a.id = movement) i.activities
  let ⟨b, hb, hc⟩ ← witness (fun b : Activity => b.id = closure) i.activities
  if wf : WellFormed i then
    if distinct : movement ≠ closure then
      if region : (∀ wa ∈ alternatives a, wa.isSome = true) ∧ alternatives a ≠ [] ∧ alternatives b ≠ [] then
        if early : EndsBefore a b then
          return ⟨wf, distinct, a, ha, hm, by
            intro s model
            obtain ⟨wa, hwa, _, highs⟩ := (allows_iff_times.mpr (model.activity a ha))
            obtain ⟨wb, hwb, lows, _⟩ := (allows_iff_times.mpr (model.activity b hb))
            obtain ⟨lo, hlo, h⟩ := early wa hwa wb hwb
            have l := lows lo hlo
            rw [hc] at l
            cases wa with
            | none => have absurd := region.1 none hwa; contradiction
            | some w =>
              have ends := h w (by simp)
              have cap := highs (w.finish - (a.duration : Int)) (by simp [uppers])
              rw [hm] at cap
              omega⟩
        else none
      else none
    else none
  else none

def checkAccess (i : Instance) (movement closure : String) :=
  (accessProof i movement closure).isSome

theorem accessChecker_sound {i : Instance} {movement closure : String}
    (h : checkAccess i movement closure = true) : AccessClaim i movement closure := checked _ h

end Passage
