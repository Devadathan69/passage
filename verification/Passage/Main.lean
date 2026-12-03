import Passage.Serialization
import Passage.Parse
open Lean Passage

private def inputDocument : IO (Option String) := do
  let stdin ← IO.getStdin
  let mut bytes := ByteArray.empty
  repeat
    let chunk ← stdin.read 65536
    if chunk.isEmpty then break
    if bytes.size + chunk.size > 8 * 1024 * 1024 then return none
    bytes := bytes ++ chunk
  return String.fromUTF8? bytes

def main : IO Unit := do
  let raw ← inputDocument
  let result := parseDocument (raw.getD "") >>= evaluate
  let out := match result with
    | .ok (accepted, name) => response accepted name
    | .error _ => response false ""
  (← IO.getStdout).putStrLn out.compress
