import Passage.Types
namespace Passage

/-- Research predicate for two static, closed, axis-aligned rectangles in a
shared integer coordinate system. It does not model a swept or rotating load. -/
structure Rectangle where
  x : Int
  y : Int
  width : Nat
  height : Nat

def Rectangle.contains (r : Rectangle) (x y : Int) : Prop :=
  r.x ≤ x ∧ x ≤ r.x + r.width ∧ r.y ≤ y ∧ y ≤ r.y + r.height

def checkClearance (a b : Rectangle) (margin : Nat) : Bool :=
  decide (a.x + a.width + margin < b.x ∨ b.x + b.width + margin < a.x ∨
          a.y + a.height + margin < b.y ∨ b.y + b.height + margin < a.y)

/-- Every pair of points has a separating coordinate whose gap exceeds the margin. -/
theorem clearanceChecker_sound {a b : Rectangle} {margin : Nat}
    (h : checkClearance a b margin = true) (x y u v : Int)
    (ha : a.contains x y) (hb : b.contains u v) :
    x + margin < u ∨ u + margin < x ∨ y + margin < v ∨ v + margin < y := by
  obtain ⟨_, _, _, _⟩ := ha
  obtain ⟨_, _, _, _⟩ := hb
  have bounds := of_decide_eq_true h
  change a.x + a.width + margin < b.x ∨ b.x + b.width + margin < a.x ∨
    a.y + a.height + margin < b.y ∨ b.y + b.height + margin < a.y at bounds
  omega

end Passage
