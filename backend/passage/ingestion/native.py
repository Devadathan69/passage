"""Run native file conversion in a separate, bounded process."""

import json
import os
import subprocess
import sys
from pathlib import Path

from passage.application.errors import unavailable

PARSER_ENV = ("PATH", "PYTHONPATH", "SYSTEMROOT", "WINDIR", "LD_LIBRARY_PATH", "LANG", "LC_ALL")
MAX_OUTPUT = 32 * 1024 * 1024
TIMEOUT_SECONDS = 45
PACKAGE_ROOT = Path(__file__).resolve().parents[2]
DEPENDENCY_UNAVAILABLE = 69


def run_parser(kind: str, directory: Path) -> None:
    environment = {key: os.environ[key] for key in PARSER_ENV if key in os.environ}
    environment.update(
        OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", PYTHONDONTWRITEBYTECODE="1",
        PYTHONPATH=str(PACKAGE_ROOT),
    )
    try:
        subprocess.run(
            [sys.executable, "-m", "passage.ingestion.native", kind, str(directory)],
            cwd=PACKAGE_ROOT,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=TIMEOUT_SECONDS,
        )
    except OSError as error:
        raise unavailable() from error
    except subprocess.SubprocessError as error:
        if (
            isinstance(error, subprocess.CalledProcessError)
            and error.returncode == DEPENDENCY_UNAVAILABLE
        ):
            raise unavailable() from error
        raise ValueError(
            "This source exceeds supported parser limits or could not be read."
        ) from error


def cap_resources() -> None:
    if os.name == "posix":
        import resource

        budgets = (
            (resource.RLIMIT_CPU, TIMEOUT_SECONDS),
            (resource.RLIMIT_AS, 2 * 1024**3),
            (resource.RLIMIT_FSIZE, MAX_OUTPUT),
        )
        for limit, budget in budgets:
            _, hard = resource.getrlimit(limit)
            value = budget if hard == resource.RLIM_INFINITY else min(budget, hard)
            resource.setrlimit(limit, (value, value))


def parse_ifc(directory: Path) -> None:
    from passage.contracts.geometry import IfcImportInput
    from passage.intelligence.bim import glb_bytes
    from passage.intelligence.bim import parse_ifc as convert

    input_path = directory / "request.json"
    options = directory / "conversion.json"
    allow_partial = options.is_file() and json.loads(options.read_bytes())["allow_partial"]
    result = convert(
        IfcImportInput.model_validate_json(input_path.read_bytes()), allow_partial=allow_partial,
    )
    # Only evidence/manifest JSON and the generated GLB cross the process boundary.
    if result.meshes:
        (directory / "model.glb").write_bytes(glb_bytes(result.meshes))
    (directory / "result.json").write_text(
        result.model_dump_json(exclude={"meshes"}), encoding="utf-8"
    )


def preflight_ifc(directory: Path) -> None:
    from passage.intelligence.bim.discovery import inspect_ifc

    request = json.loads((directory / "preflight.json").read_bytes())
    source_path = Path(request.pop("source_path", directory / "source.ifc"))
    result = inspect_ifc(source_path, **request)
    (directory / "result.json").write_text(result.model_dump_json(), encoding="utf-8")


def parse_pdf(directory: Path) -> None:
    from passage.ingestion.documents import read_pdf_pages

    with (directory / "result.json").open("w", encoding="utf-8") as output:
        json.dump(read_pdf_pages(directory / "source.pdf"), output)


def main() -> None:
    kind, path = sys.argv[1:]
    cap_resources()
    parser = {"ifc": parse_ifc, "ifc_preflight": preflight_ifc, "pdf": parse_pdf}[kind]
    try:
        parser(Path(path))
    except ImportError:
        sys.exit(DEPENDENCY_UNAVAILABLE)


if __name__ == "__main__":
    main()
