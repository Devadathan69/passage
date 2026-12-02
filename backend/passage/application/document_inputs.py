"""Apply explicit document roles to an uncommitted project snapshot."""

from collections import defaultdict
from datetime import datetime
from typing import Never
from uuid import UUID, uuid5

from passage.contracts.common import TimeInterval, Validity
from passage.contracts.evidence import Artifact, EvidenceLocator, EvidenceReference
from passage.contracts.geometry import EquipmentSpecification
from passage.contracts.schedule import ConstructionActivity, DeliveryEvent, PurchaseOrderLine
from passage.contracts.snapshot import ProjectSnapshot
from passage.contracts.world import CanonicalEntity, EntityAlias, Fact, Relationship
from passage.ingestion.datasheets import (
    LENGTH_UNITS,
    RATINGS,
    DatasheetReview,
    Datum,
    datasheet_fields,
    normalize,
)
from passage.ingestion.documents import DATE, PURCHASE_HEADERS, read_arrival
from passage.ingestion.identity import AssetReferences, reference_key
from passage.ingestion.schedules import CALENDAR, schedule_rows
from passage.ingestion.source_tables import table_rows, text_cell, timestamp_cell

PROCUREMENT_OPTIONAL = {
    "ifc_global_id",
    "model",
    "part_number",
    "expected_date",
    "destination",
    "package_length",
    "package_width",
    "package_height",
    "package_unit",
    "voltage",
    "voltage_unit",
}


def apply_document(
    draft: ProjectSnapshot,
    artifact: Artifact,
    content: bytes,
    role: str,
    *,
    sheet: str | None = None,
) -> None:
    """Apply an explicit role to the caller's private, artifact-attached draft."""
    source = _DraftSource(draft, artifact, role.lower())
    if role == "SCHEDULE":
        _schedule(source, content, sheet)
    elif role == "DATASHEET":
        if sheet is not None:
            raise ValueError("Datasheets have no sheet option.")
        _datasheet(source, content)
    elif role == "CONNECTIVITY":
        _connectivity(source, content, sheet)
    elif role == "PROCUREMENT":
        _procurement(source, content, sheet)
    else:
        raise ValueError("Unsupported standalone document role.")


class _DraftSource:
    def __init__(self, draft: ProjectSnapshot, artifact: Artifact, origin: str):
        self.draft = draft
        self.artifact = artifact
        self.origin = origin
        self.scope = {"project_id": draft.project_id, "world_version": draft.world_version}
        self.validity = Validity(valid_from=draft.effective_at, recorded_at=artifact.uploaded_at)
        self.entities = {entity.entity_id: entity for entity in draft.entities}
        self.asset_references = AssetReferences(draft)
        self.references = {reference.evidence_id for reference in draft.evidence}
        self.facts = {fact.fact_id for fact in draft.facts}
        self.edges = {edge.relationship_id: edge for edge in draft.relationships}
        self.orders = defaultdict(list)
        for order in draft.order_lines:
            self.orders[reference_key(order.line_reference)].append(order)

    def evidence(self, locator: EvidenceLocator, field: str = "row") -> EvidenceReference:
        from .inputs import _evidence

        return _evidence(self.draft, self.artifact, f"{self.origin}_{field}", locator)

    def attach(self, reference: EvidenceReference) -> None:
        if reference.evidence_id not in self.references:
            self.draft.evidence.append(reference)
            self.references.add(reference.evidence_id)

    def review(self, message: str, evidence: list[EvidenceReference], candidates=()) -> Never:
        from .inputs import ImportReviewRequired

        unique = {ref.evidence_id: ref for ref in evidence}
        raise ImportReviewRequired(
            self.draft.project_id,
            message,
            evidence=list(unique.values()),
            candidate_entity_ids=tuple(sorted(set(candidates))),
        )

    def asset(
        self,
        evidence: list[EvidenceReference],
        *,
        tag: str = "",
        guid: str = "",
        line: str = "",
    ) -> UUID:
        matches = [self.asset_references.match(guid, ifc_global_id=True)] if guid else []
        # A new source-local tag can be introduced only alongside a known explicit anchor.
        tagged = self.asset_references.match(tag) if tag else ()
        if tagged:
            matches.append(tagged)
        if line:
            orders = self.orders.get(reference_key(line), ())
            linked_assets = tuple(
                order.equipment_id
                for order in orders
                if (entity := self.entities.get(order.equipment_id)) is not None
                and entity.type == "ASSET"
                and entity.lifecycle_status == "ACTIVE"
            )
            if len(orders) != 1:
                self.review("A purchase line reference must be unique.", evidence, linked_assets)
            matches.append(linked_assets)
        candidates = {candidate for group in matches for candidate in group}
        if not matches or len(candidates) != 1 or any(len(group) != 1 for group in matches):
            self.review(
                "Document references require a unique canonical asset match.", evidence, candidates
            )
        return next(iter(candidates))

    def alias(
        self, entity: CanonicalEntity, namespace: str, raw: str, ref: EvidenceReference
    ) -> None:
        alias = EntityAlias(
            external_system=namespace,
            external_id=raw,
            evidence_id=ref.evidence_id,
            resolution_status="EXACT_MATCH",
        )
        if alias not in entity.aliases:
            entity.world_version = self.draft.world_version
            entity.aliases.append(alias)
        if namespace == "DOCUMENT_ASSET_TAG":
            self.asset_references.add_tag(raw, entity.entity_id)
        self.attach(ref)

    def add_entity(self, entity: CanonicalEntity) -> None:
        self.draft.entities.append(entity)
        self.entities[entity.entity_id] = entity

    def fact(self, entity_id: UUID, field: str, datum: Datum) -> None:
        evidence = self.evidence(datum.locator, field)
        fact_id = uuid5(evidence.evidence_id, str(entity_id))
        if fact_id in self.facts:
            return
        self.attach(evidence)
        self.facts.add(fact_id)
        self.draft.facts.append(
            Fact(
                **self.scope,
                fact_id=fact_id,
                entity_id=entity_id,
                field=f"{self.origin}.{field}",
                value=datum.value,
                raw_value=datum.raw,
                source_unit=datum.source_unit,
                normalized_si_value=datum.value if datum.si_unit else None,
                si_unit=datum.si_unit,
                status="RECORDED",
                layer="PLANNED",
                review_status="UNREVIEWED",
                validity=self.validity,
                evidence_ids=[evidence.evidence_id],
            )
        )

    def edge(self, start: UUID, end: UUID, kind, ref: EvidenceReference, **attributes):
        edge_id = uuid5(self.draft.project_id, f"{self.origin}:{kind}:{start}:{end}")
        edge = self.edges.get(edge_id)
        if edge:
            if edge.attributes != attributes:
                self.review("A document relationship conflicts with a recorded source.", [ref])
            if ref.evidence_id not in edge.evidence_ids:
                edge.world_version = self.draft.world_version
                edge.evidence_ids.append(ref.evidence_id)
        else:
            edge = Relationship(
                **self.scope,
                relationship_id=edge_id,
                source_id=start,
                target_id=end,
                type=kind,
                layer="PLANNED",
                status="RECORDED",
                review_status="UNREVIEWED",
                origin=self.origin,
                validity=self.validity,
                attributes=attributes,
                evidence_ids=[ref.evidence_id],
            )
            self.edges[edge_id] = edge
            self.draft.relationships.append(edge)
        self.attach(ref)


def _schedule(source: _DraftSource, content: bytes, sheet: str | None) -> None:
    draft = source.draft
    rows = schedule_rows(content, source.artifact.mime_type, sheet, draft.project.timezone)
    by_key = defaultdict(set)
    for entity in draft.entities:
        if entity.type in {"ACTIVITY", "MILESTONE"} and entity.lifecycle_status == "ACTIVE":
            by_key[reference_key(entity.canonical_tag)].add(entity.entity_id)
            for alias in entity.aliases:
                if (
                    alias.external_system == "SCHEDULE"
                    and alias.resolution_status in {"EXACT_MATCH", "HUMAN_REVIEWED"}
                    and alias.evidence_id in source.references
                ):
                    by_key[reference_key(alias.external_id)].add(entity.entity_id)
    activities = {item.activity_id: item for item in draft.activities}
    prior_links = defaultdict(set)
    for edge in draft.relationships:
        if edge.origin == "schedule" and edge.review_status != "REJECTED":
            if edge.type == "PRECEDES":
                prior_links[edge.target_id].add((edge.type, edge.source_id))
            elif edge.type == "ASSIGNED_TO":
                prior_links[edge.source_id].add((edge.type, edge.target_id))
    batch = {}
    for row in rows:
        key = reference_key(row.identifier)
        ref = source.evidence(row.locator)
        ids = by_key[key]
        if len(ids) > 1 or key in batch:
            source.review("Schedule records require unique activity identifiers.", [ref], ids)
        entity_id = next(iter(ids)) if ids else uuid5(draft.project_id, f"schedule:activity:{key}")
        kind = "MILESTONE" if row.milestone else "ACTIVITY"
        entity = source.entities.get(entity_id)
        if entity is not None:
            if (
                entity.type != kind
                or entity.lifecycle_status != "ACTIVE"
                or entity.display_name != row.name
            ):
                source.review(
                    "A schedule record conflicts with a recorded activity.", [ref], [entity_id]
                )
        else:
            entity = CanonicalEntity(
                **source.scope,
                entity_id=entity_id,
                type=kind,
                canonical_tag=row.identifier,
                display_name=row.name,
                lifecycle_status="ACTIVE",
            )
            source.add_entity(entity)
        by_key[key].add(entity_id)
        was_imported = any(alias.external_system == "SCHEDULE" for alias in entity.aliases)
        source.alias(entity, "SCHEDULE", row.identifier, ref)
        activity = ConstructionActivity(
            **source.scope,
            activity_id=entity_id,
            duration_s=row.duration_s,
            calendar=CALENDAR,
            planned=TimeInterval(start=row.start, end=row.finish) if not row.milestone else None,
            earliest_start=row.start if row.milestone else None,
            fixed_start=row.start if row.fixed else None,
            fixed_finish=row.finish if row.fixed else None,
            evidence_ids=[ref.evidence_id],
        )
        previous = activities.get(entity_id)
        if previous is not None:
            fields = {
                "duration_s",
                "calendar",
                "planned",
                "earliest_start",
                "fixed_start",
                "fixed_finish",
            }
            if activity.model_dump(include=fields) != previous.model_dump(include=fields):
                source.review(
                    "A schedule row changes an existing activity and needs review.",
                    [ref],
                    [entity_id],
                )
            if ref.evidence_id not in previous.evidence_ids:
                previous.world_version = draft.world_version
                previous.evidence_ids.append(ref.evidence_id)
        else:
            draft.activities.append(activity)
            activities[entity_id] = activity
        batch[key] = (entity_id, row, ref, was_imported)

    for entity_id, row, ref, was_imported in batch.values():
        predecessors = []
        for predecessor in row.predecessors:
            choices = by_key[reference_key(predecessor)]
            if len(choices) != 1 or not choices <= activities.keys() or entity_id in choices:
                source.review("A predecessor requires a unique scheduled activity.", [ref], choices)
            predecessors.append(next(iter(choices)))
        asset = (
            source.asset([ref], tag=row.asset_tag, guid=row.ifc_global_id)
            if row.asset_tag or row.ifc_global_id
            else None
        )
        links = {("PRECEDES", predecessor) for predecessor in predecessors}
        if asset:
            links.add(("ASSIGNED_TO", asset))
            if row.asset_tag:
                source.alias(source.entities[asset], "DOCUMENT_ASSET_TAG", row.asset_tag, ref)
        if was_imported and links != prior_links[entity_id]:
            source.review("A schedule row changes recorded activity links and needs review.", [ref])
        for predecessor in predecessors:
            source.edge(
                predecessor, entity_id, "PRECEDES", ref, dependency_type="FS", lag_s=row.lag_s
            )
        if asset:
            source.edge(entity_id, asset, "ASSIGNED_TO", ref)


def _datasheet(source: _DraftSource, content: bytes) -> None:
    try:
        fields = datasheet_fields(content, source.artifact.mime_type)
    except DatasheetReview as error:
        source.review(str(error), [source.evidence(item, "candidate") for item in error.locators])
    identifiers = {
        name: fields.pop(name)
        for name in ("asset_tag", "ifc_globalid", "purchase_line")
        if name in fields
    }
    asset = source.asset(
        [source.evidence(data.locator, name) for name, data in identifiers.items()],
        **{
            key: str(data.value)
            for key, data in (
                ("tag", identifiers.get("asset_tag")),
                ("guid", identifiers.get("ifc_globalid")),
                ("line", identifiers.get("purchase_line")),
            )
            if data is not None
        },
    )
    if purchase := identifiers.get("purchase_line"):
        (order,) = source.orders[reference_key(str(purchase.value))]
        model = fields["model"]
        order_models = [
            fact
            for fact in source.draft.facts
            if fact.entity_id == order.order_line_id
            and fact.field == "procurement.model"
            and fact.review_status != "REJECTED"
        ]
        if any(
            not isinstance(fact.value, str)
            or reference_key(fact.value) != reference_key(str(model.value))
            for fact in order_models
        ):
            prior_ids = {evidence_id for fact in order_models for evidence_id in fact.evidence_ids}
            source.review(
                "Datasheet model conflicts with the referenced purchase line.",
                [
                    source.evidence(model.locator, "model"),
                    *(ref for ref in source.draft.evidence if ref.evidence_id in prior_ids),
                ],
                [asset],
            )
    dimensions = {
        f"{axis}_m": fields[f"packaged_{axis}"].value for axis in ("length", "width", "height")
    }
    envelope_refs = [
        source.evidence(data.locator, field)
        for field, data in fields.items()
        if field.startswith("packaged_") or field == "lateral_clearance"
    ]
    if clearance := fields.get("lateral_clearance"):
        dimensions["lateral_clearance_m"] = clearance.value
    previous = [item for item in source.draft.equipment if item.entity_id == asset]
    if len(previous) > 1 or any(
        previous and getattr(previous[0], field) != value for field, value in dimensions.items()
    ):
        source.review(
            "Datasheet dimensions conflict with the existing equipment envelope.",
            envelope_refs,
            [asset],
        )
    for name, datum in {**identifiers, **fields}.items():
        source.fact(asset, name, datum)
    if "asset_tag" in identifiers:
        tag = identifiers["asset_tag"]
        source.alias(
            source.entities[asset],
            "DOCUMENT_ASSET_TAG",
            str(tag.value),
            source.evidence(tag.locator, "asset_tag"),
        )
    if clearance is not None and not previous:
        source.draft.equipment.append(
            EquipmentSpecification(
                **source.scope,
                entity_id=asset,
                envelope_version_id=uuid5(
                    source.artifact.artifact_id, f"equipment-envelope:{asset}"
                ),
                evidence_ids=[ref.evidence_id for ref in envelope_refs],
                **dimensions,
            )
        )


def _connectivity(source: _DraftSource, content: bytes, sheet: str | None) -> None:
    rows = table_rows(
        content, source.artifact.mime_type, sheet, {"source_tag", "target_tag"}, set()
    )
    for locator, values in rows:
        ref = source.evidence(locator)
        endpoints = [
            source.asset([ref], tag=text_cell(values[field]))
            for field in ("source_tag", "target_tag")
        ]
        if endpoints[0] == endpoints[1]:
            source.review("Connectivity requires two distinct canonical assets.", [ref], endpoints)
        source.edge(*endpoints, "CONNECTS_TO", ref, direction="SOURCE_TO_TARGET")


def _procurement(source: _DraftSource, content: bytes, sheet: str | None) -> None:
    draft = source.draft
    rows = table_rows(
        content, source.artifact.mime_type, sheet, set(PURCHASE_HEADERS), PROCUREMENT_OPTIONAL
    )
    seen = set()
    for locator, row in rows:
        ref = source.evidence(locator)
        order, line, supplier, tag = (
            text_cell(row[field])
            for field in (
                "order_reference",
                "line_reference",
                "supplier",
                "asset_tag",
            )
        )
        if not all((order, line, supplier, tag)):
            raise ValueError(
                "Purchase rows require order, line, supplier and equipment references."
            )
        raw_quantity = str(row["quantity"]).strip()
        if not raw_quantity.isascii() or not raw_quantity.isdigit():
            raise ValueError("Purchase quantities must be positive whole numbers.")
        quantity = int(raw_quantity)
        if not 0 < quantity <= 1_000_000:
            raise ValueError("Purchase quantity is outside the supported range.")
        asset = source.asset([ref], tag=tag, guid=text_cell(row.get("ifc_global_id")))
        key = reference_key(line)
        existing = source.orders[key]
        if len(existing) > 1 or key in seen:
            source.review("A purchase row requires a unique line.", [ref], [asset])
        seen.add(key)
        if existing:
            purchase = existing[0]
            if (
                purchase.equipment_id != asset
                or purchase.quantity != quantity
                or reference_key(purchase.order_reference) != reference_key(order)
                or reference_key(purchase.supplier) != reference_key(supplier)
            ):
                source.review(
                    "A purchase row conflicts with a recorded order line.",
                    [ref],
                    [asset, purchase.equipment_id],
                )
            if ref.evidence_id not in purchase.evidence_ids:
                purchase.world_version = draft.world_version
                purchase.evidence_ids.append(ref.evidence_id)
        else:
            purchase = PurchaseOrderLine(
                **source.scope,
                order_line_id=uuid5(draft.project_id, f"purchase-line:{key}"),
                order_reference=order,
                line_reference=line,
                supplier=supplier,
                quantity=quantity,
                equipment_id=asset,
                evidence_ids=[ref.evidence_id],
            )
            draft.order_lines.append(purchase)
        entity = source.entities.get(purchase.order_line_id)
        if not entity:
            entity = CanonicalEntity(
                **source.scope,
                entity_id=purchase.order_line_id,
                type="ORDER_LINE",
                canonical_tag=line,
                display_name=line,
                lifecycle_status="ACTIVE",
            )
            source.add_entity(entity)
        elif entity.type != "ORDER_LINE" or entity.lifecycle_status != "ACTIVE":
            source.review(
                "The purchase ID conflicts with a canonical entity.", [ref], [entity.entity_id]
            )
        source.alias(entity, "PROCUREMENT", line, ref)
        source.alias(source.entities[asset], "DOCUMENT_ASSET_TAG", tag, ref)
        source.edge(asset, purchase.order_line_id, "ORDERED_AS", ref)
        _purchase_fields(source, purchase, row, ref)


def _purchase_fields(
    source: _DraftSource,
    purchase: PurchaseOrderLine,
    row: dict[str, object],
    ref: EvidenceReference,
) -> None:
    entity_id, locator = purchase.order_line_id, ref.locator
    source.fact(entity_id, "quantity", Datum(purchase.quantity, str(row["quantity"]), locator))
    for field in ("model", "part_number", "destination"):
        if value := text_cell(row.get(field)):
            source.fact(entity_id, field, Datum(value, value, locator))
    package_fields = ("package_length", "package_width", "package_height")
    if any(row.get(field) not in (None, "") for field in (*package_fields, "package_unit")):
        unit = text_cell(row.get("package_unit"))
        for field in package_fields:
            raw = str(row.get(field, "")).strip()
            value = normalize(raw, unit, LENGTH_UNITS)
            source.fact(entity_id, field, Datum(value, raw, locator, unit, "m"))
    if row.get("voltage") not in (None, "") or row.get("voltage_unit") not in (None, ""):
        raw, unit = str(row.get("voltage", "")).strip(), text_cell(row.get("voltage_unit"))
        value = normalize(raw, unit, RATINGS["rated voltage"][2])
        source.fact(entity_id, "voltage", Datum(value, raw, locator, unit, "V"))
    if row.get("expected_date") not in (None, ""):
        _purchase_eta(source, purchase, row["expected_date"], ref)


def _purchase_eta(source: _DraftSource, purchase: PurchaseOrderLine, raw, ref) -> None:
    draft = source.draft
    evidence = source.evidence(ref.locator, "expected_date")
    if isinstance(raw, datetime) and raw.time() != datetime.min.time():
        expected_at, interval = timestamp_cell(raw, draft.project.timezone), None
    else:
        value = raw.date().isoformat() if isinstance(raw, datetime) else text_cell(raw)
        match = DATE.fullmatch(value)
        if match is None or match.group("iso") is None:
            raise ValueError("Use an ISO expected date or timestamp in purchase data.")
        if match.group("iso_time"):
            expected_at, interval = timestamp_cell(value, draft.project.timezone), None
        else:
            arrival = read_arrival(match, draft.project.timezone)
            expected_at, interval = arrival.expected_at, arrival.expected_interval
    previous = [
        event for event in draft.deliveries if event.order_line_id == purchase.order_line_id
    ]
    if any(event.kind == "DELIVERED" for event in previous):
        source.review(
            "An actual delivery is already recorded for this line.",
            [evidence],
            [purchase.equipment_id],
        )
    event_id = uuid5(evidence.evidence_id, f"purchase-eta:{purchase.order_line_id}")
    if any(event.event_id == event_id for event in previous):
        return
    latest = max(previous, key=lambda event: event.recorded_at, default=None)
    if latest and (
        latest.recorded_at >= source.artifact.uploaded_at
        and (latest.expected_at, latest.expected_interval) != (expected_at, interval)
    ):
        source.review(
            "Purchase timing conflicts with a newer recorded estimate.",
            [evidence],
            [purchase.equipment_id],
        )
    if latest and (latest.expected_at, latest.expected_interval) == (expected_at, interval):
        if evidence.evidence_id not in latest.evidence_ids:
            latest.world_version = draft.world_version
            latest.evidence_ids.append(evidence.evidence_id)
    else:
        draft.deliveries.append(
            DeliveryEvent(
                **source.scope,
                event_id=event_id,
                order_line_id=purchase.order_line_id,
                recorded_at=source.artifact.uploaded_at,
                kind="ETA_REVISED" if previous else "ETA_ESTIMATED",
                expected_at=expected_at,
                expected_interval=interval,
                evidence_ids=[evidence.evidence_id],
            )
        )
    source.attach(evidence)
