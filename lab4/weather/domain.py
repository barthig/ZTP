from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

import numpy as np
from numpy.typing import NDArray


class Model(StrEnum):
    GFS = "gfs"
    IFS = "ifs"


class Product(StrEnum):
    MEMBER = "member"
    MEAN = "mean"
    SPREAD = "spread"


@dataclass(frozen=True)
class Run:
    model: Model
    initialized_at: datetime


@dataclass(frozen=True)
class Parameter:
    short_name: str
    name: str
    units: str
    param_id: int


@dataclass(frozen=True)
class FieldKey:
    run: Run
    parameter: Parameter
    level_type: str
    level: float
    step_type: str
    step_range: str
    valid_at: datetime


@dataclass(frozen=True)
class Field:
    id: str
    key: FieldKey
    member: int | None


@dataclass(frozen=True)
class Bounds:
    west: float
    south: float
    east: float
    north: float

    def __post_init__(self):
        if not (-180 <= self.west < self.east <= 180 and -90 <= self.south < self.north <= 90):
            raise ValueError("Expected west < east and south < north within geographic limits")


@dataclass(frozen=True)
class Grid:
    latitudes: NDArray[np.float64]  # north to south
    longitudes: NDArray[np.float64]  # west to east, in [-180, 180)
    values: NDArray[np.float64]

    def within(self, bounds: Bounds) -> "Grid":
        rows = (self.latitudes >= bounds.south) & (self.latitudes <= bounds.north)
        cols = (self.longitudes >= bounds.west) & (self.longitudes <= bounds.east)
        if not rows.any() or not cols.any():
            raise ValueError("No grid points within the requested bounds")
        return Grid(self.latitudes[rows], self.longitudes[cols], self.values[np.ix_(rows, cols)])


CENTRAL_EUROPE = Bounds(west=8, south=45, east=28, north=58)


class Ensemble:
    def __init__(self, fields: list[Field]):
        self.members = {field.member: field for field in fields if field.member is not None}

    def aggregate(self, product: Product, load: Callable[[Field], Grid]) -> Grid:
        if len(self.members) < 2:
            raise ValueError("Ensemble statistics require at least two members of the same field")

        fields = iter(self.members.values())
        grid = load(next(fields))
        present = np.isfinite(grid.values)
        count = present.astype(np.int64)
        mean = np.where(present, grid.values, 0.0)
        m2 = np.zeros_like(mean)

        for field in fields:
            other = load(field)
            if not (
                np.array_equal(grid.latitudes, other.latitudes)
                and np.array_equal(grid.longitudes, other.longitudes)
            ):
                raise ValueError("Ensemble members have different grids")
            present = np.isfinite(other.values)
            count += present
            delta = np.where(present, other.values - mean, 0.0)
            mean += delta / np.maximum(count, 1)
            if product == Product.SPREAD:
                m2 += delta * np.where(present, other.values - mean, 0.0)

        values = mean if product == Product.MEAN else np.sqrt(np.maximum(m2, 0) / np.maximum(count, 1))
        values[count < (2 if product == Product.SPREAD else 1)] = np.nan
        return Grid(grid.latitudes, grid.longitudes, values)
