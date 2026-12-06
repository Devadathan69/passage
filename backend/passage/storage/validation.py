"""Classify and validate immutable artifacts without loading an upload into memory."""

from codecs import getincrementaldecoder
from io import BytesIO
from pathlib import PurePosixPath
from typing import BinaryIO
from zipfile import BadZipFile, ZipFile

MAX_XLSX_EXPANDED_BYTES = 48 * 1024 * 1024
STREAM_CHUNK_BYTES = 1024 * 1024
SOURCE_MEDIA_TYPE = "application/octet-stream"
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
UPLOAD_KINDS = {
    ".ifc": "IFC", ".eml": "EMAIL", ".csv": "DOCUMENT", ".xlsx": "DOCUMENT",
    ".pdf": "DOCUMENT", ".md": "DOCUMENT", ".txt": "DOCUMENT", ".json": "DOCUMENT",
    ".jpg": "PHOTO", ".jpeg": "PHOTO", ".png": "PHOTO",
}
FILE_SIGNATURES = {
    ".ifc": (b"ISO-10303-21;", b"\xef\xbb\xbfISO-10303-21;"),
    ".glb": (b"glTF",),
    ".pdf": (b"%PDF-",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".png": (b"\x89PNG\r\n\x1a\n",),
}


def infer_upload_kind(filename: str) -> str:
    return UPLOAD_KINDS.get(PurePosixPath(filename).suffix.lower(), "SOURCE")


def validate_artifact(filename: str, kind: str, content: bytes) -> str:
    return validate_artifact_stream(filename, kind, BytesIO(content))


def validate_artifact_stream(filename: str, kind: str, stream: BinaryIO) -> str:
    if (
        not filename
        or filename in {".", ".."}
        or len(filename.encode("utf-8")) > 255
        or filename != filename.strip()
        or any(char in "/\\:" or not char.isprintable() for char in filename)
    ):
        raise ValueError("Provide a plain, printable filename without a directory.")
    if kind == "SOURCE":
        return SOURCE_MEDIA_TYPE
    suffix = PurePosixPath(filename).suffix.lower()
    if suffix not in MEDIA_TYPES or kind not in MEDIA_TYPES[suffix][1]:
        raise ValueError("Artifact kind does not support this file extension.")
    stream.seek(0)
    try:
        header = stream.read(16)
        if not header:
            raise ValueError("Supply a nonempty file for this artifact kind.")
        if suffix in FILE_SIGNATURES and not header.startswith(FILE_SIGNATURES[suffix]):
            raise ValueError("Artifact content does not match its file extension.")
        if suffix == ".xlsx":
            validate_workbook(stream)
        elif suffix in {".csv", ".md", ".txt", ".json", ".eml"}:
            stream.seek(0)
            validate_text(stream, require_utf8=suffix != ".eml")
    finally:
        stream.seek(0)
    return MEDIA_TYPES[suffix][0]


def validate_text(stream: BinaryIO, *, require_utf8: bool) -> None:
    # Strip the BOM explicitly. The utf-8-sig incremental codec can otherwise retain
    # an incomplete BOM at EOF without reporting the invalid UTF-8 sequence.
    if stream.read(3) != b"\xef\xbb\xbf":
        stream.seek(0)
    decoder = getincrementaldecoder("utf-8")() if require_utf8 else None
    while chunk := stream.read(STREAM_CHUNK_BYTES):
        if b"\x00" in chunk:
            raise ValueError("Text artifacts cannot contain binary NUL bytes.")
        if decoder is not None:
            decoder.decode(chunk)
    if decoder is not None:
        decoder.decode(b"", final=True)


def validate_workbook(content: BinaryIO | bytes) -> None:
    stream = BytesIO(content) if isinstance(content, bytes) else content
    try:
        with ZipFile(stream) as archive:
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
