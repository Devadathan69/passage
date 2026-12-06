import json
import sqlite3
import struct
from contextlib import closing
from zipfile import ZipFile

import pymupdf
import pytest
from openpyxl import Workbook

from passage.ingestion.dataset_sources import PREVIEW_ITEMS, inspect_source


def test_csv_preview_only_links_explicit_ifc_fields(tmp_path):
    path = tmp_path / "opaque-storage-key"
    global_id = "0234567890123456789Ab$"
    other_id = "1234567890123456789Cd_"
    lines = ["asset,IFC GlobalId,description", f"pump,{global_id},{other_id}"]
    lines.extend("empty,,unused" for _ in range(PREVIEW_ITEMS))
    path.write_text("\n".join(lines))

    result = inspect_source(path, "assets.csv")

    assert result["status"] == "parsed"
    assert len(result["preview"]["items"]) == PREVIEW_ITEMS
    assert result["metadata"]["preview_truncated"]
    assert result["references"] == [{"global_id": global_id, "locator": {"row": 2}}]


def test_real_pdf_preview_uses_page_locators(tmp_path):
    path = tmp_path / "opaque-storage-key"
    with pymupdf.open() as doc:
        doc.new_page().insert_text((72, 72), "Project drawing A-01")
        doc.save(path)
    result = inspect_source(path, "drawing.pdf")
    assert result["preview"] == {"kind": "pdf", "items": [{"page": 1, "text": "Project drawing A-01\n"}]}


def test_workbook_preview_preserves_sheet_and_row(tmp_path):
    path = tmp_path / "opaque-storage-key"
    with closing(Workbook()) as book:
        book.active.title = "Equipment"
        book.active.append(["Tag", "Description"])
        book.active.append(["P-1", "Pump"])
        book.save(path)
    result = inspect_source(path, "equipment.xlsx")
    assert result["preview"]["items"][1] == {"sheet": "Equipment", "row": 2, "cells": ["P-1", "Pump"]}


def test_zip_inventory_never_extracts_members(tmp_path):
    path = tmp_path / "opaque-storage-key"
    with ZipFile(path, "w") as archive:
        archive.writestr("../escaped.txt", "do not extract")
    result = inspect_source(path, "source.zip")

    assert result["preview"] == {
        "kind": "archive", "items": [{"path": "../escaped.txt", "byte_size": 14}],
    }
    assert list(tmp_path.iterdir()) == [path]


def test_word_xml_preview_and_rejection_of_entity_declarations(tmp_path):
    good = tmp_path / "good"
    with ZipFile(good, "w") as archive:
        archive.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:p><w:r><w:t>Site plan</w:t></w:r></w:p></w:document>",
        )
    bad = tmp_path / "bad"
    with ZipFile(bad, "w") as archive:
        archive.writestr("word/document.xml", '<!DOCTYPE doc [<!ENTITY e SYSTEM "file:///example">]><doc>&e;</doc>')

    assert inspect_source(good, "notes.docx")["preview"]["items"] == [{"paragraph": 1, "text": "Site plan"}]
    result = inspect_source(bad, "notes.docx")
    assert result["status"] == "review"
    assert result["preview"] is None


def test_image_dimensions_and_executable_retention(tmp_path):
    path = tmp_path / "opaque-storage-key"
    path.write_bytes(
        b"\xff\xd8\xff\xe0" + struct.pack(">H", 4) + b"xy" + b"\xff\xc0"
        + struct.pack(">HBHH", 7, 8, 120, 240)
    )
    result = inspect_source(path, "photo.jpg")
    assert result["metadata"] == {"width": 240, "height": 120}

    path.write_bytes(b"MZ" + b"%PDF-1.7")
    result = inspect_source(path, "forged.pdf")
    assert result["status"] == "archived"
    assert result["preview"] is None


def test_obj_material_references_remain_literal_and_relative(tmp_path):
    path = tmp_path / "opaque-storage-key"
    path.write_text('mtllib "material assets/revision2022T10:55:44.mtl"\nmtllib ../external.mtl\n')
    result = inspect_source(path, "scene.obj")
    assert result["file_references"] == [{
        "path": "material assets/revision2022T10:55:44.mtl",
        "kind": "DECLARES_MATERIAL_LIBRARY",
        "locator": {"line": 1},
    }]


@pytest.mark.parametrize("filename", ["plan.pp", "plan.pp.OLD"])
def test_powerproject_extracts_explicit_schedule_graph(tmp_path, filename):
    path = tmp_path / "opaque-storage-key"
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(
            """
            CREATE TABLE TASK (
                PROJID INTEGER, ID INTEGER, NAME TEXT, UNIQUE_TASK_ID TEXT, GIVEN_START TEXT
            );
            CREATE TABLE MILESTONE (
                PROJID INTEGER, ID INTEGER, NAME TEXT, UNIQUE_TASK_ID TEXT, GIVEN_DATE_TIME TEXT
            );
            CREATE TABLE LINK (
                PROJID INTEGER, ID INTEGER, START_TASK INTEGER, END_TASK INTEGER,
                LINK_KIND INTEGER, START_LAG_TIME TEXT, START_LAG_TIME_UNIT INTEGER
            );
            INSERT INTO TASK VALUES(0, 2, 'Install stair', 'T2', '2019-08-22 08:00:00');
            INSERT INTO MILESTONE VALUES(0, 3, 'Inspection complete', 'M3', '2019-08-30 12:00:00');
            INSERT INTO LINK VALUES(0, 4, 2, 3, 1, '00:30:00', 5);
            INSERT INTO LINK VALUES(0, 5, 3, 6, 1, '00:00:00', 5);
            """
        )

    result = inspect_source(path, filename)

    assert result["status"] == "parsed"
    assert result["metadata"] == {"activities": 1, "milestones": 1, "links": 1, "unresolved_links": 1}
    assert [item["kind"] for item in result["graph"]["nodes"]] == ["ACTIVITY", "MILESTONE"]
    assert result["graph"]["edges"] == [{
        "source": "0:2", "target": "0:3", "kind": "SCHEDULE_LINK",
        "locator": {"table": "LINK", "project": 0, "record": 4},
        "attributes": {"source_link_kind": 1, "source_start_lag": "00:30:00", "source_lag_unit": 5},
    }]
    json.dumps(result, allow_nan=False)
