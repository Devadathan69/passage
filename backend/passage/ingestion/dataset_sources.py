"""Bounded evidence previews for dataset sources. Original artifacts remain immutable."""

import csv
import io
import mimetypes
import re
import sqlite3
import struct
from contextlib import closing
from itertools import islice
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

PREVIEW_BYTES = 256 * 1024
PREVIEW_ITEMS = 30
PREVIEW_CHARS = 4000
ZIP_DIRECTORY_BYTES = 8 * 1024 * 1024
SCHEDULE_ROWS = 20_000
TEXT_EXTENSIONS = {
    ".cfg", ".dxf", ".eml", ".ini", ".json", ".log", ".md", ".mtl", ".obj",
    ".prj", ".txt", ".url", ".xmi", ".xml", ".xyz", ".yaml", ".yml",
}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff"}
MEDIA_TYPES = {
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".las": "application/vnd.las",
    ".md": "text/markdown",
    ".obj": "model/obj",
    ".pp": "application/vnd.sqlite3",
}
IFC_ID = re.compile(r"(?<![\w$])([0-3][A-Za-z0-9_$]{21})(?![\w$])")
IFC_ID_LABEL = re.compile(r"(?i)\b(?:ifc[ _-]?)?global[ _-]?id\b")
WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _preview(kind, items, **metadata):
    return {"status": "parsed", "preview": {"kind": kind, "items": items}, "metadata": metadata}


def _archived(summary, **metadata):
    return {"status": "archived", "summary": summary, "metadata": metadata}


def _read_prefix(path):
    with path.open("rb") as stream:
        return stream.read(PREVIEW_BYTES + 1)


def _decode(data):
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    if b"\0" in data:
        raise ValueError("Expected plain text.")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _text(path, suffix):
    data = _read_prefix(path)
    lines = _decode(data[:PREVIEW_BYTES]).splitlines()
    result = _preview(
        "text",
        [{"line": i, "text": line[:500]} for i, line in enumerate(lines[:PREVIEW_ITEMS], 1)],
        preview_truncated=len(lines) > PREVIEW_ITEMS or len(data) > PREVIEW_BYTES
        or any(len(line) > 500 for line in lines[:PREVIEW_ITEMS]),
    )
    directive, kind = {
        ".obj": ("mtllib", "DECLARES_MATERIAL_LIBRARY"),
        ".mtl": ("map_kd", "DECLARES_DIFFUSE_TEXTURE"),
    }.get(suffix, ("", ""))
    if directive:
        references = []
        # These fields can contain spaces. Preserve literal paths and let the
        # dataset resolver match them without guessing renamed files.
        for i, line in enumerate(lines, 1):
            parts = line.strip().split(maxsplit=1)
            if len(parts) != 2 or parts[0].lower() != directive or parts[1].startswith("-"):
                continue
            name = parts[1].strip().strip('"')
            name = name.replace("\\", "/")
            candidate = PurePosixPath(name)
            if name and not candidate.is_absolute() and ".." not in candidate.parts:
                references.append({"path": name, "kind": kind, "locator": {"line": i}})
            if len(references) == PREVIEW_ITEMS:
                break
        result["file_references"] = references
    return result


def _table(path, suffix):
    data = _read_prefix(path)
    text = _decode(data[:PREVIEW_BYTES])
    if len(data) > PREVIEW_BYTES:
        # Omit a potentially incomplete final row from the prefix.
        text = "\n".join(text.splitlines()[:-1])
    delimiter = "\t" if suffix == ".tsv" else ","
    try:
        delimiter = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|").delimiter
    except csv.Error:
        pass
    rows = list(islice(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter), 31))
    return _preview(
        "table",
        [
            {"row": i, "cells": [cell[:256] for cell in row[:24]]}
            for i, row in enumerate(rows[:PREVIEW_ITEMS], 1)
        ],
        delimiter=delimiter, preview_truncated=len(rows) > PREVIEW_ITEMS or len(data) > PREVIEW_BYTES,
    )


def _pdf(path):
    import pymupdf

    with pymupdf.open(path, filetype="pdf") as document:
        if document.needs_pass:
            return _archived("The PDF is password protected.")
        pages = min(len(document), 4)
        items = [{"page": i + 1, "text": document[i].get_text()[:PREVIEW_CHARS]} for i in range(pages)]
        return _preview("pdf", items, pages=len(document), preview_pages=pages)


def _zip_preview_allowed(path):
    # The standard library loads the central directory into memory when opening
    # ZIPs. A large archive with a small directory uses the same preview budget.
    with path.open("rb") as stream:
        size = stream.seek(0, 2)
        start = max(0, size - 65_557)
        stream.seek(start)
        trailer = stream.read()
        end = trailer.rfind(b"PK\x05\x06")
        if end < 0 or len(trailer) - end < 22:
            raise BadZipFile("Missing ZIP directory.")
        directory_size = struct.unpack_from("<I", trailer, end + 12)[0]
        if start + end >= 76:
            stream.seek(start + end - 20)
            locator, _, record, _ = struct.unpack("<4sIQI", stream.read(20))
            if locator == b"PK\x06\x07":
                # Readers may locate ZIP64 metadata at its stated offset, or
                # immediately before its locator when the archive has a prefix.
                directory_sizes = []
                for pos in {record, start + end - 76}:
                    if pos <= start + end - 76:
                        stream.seek(pos)
                        header = stream.read(56)
                        if header.startswith(b"PK\x06\x06"):
                            directory_sizes.append(struct.unpack_from("<Q", header, 40)[0])
                return bool(directory_sizes) and max(directory_sizes) <= ZIP_DIRECTORY_BYTES
        return directory_size <= ZIP_DIRECTORY_BYTES


def _archive(path):
    if not _zip_preview_allowed(path):
        return _archived("The ZIP directory exceeds the preview budget.")
    with ZipFile(path) as archive:
        files = [entry for entry in archive.infolist() if not entry.is_dir()]
        return _preview(
            "archive",
            [{"path": entry.filename[:512], "byte_size": entry.file_size} for entry in files[:PREVIEW_ITEMS]],
            members=len(files), preview_truncated=len(files) > PREVIEW_ITEMS,
        )


def _docx(path):
    if not _zip_preview_allowed(path):
        return _archived("The document directory exceeds the preview budget.")
    with ZipFile(path) as archive:
        entry = archive.getinfo("word/document.xml")
        if entry.file_size > 4 * 1024 * 1024:
            return _archived("The Word document exceeds the XML preview budget.")
        data = archive.read(entry)
    if b"\0" in data or re.search(rb"<!\s*(?:DOCTYPE|ENTITY)\b", data, re.I):
        raise ValueError("Unsafe XML declarations.")
    document = ElementTree.fromstring(data)
    paragraphs = []
    for i, part in enumerate(document.iter(WORD_NS + "p"), 1):
        text = "".join(node.text or "" for node in part.iter(WORD_NS + "t"))
        if text.strip():
            paragraphs.append({"paragraph": i, "text": text[:500]})
        if len(paragraphs) > PREVIEW_ITEMS:
            break
    return _preview("text", paragraphs[:PREVIEW_ITEMS], preview_truncated=len(paragraphs) > PREVIEW_ITEMS)


def _workbook(path):
    from openpyxl import load_workbook

    from passage.storage.validation import validate_workbook

    if path.stat().st_size > ZIP_DIRECTORY_BYTES or not _zip_preview_allowed(path):
        return _archived("The workbook exceeds the preview budget.")
    # File handles also work when the artifact storage path has no extension.
    with path.open("rb") as stream:
        validate_workbook(stream)
        stream.seek(0)
        book = load_workbook(stream, read_only=True, data_only=True, keep_links=False)
        try:
            return _workbook_preview(book)
        finally:
            book.close()


def _workbook_preview(book):
    rows = []
    for sheet in book.worksheets[:3]:
        for index, cells in enumerate(sheet.iter_rows(max_row=10, max_col=24, values_only=True), 1):
            if any(cell is not None for cell in cells):
                row = [str(cell)[:256] if cell is not None else "" for cell in cells]
                while row and not row[-1]:
                    row.pop()
                rows.append({"sheet": sheet.title, "row": index, "cells": row})
    return _preview("table", rows, sheets=len(book.sheetnames), preview_rows_per_sheet=10)


def _jpeg_dimensions(data):
    pos = 2
    while pos + 3 < len(data) and data[pos] == 0xFF:
        while pos < len(data) and data[pos] == 0xFF:
            pos += 1
        if pos + 2 >= len(data) or data[pos] in (0xD9, 0xDA):
            break
        marker = data[pos]
        length = struct.unpack_from(">H", data, pos + 1)[0]
        if length < 2:
            break
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            height, width = struct.unpack_from(">HH", data, pos + 4)
            return width, height
        pos += 1 + length
    raise ValueError("Could not find JPEG dimensions.")


def _image(path):
    data = _read_prefix(path)
    if data.startswith((b"II*\x00", b"MM\x00*")):
        order = "<" if data.startswith(b"II") else ">"
        ifd = struct.unpack_from(order + "I", data, 4)[0]
        if ifd > len(data) - 2:
            return _archived("The TIFF header does not provide dimensions within the preview budget.")
        entries = struct.unpack_from(order + "H", data, ifd)[0]
        dimensions = {}
        for tag, dtype, count, position in (
            (*struct.unpack_from(order + "HHI", data, off), off + 8)
            for off in range(ifd + 2, min(len(data) - 11, ifd + 2 + 12 * entries), 12)
        ):
            if tag in (256, 257) and dtype in (3, 4) and count == 1:
                dimensions[tag] = struct.unpack_from(order + ("H" if dtype == 3 else "I"), data, position)[0]
        return _preview("image", [], width=dimensions.get(256), height=dimensions.get(257))
    if data.startswith(b"\xff\xd8\xff"):
        width, height = _jpeg_dimensions(data)
    elif data.startswith(b"\x89PNG\r\n\x1a\n") and data[12:16] == b"IHDR":
        width, height = struct.unpack_from(">II", data, 16)
    elif data.startswith((b"GIF87a", b"GIF89a")):
        width, height = struct.unpack_from("<HH", data, 6)
    elif data.startswith(b"BM") and data[14:18] != b"\x0c\0\0\0":
        width, height = struct.unpack_from("<ii", data, 18)
        height = abs(height)
    elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return _preview("image", [])
    else:
        return _archived("Image retained without recognized preview metadata.")
    if width <= 0 or height <= 0:
        raise ValueError("Invalid image dimensions.")
    return _preview("image", [], width=width, height=height)


def _point_cloud(header):
    if len(header) < 227 or not header.startswith(b"LASF"):
        raise ValueError("Expected a LAS public header.")
    major, minor = struct.unpack_from("BB", header, 24)
    count = struct.unpack_from("<I", header, 107)[0]
    if (major, minor) == (1, 4) and len(header) >= 375:
        count = struct.unpack_from("<Q", header, 247)[0] or count
    return _archived("LAS point cloud retained with header metadata.", las_version=f"{major}.{minor}", points=count)


def _schedule(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema = OFF")
        db.execute("PRAGMA query_only = ON")
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 4 * 1024 * 1024)
        # Limit VM work because a preview file may be malformed or enormous.
        remaining = iter(range(30_000))
        db.set_progress_handler(lambda: next(remaining, None) is None, 1000)

        def table_exists(name):
            return db.execute(
                "SELECT 1 FROM pragma_table_list WHERE schema='main' AND name=? AND type='table'",
                (name,),
            ).fetchone() is not None

        if not all(table_exists(name) for name in ("TASK", "MILESTONE", "LINK")):
            return _archived("SQLite source retained. The Powerproject schedule schema was not found.")

        def task_node(table, row):
            project, record, label, code, start, finish = row
            return {
                "id": f"{project}:{record}",
                "label": label or code or str(record),
                "kind": "ACTIVITY" if table == "TASK" else "MILESTONE",
                "locator": {"table": table, "project": project, "record": record},
                "attributes": {"task_code": code, "source_start": start, "source_finish": finish},
            }

        has_original_finish = db.execute(
            "SELECT 1 FROM pragma_table_info('TASK') WHERE name='ORIGINAL_FINISH'"
        ).fetchone()
        finish_column = "substr(CAST(ORIGINAL_FINISH AS TEXT),1,64)" if has_original_finish else "NULL"
        nodes = [
            task_node("TASK", row) for row in db.execute(
                "SELECT CAST(PROJID AS INTEGER), CAST(ID AS INTEGER), substr(CAST(NAME AS TEXT),1,512),"
                f" substr(CAST(UNIQUE_TASK_ID AS TEXT),1,128), substr(CAST(GIVEN_START AS TEXT),1,64), {finish_column}"
                " FROM TASK ORDER BY PROJID, ID LIMIT ?", (SCHEDULE_ROWS + 1,),
            )
        ]
        tasks = len(nodes)
        nodes.extend(
            task_node("MILESTONE", row) for row in db.execute(
                "SELECT CAST(PROJID AS INTEGER), CAST(ID AS INTEGER), substr(CAST(NAME AS TEXT),1,512),"
                " substr(CAST(UNIQUE_TASK_ID AS TEXT),1,128), substr(CAST(GIVEN_DATE_TIME AS TEXT),1,64), NULL"
                " FROM MILESTONE ORDER BY PROJID, ID LIMIT ?", (SCHEDULE_ROWS + 1,),
            )
        )
        edges = []
        node_ids = {item["id"] for item in nodes}
        if len(node_ids) != len(nodes):
            raise ValueError("Schedule has ambiguous task record IDs.")
        unresolved = 0
        for project, record, start, end, kind, lag, lag_unit in db.execute(
            "SELECT CAST(PROJID AS INTEGER), CAST(ID AS INTEGER), CAST(START_TASK AS INTEGER),"
            " CAST(END_TASK AS INTEGER), CAST(LINK_KIND AS INTEGER),"
            " substr(CAST(START_LAG_TIME AS TEXT),1,64), CAST(START_LAG_TIME_UNIT AS INTEGER)"
            " FROM LINK ORDER BY PROJID, ID LIMIT ?", (SCHEDULE_ROWS + 1,),
        ):
            source, target = f"{project}:{start}", f"{project}:{end}"
            if source not in node_ids or target not in node_ids:
                unresolved += 1
                continue
            edges.append({
                "source": source, "target": target, "kind": "SCHEDULE_LINK",
                "locator": {"table": "LINK", "project": project, "record": record},
                "attributes": {"source_link_kind": kind, "source_start_lag": lag, "source_lag_unit": lag_unit},
            })
        if len(nodes) > SCHEDULE_ROWS or len(edges) + unresolved > SCHEDULE_ROWS:
            return _archived("The Powerproject tables exceed the graph import budget.")
        result = _preview(
            "table", [
                {"sheet": node["locator"]["table"], "row": node["locator"]["record"], "cells": [
                    node["label"],
                    node["attributes"]["source_start"] or "",
                    node["attributes"]["source_finish"] or "",
                ]} for node in nodes[:PREVIEW_ITEMS]
            ],
            activities=tasks, milestones=len(nodes) - tasks, links=len(edges), unresolved_links=unresolved,
        )
        result.update(
            summary="Powerproject activities and declared links. Dates, link kinds and lag retain their source conventions.",
            graph={"nodes": nodes, "edges": edges},
        )
        return result


def _inspect(path, suffix, header):
    if header.startswith(b"MZ") or suffix in {".exe", ".dll", ".msi", ".bat", ".cmd", ".ps1"}:
        return _archived("Executable retained as a source artifact.")
    if suffix in {".pp", ".old", ".sqlite", ".sqlite3", ".db"} and header.startswith(b"SQLite format 3\0"):
        return _schedule(path)
    if suffix in {".csv", ".tsv"}:
        return _table(path, suffix)
    if suffix == ".pdf":
        if b"%PDF-" not in header[:1024]:
            raise ValueError("Expected a PDF header.")
        return _pdf(path)
    if suffix == ".zip":
        return _archive(path)
    if suffix == ".docx":
        return _docx(path)
    if suffix == ".xlsx":
        return _workbook(path)
    if header.startswith((b"PK\x03\x04", b"PK\x05\x06")):
        result = _archive(path)
        if result["status"] == "parsed":
            result["summary"] = "Container inventory available. Its members remain in the original source."
        return result
    if suffix in IMAGE_EXTENSIONS:
        return _image(path)
    if (
        suffix == ".mp4" and header[4:8] == b"ftyp"
        or suffix == ".webm" and header.startswith(b"\x1a\x45\xdf\xa3")
        or suffix == ".avi" and header.startswith(b"RIFF") and header[8:12] == b"AVI "
    ):
        return _preview("video", [])
    if suffix in TEXT_EXTENSIONS:
        return _text(path, suffix)
    if suffix == ".las":
        return _point_cloud(header)
    if suffix == ".dwg" and re.match(rb"AC\d{4}", header):
        return _archived("DWG drawing retained with its format version.", dwg_version=header[:6].decode("ascii"))
    return _archived("Original source retained. No preview parser is available for this format.")


def _references(preview):
    if not preview or preview["kind"] not in ("table", "text", "pdf"):
        return []
    references = []
    id_columns = {}
    for item in preview["items"]:
        if "cells" in item:
            sheet = item.get("sheet")
            cells = item["cells"]
            positions = [index for index, cell in enumerate(cells) if IFC_ID_LABEL.search(cell)]
            if positions:
                id_columns[sheet] = positions
                continue
            texts = [cells[index] for index in id_columns.get(sheet, ()) if index < len(cells)]
        else:
            texts = [line for line in item["text"].splitlines() if IFC_ID_LABEL.search(line)]
        locator = {key: value for key, value in item.items() if key not in {"text", "cells"}}
        for global_id in dict.fromkeys(match for text in texts for match in IFC_ID.findall(text)):
            references.append({"global_id": global_id, "locator": locator})
    return references[:PREVIEW_ITEMS]


def inspect_source(path: Path, filename: str) -> dict:
    """Return a format-specific JSON preview with source locators and import coverage."""
    suffix = PurePosixPath(filename).suffix.lower()
    media_type = MEDIA_TYPES.get(suffix) or mimetypes.guess_type(filename)[0] or "application/octet-stream"
    result = {
        "format": suffix.removeprefix(".") or "unknown", "media_type": media_type,
        "status": "review", "summary": "The source could not be previewed. The original was retained.",
        "metadata": {}, "preview": None,
    }
    try:
        with path.open("rb") as stream:
            header = stream.read(1024)
        inspected = _inspect(path, suffix, header)
        if inspected["status"] == "parsed":
            result["summary"] = "Source preview available."
        result.update(inspected)
        result["references"] = _references(result["preview"])
    except (
        ArithmeticError, BadZipFile, ElementTree.ParseError, ImportError, KeyError, OSError, RuntimeError,
        ValueError, csv.Error, sqlite3.Error, struct.error,
    ):
        # Parser errors can contain paths or excerpts from private input files.
        pass
    return result
