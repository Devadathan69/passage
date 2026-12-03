import Passage
open Passage

#print axioms scheduleChecker_sound
#print axioms infeasibilityChecker_sound
#print axioms dependencyChecker_sound
#print axioms accessChecker_sound
#print axioms recoveryChecker_sound

private def move : Activity := ⟨"move", 4, [10], [], [], [], some [⟨8, 14⟩]⟩
private def wall : Activity := ⟨"wall", 2, [], [14], [], [], none⟩
private def site : Instance := ⟨[move, wall], [⟨"wall", "move", "REQUIRES", 0⟩]⟩

#guard checkSchedule site [⟨"move", 10, 14⟩, ⟨"wall", 14, 16⟩]
#guard !checkSchedule site [⟨"move", 10, 14⟩]
#guard !checkSchedule site [⟨"move", 10, 14⟩, ⟨"move", 10, 14⟩, ⟨"wall", 14, 16⟩]
#guard checkDependency site ["move", "wall"]
#guard !checkDependency site ["wall", "move"]
#guard checkAccess {site with edges := []} "move" "wall"
#guard !checkAccess {site with activities := [{move with windows := some [⟨8, 14⟩, ⟨20,30⟩]}, wall]}
  "move" "wall"
#guard !checkInfeasibility site ["move", "wall"]
#guard checkInfeasibility {site with activities := [{move with releases := [11]}, wall]} ["move"]
#guard checkInfeasibility {site with activities := [move, {wall with fixedStarts := [13, 14]}]} ["wall"]
#guard checkInfeasibility {site with activities := [move, {wall with fixedStarts := [13]}]} ["move", "wall"]
#guard checkInfeasibility {site with edges := site.edges ++ [⟨"wall", "move", "PRECEDES", 0⟩]}
  ["move", "wall", "move"]
#guard !checkSchedule {site with edges := [⟨"wall", "move", "CONTAINS", 0⟩]}
  [⟨"move", 10, 14⟩, ⟨"wall", 14, 16⟩]

#print axioms reachableChecker_sound
#guard checkReachable site "move" [["move"], ["move", "wall"]]
#guard !checkReachable site "move" [["move"]]
#guard !checkReachable site "wall" [["wall"], ["wall", "move"]]

#print axioms clearanceChecker_sound
#guard checkClearance ⟨0, 0, 10, 5⟩ ⟨13, 1, 5, 5⟩ 2
#guard !checkClearance ⟨0, 0, 10, 5⟩ ⟨12, 1, 5, 5⟩ 2

private def point : Activity := ⟨"pin", 0, [], [0], [], [], none⟩
private def loopSite : Instance := ⟨[point], [⟨"pin", "pin", "PRECEDES", 0⟩]⟩
#guard checkSchedule loopSite [⟨"pin", 0, 0⟩]
#guard !checkInfeasibility loopSite ["pin", "pin"]
#guard checkInfeasibility {loopSite with edges := loopSite.edges ++ [⟨"pin", "pin", "PRECEDES", 1⟩]}
  ["pin", "pin"]

#guard (parseDocument "{ \"n\" : [1, -2 ] }").isOk
#guard !(parseDocument "{\"n\":1,\"n\":2}").isOk
#guard !(parseDocument "[1.0]").isOk
#guard !(parseDocument "[1e9]").isOk
#guard !(parseDocument "\"\\ud800\"").isOk
#guard (parseDocument "\"\\ud83d\\ude80\"").toOption == (parseDocument "\"🚀\"").toOption
