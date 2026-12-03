"""Strict v1 wire records. Times and nonnegative lags are integer microseconds."""

from typing import Annotated, Literal

from pydantic import Field, StrictInt, StrictStr

from passage.contracts.common import Contract

from .protocol import Kind

ID = Annotated[StrictStr, Field(min_length=1)]
Nat = Annotated[StrictInt, Field(ge=0)]


class Window(Contract):
    start: StrictInt
    finish: StrictInt


class Activity(Contract):
    id: ID
    duration: Nat
    releases: list[StrictInt]
    fixedStarts: list[StrictInt]
    fixedFinishes: list[StrictInt]
    deadlines: list[StrictInt]
    windows: list[Window] | None


class Edge(Contract):
    source: ID
    target: ID
    kind: Literal["PRECEDES", "REQUIRES"]
    lag: Nat


class Instance(Contract):
    activities: list[Activity]
    edges: list[Edge]


class Assignment(Window):
    id: ID


class Schedule(Contract):
    assignments: list[Assignment]


class Path(Contract):
    path: list[ID]


class Reachable(Contract):
    origin: ID
    paths: list[list[ID]]


class Access(Contract):
    movement: ID
    closure: ID


CERTIFICATES: dict[Kind, type[Contract]] = {
    "schedule": Schedule,
    "recovery": Schedule,
    "infeasibility": Path,
    "dependency": Path,
    "access": Access,
    "reachable": Reachable,
}
