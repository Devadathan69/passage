import Passage.Graph
namespace Passage

abbrev Separated (a b : Activity) (d : Int) : Prop :=
  ∀ wa ∈ alternatives a, ∀ wb ∈ alternatives b,
    ∃ lo ∈ lowers a wa, ∃ hi ∈ uppers b wb, hi < lo + d

theorem separated_impossible {a b : Activity} {d x y : Int}
    (bad : Separated a b d) (ha : Allows a x) (hb : Allows b y)
    (bound : x + d ≤ y) : False := by
  obtain ⟨wa, hwa, lows, _⟩ := ha
  obtain ⟨wb, hwb, _, highs⟩ := hb
  obtain ⟨lo, hlo, hi, hhi, hbad⟩ := bad wa hwa wb hwb
  have := lows lo hlo
  have := highs hi hhi
  omega

abbrev EmptyActivity (a : Activity) : Prop :=
  ∀ w ∈ alternatives a, ∃ lo ∈ lowers a w, ∃ hi ∈ uppers a w, hi < lo

theorem empty_impossible {a : Activity} {x : Int} (bad : EmptyActivity a)
    (ok : Allows a x) : False := by
  obtain ⟨w, hw, lows, highs⟩ := ok
  obtain ⟨lo, hlo, hi, hhi, hbad⟩ := bad w hw
  have := lows lo hlo
  have := highs hi hhi
  omega

def Impossible (i : Instance) : Prop := WellFormed i ∧ ¬ ∃ s, Model i s

def contradictionProof (i : Instance) (path : List String) : Option (PLift (Impossible i)) :=
  match path with
  | [] => none
  | u :: vs => do
    if wf : WellFormed i then
      let ⟨a, ha, hu⟩ ← witness (fun a : Activity => a.id = u) i.activities
      let ⟨w, walk⟩ ← certifyWalk i u vs
      let v := lastNode u vs
      let ⟨b, hb, hv⟩ ← witness (fun b : Activity => b.id = v) i.activities
      if bad : EmptyActivity a then
        return ⟨wf, fun ⟨s, m⟩ => empty_impossible bad ((allows_iff_times.mpr (m.activity a ha)))⟩
      else if cyc : u = v ∧ 0 < w then
        return ⟨wf, by
          rintro ⟨s, m⟩
          have step : s u + w ≤ s v := walk.propagates m
          rw [← cyc.1] at step
          have := cyc.2
          omega⟩
      else if bad : Separated a b w then
        return ⟨wf, by
          rintro ⟨s, m⟩
          apply separated_impossible bad ((allows_iff_times.mpr (m.activity a ha))) ((allows_iff_times.mpr (m.activity b hb)))
          rw [hu, hv]
          exact walk.propagates m⟩
      else none
    else none

def checkInfeasibility (i : Instance) (path : List String) := (contradictionProof i path).isSome

theorem infeasibilityChecker_sound {i : Instance} {path : List String}
    (h : checkInfeasibility i path = true) : Impossible i := checked _ h

end Passage
