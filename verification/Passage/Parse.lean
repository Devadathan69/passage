import Lean
open Lean Std.Internal.Parsec Std.Internal.Parsec.String
namespace Passage

private def codeUnit : Parser Nat := do
  let a ← Json.Parser.hexChar
  let b ← Json.Parser.hexChar
  let c ← Json.Parser.hexChar
  let d ← Json.Parser.hexChar
  return 4096*a + 256*b + 16*c + d

private def quotedChar : Parser Char := do
  let c ← peek!
  if c = '"' then fail "End of string"
  skip
  if c != '\\' then
    if c.toNat < 32 then fail "Control character"
    return c
  if (← peek!) != 'u' then return ← Json.Parser.escapedChar
  skip
  let hi ← codeUnit
  if hi < 0xD800 || hi > 0xDFFF then return Char.ofNat hi
  if hi > 0xDBFF then fail "Unpaired low surrogate"
  skipString "\\u"
  let lo ← codeUnit
  unless 0xDC00 ≤ lo && lo ≤ 0xDFFF do fail "Unpaired high surrogate"
  return Char.ofNat (0x10000 + (hi - 0xD800) * 1024 + lo - 0xDC00)

private def quoted : Parser String := skipChar '"' *> manyChars quotedChar <* skipChar '"'

private def sequenceOf {α : Type} (endChar : Char) (item : Parser α) : Parser (Array α) := do
  ws
  if (← peek!) = endChar then
    skip
    return #[]
  let first ← item <* ws
  let others ← many (skipChar ',' *> ws *> item <* ws)
  ws
  skipChar endChar
  return #[first] ++ others

/-- The wire grammar uses integer tokens only. Reject duplicate object keys before
the standard JSON object representation can silently coalesce them. -/
private def value : Nat → Parser Json
  | 0 => fail "Excessive JSON nesting"
  | n + 1 => do
    let c ← peek!
    if c = '{' then
      skip
      let pairs ← sequenceOf '}' do
        let k ← quoted
        ws
        skipChar ':'
        ws
        return (k, ← value n)
      let obj := Json.mkObj pairs.toList
      if let .obj tree := obj then
        if tree.size != pairs.size then fail "Duplicate key"
      return obj
    else if c = '[' then
      skip
      return Json.arr (← sequenceOf ']' (value n))
    else if c = '-' || c.isDigit then
      let sign ← Json.Parser.numSign
      return toJson (sign * (← Json.Parser.nat))
    else if c = '"' then
      return Json.str (← quoted)
    else if c = 'n' then
      skipString "null"
      return Json.null
    else fail "Unsupported value"

def parseDocument (s : String) : Except String Json := Parser.run (ws *> value 32 <* ws <* eof) s

end Passage
