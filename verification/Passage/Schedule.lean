import Passage.Types
namespace Passage

/-- One chosen access interval must contain the entire activity. An absent constraint
is a single unrestricted alternative. An explicitly empty union admits no start. -/
def alternatives (a : Activity) : List (Option Window) :=
  match a.windows with
  | none => [none]
  | some ws => ws.map some

def lowers (a : Activity) (w : Option Window) : List Int :=
  a.releases ++ a.fixedStarts ++ (a.fixedFinishes.map (· - (a.duration : Int))) ++
  (w.toList.map Window.start)

def uppers (a : Activity) (w : Option Window) : List Int :=
  a.fixedStarts ++ ((a.fixedFinishes ++ a.deadlines).map (· - (a.duration : Int))) ++
  (w.toList.map fun x => x.finish - (a.duration : Int))

abbrev Allows (a : Activity) (s : Int) : Prop :=
  ∃ w ∈ alternatives a, (∀ l ∈ lowers a w, l ≤ s) ∧ (∀ u ∈ uppers a w, s ≤ u)

/-- Direct contract semantics in terms of start and finish; independent of the
checker’s reduction of fixed dates and windows to lower/upper start bounds. -/
structure ActivityTimes (a : Activity) (s : Int) : Prop where
  release : ∀ t ∈ a.releases, t ≤ s
  fixedStart : ∀ t ∈ a.fixedStarts, s = t
  fixedFinish : ∀ t ∈ a.fixedFinishes, s + a.duration = t
  deadline : ∀ t ∈ a.deadlines, s + a.duration ≤ t
  window : ∃ k ∈ alternatives a, ∀ w ∈ k.toList, w.start ≤ s ∧ s + a.duration ≤ w.finish

theorem allows_iff_times {a : Activity} {s : Int} : Allows a s ↔ ActivityTimes a s := by
  constructor
  · rintro ⟨k, hk, low, high⟩
    refine ⟨fun t h => low t (by simp [lowers, h]), ?_, ?_, ?_, ⟨k, hk, ?_⟩⟩
    · intro t h
      exact Int.le_antisymm (high t (by simp [uppers, h])) (low t (by simp [lowers, h]))
    · intro t h
      have memL : t - (a.duration : Int) ∈ a.fixedFinishes.map (· - (a.duration : Int)) := List.mem_map.mpr ⟨t, h, rfl⟩
      have l := low (t - (a.duration : Int)) (by simp [lowers, memL])
      have r := high (t - (a.duration : Int)) (by simp [uppers, h])
      omega
    · intro t h
      have r := high (t - (a.duration : Int)) (by simp [uppers, h])
      omega
    · intro w hw
      have memL : w.start ∈ k.toList.map Window.start := List.mem_map.mpr ⟨w, hw, rfl⟩
      have l := low w.start (by simp [lowers, memL])
      have memU : w.finish - (a.duration : Int) ∈ k.toList.map (fun x => x.finish - (a.duration : Int)) :=
        List.mem_map.mpr ⟨w, hw, rfl⟩
      have r := high (w.finish - (a.duration : Int)) (by simp [uppers, memU])
      exact ⟨l, by omega⟩
  · intro h
    obtain ⟨k, hk, fits⟩ := h.window
    refine ⟨k, hk, ?_, ?_⟩
    · intro t ht
      simp only [lowers, List.mem_append, List.mem_map] at ht
      rcases ht with ((hr | hs) | ⟨f, hf, rfl⟩) | ⟨w, hw, rfl⟩
      · exact h.release _ hr
      · have := h.fixedStart _ hs; omega
      · have := h.fixedFinish _ hf; omega
      · exact (fits _ hw).1
    · intro t ht
      simp only [uppers, List.mem_append, List.mem_map] at ht
      rcases ht with (hs | ⟨f, hf | hd, rfl⟩) | ⟨w, hw, rfl⟩
      · have := h.fixedStart _ hs; omega
      · have := h.fixedFinish _ hf; omega
      · have := h.deadline _ hd; omega
      · have := (fits _ hw).2; omega

/-- A model assigns one integer start per ID. Each finish is the start plus the
fixed duration. The model is independent of any particular certificate representation. -/
structure Model (i : Instance) (s : String → Int) : Prop where
  activity : ∀ a ∈ i.activities, ActivityTimes a (s a.id)
  precedence : ∀ e ∈ i.edges, ∀ a ∈ i.activities, a.id = e.before →
    s e.before + a.duration + e.lag ≤ s e.after

def slot (xs : List Assignment) (id : String) : Assignment :=
  (xs.find? (fun x => x.id == id)).getD ⟨"", 0, 0⟩

abbrev Coverage (i : Instance) (xs : List Assignment) : Prop :=
  (xs.map Assignment.id).Nodup ∧
  (∀ x ∈ xs, x.id ∈ activityIds i) ∧
  (∀ a ∈ i.activities, a.id ∈ xs.map Assignment.id)

def ValidSchedule (i : Instance) (xs : List Assignment) : Prop :=
  WellFormed i ∧ Coverage i xs ∧
  (∀ a ∈ i.activities, (slot xs a.id).finish = (slot xs a.id).start + a.duration) ∧
  Model i (fun id => (slot xs id).start)

def checkSchedule (i : Instance) (xs : List Assignment) : Bool :=
  let s := fun id => (slot xs id).start
  decide (WellFormed i ∧ Coverage i xs ∧
    (∀ a ∈ i.activities, (slot xs a.id).finish = s a.id + a.duration) ∧
    (∀ a ∈ i.activities, Allows a (s a.id)) ∧
    (∀ e ∈ i.edges, ∀ a ∈ i.activities, a.id = e.before →
      s e.before + a.duration + e.lag ≤ s e.after))

theorem scheduleChecker_sound {i : Instance} {xs : List Assignment}
    (h : checkSchedule i xs = true) : ValidSchedule i xs := by
  obtain ⟨wf, coverage, duration, times, edges⟩ := of_decide_eq_true h
  exact ⟨wf, coverage, duration, ⟨fun a ha => allows_iff_times.mp (times a ha), edges⟩⟩

/-- The hypothetical branch and its fixed intervention activities share schedule semantics. -/
theorem recoveryChecker_sound {i : Instance} {xs : List Assignment}
    (h : checkSchedule i xs = true) : ValidSchedule i xs := scheduleChecker_sound h

end Passage
