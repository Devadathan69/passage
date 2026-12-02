"""Validate the bounded formats the platform accepts as immutable artifacts."""

from io import BytesIO
from pathlib import PurePosixPath
from zipfile import BadZipFile, ZipFile

MAX_UPLOAD_BYTES = 32 * 1024 * 1024
MAX_XLSX_EXPANDED_BYTES = 48 * 1024 * 1024
MEDIA_TYPES = {
    ".ifc": ("application/x-step", {"IFC"}),
    ".glb": ("model/gltf-binary", {"GLB"}),
    ".eml": ("message/rfc822", {"EMAIL"}),
    ".csv": ("text/csv", {"DOCUMENT", "SCHEDULE"}),
    ".xlsx": (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        {"DOCUMENT", "SCHEDULE"},
    ),
    ".pdf": ("application/pdf", {"DOCUMENT", "SCHEDULE"}),
    ".md": ("text/markdown", {"DOCUMENT"}),
    ".txt": ("text/plain", {"DOCUMENT", "COMPUTATION_TRACE"}),
    ".json": ("application/json", {"DOCUMENT", "SCHEDULE", "COMPUTATION_TRACE"}),
    ".jpg": ("image/jpeg", {"PHOTO"}),
    ".jpeg": ("image/jpeg", {"PHOTO"}),
    ".png": ("image/png", {"PHOTO"}),
}


def validate_artifact(filename: str, kind: str, content: bytes) -> str:
    if (
        not filename
        or filename in {".", ".."}
        or len(filename.encode("utf-8")) > 255
        or filename != filename.strip()
        or any(char in "/\\:" or not char.isprintable() for char in filename)
    ):
        raise ValueError("Provide a plain, printable filename without a directory.")
    if not content or len(content) > MAX_UPLOAD_BYTES:
        raise ValueError("Artifact size must be between 1 byte and 32 MiB.")
    suffix = PurePosixPath(filename).suffix.lower()
    if suffix not in MEDIA_TYPES or kind not in MEDIA_TYPES[suffix][1]:
        raise ValueError("Artifact kind does not support this file extension.")
    header_matches = {
        ".ifc": content.startswith((b"ISO-10303-21;", b"\xef\xbb\xbfISO-10303-21;")),
        ".glb": content.startswith(b"glTF"),
        ".pdf": content.startswith(b"%PDF-"),
        ".jpg": content.startswith(b"\xff\xd8\xff"),
        ".jpeg": content.startswith(b"\xff\xd8\xff"),
        ".png": content.startswith(b"\x89PNG\r\n\x1a\n"),
    }
    if suffix in header_matches and not header_matches[suffix]:
        raise ValueError("Artifact content does not match its file extension.")
    if suffix == ".xlsx":
        validate_workbook(content)
    elif suffix in {".csv", ".md", ".txt", ".json", ".eml"}:
        if b"\x00" in content:
            raise ValueError("Text artifacts cannot contain binary NUL bytes.")
        if suffix != ".eml":
            content.decode("utf-8-sig")
    return MEDIA_TYPES[suffix][0]


def validate_workbook(content: bytes) -> None:
    try:
        with ZipFile(BytesIO(content)) as archive:
            entries = archive.infolist()
            names = {member.filename for member in entries}
            if not {"[Content_Types].xml", "xl/workbook.xml"} <= names:
                raise ValueError("Upload an Office Open XML workbook.")
            if (
                len(entries) != len(names)
                or len(entries) > 500
                or sum(member.file_size for member in entries) > MAX_XLSX_EXPANDED_BYTES
                or any(
                    member.flag_bits & 1
                    or "\\" in member.filename
                    or member.filename.startswith("/")
                    or ".." in PurePosixPath(member.filename).parts
                    or member.filename.lower().endswith("vbaproject.bin")
                    for member in entries
                )
            ):
                raise ValueError("Workbook contains unsupported archive entries.")
            for member in entries:
                if member.filename.lower().endswith((".xml", ".rels")):
                    xml = archive.read(member)
                    if b"\x00" in xml or b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
                        raise ValueError("Workbook XML contains unsupported declarations.")
    except (BadZipFile, RuntimeError, NotImplementedError) as error:
        raise ValueError("Workbook could not be opened as an Office Open XML archive.") from error
