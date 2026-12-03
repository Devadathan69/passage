"""Build the pinned verifier, execute Lean tests and audit the kernel dependencies."""

import re
import subprocess
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1] / "verification"
THEOREMS = {
    f"Passage.{kind}Checker_sound"
    for kind in (
        "schedule",
        "infeasibility",
        "dependency",
        "access",
        "recovery",
        "reachable",
        "clearance",
    )
}
FOUNDATIONS = {"propext", "Quot.sound"}


def main():
    for base in (PROJECT / "Passage", PROJECT / "Tests", PROJECT / "Passage.lean"):
        for source in [base] if base.is_file() else base.rglob("*.lean"):
            if re.search(
                r"\b(?:sorry|admit|axiom|native_decide|implemented_by|extern|unsafe)\b",
                source.read_text(),
            ):
                raise SystemExit(
                    f"Prohibited declaration or proof shortcut in {source.relative_to(PROJECT)}"
                )
    subprocess.run(
        ["lake", "--wfail", "build", "Passage", "passage_verify"],
        check=True,
        cwd=PROJECT,
    )
    audit = subprocess.run(
        ["lake", "env", "lean", "Tests/Soundness.lean"],
        check=True,
        cwd=PROJECT,
        text=True,
        stdout=subprocess.PIPE,
    ).stdout
    print(audit, end="")
    checked = set()
    for name, dependencies in re.findall(
        r"'([^']+)' (?:depends on axioms:\s*\[([^\]]*)\]|does not depend on any axioms)",
        audit,
    ):
        unexpected = {
            s.strip() for s in dependencies.split(",") if s.strip()
        } - FOUNDATIONS
        if unexpected:
            raise SystemExit(f"{name} uses unexpected axioms {unexpected}")
        checked.add(name)
    if not THEOREMS <= checked:
        raise SystemExit(f"Missing axiom audits for {sorted(THEOREMS - checked)}")


if __name__ == "__main__":
    main()
