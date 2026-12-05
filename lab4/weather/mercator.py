from dataclasses import dataclass
from io import BytesIO

import numpy as np
from PIL import Image

from .domain import Bounds, Grid, Parameter, Product

MAX_LATITUDE = 85.0511287798066
COLORS = np.array([[43, 83, 164], [47, 173, 193], [244, 228, 128], [235, 135, 62], [169, 52, 74]])


@dataclass(frozen=True)
class Raster:
    data: bytes
    minimum: float
    maximum: float
    unit: str


def mercator_y(latitude):
    return np.arcsinh(np.tan(np.deg2rad(latitude)))


def pixel_centers(start, end, count):
    return start + (np.arange(count) + 0.5) * (end - start) / count


def nearest(axis, pixels):
    right = np.searchsorted(axis, pixels).clip(0, len(axis) - 1)
    left = (right - 1).clip(0)
    return np.where(pixels - axis[left] <= axis[right] - pixels, left, right)


def sample(grid: Grid, bounds: Bounds, longest_edge: int):
    if not -MAX_LATITUDE <= bounds.south < bounds.north <= MAX_LATITUDE:
        raise ValueError("PNG latitude limits are ±85.0511287798066°")
    north, south = mercator_y([bounds.north, bounds.south])
    horizontal = np.deg2rad(bounds.east - bounds.west)
    vertical = north - south
    span = max(horizontal, vertical)
    if span <= 0:
        raise ValueError("Requested bounds have no extent in Web Mercator")
    width = max(1, round(horizontal / span * longest_edge))
    height = max(1, round(vertical / span * longest_edge))
    pixel_lons = pixel_centers(bounds.west, bounds.east, width)
    pixel_lats = np.rad2deg(np.arctan(np.sinh(pixel_centers(north, south, height))))
    lats, lons, values = grid.latitudes[::-1], grid.longitudes, grid.values[::-1]
    dy = np.diff(lats).min() if len(lats) > 1 else 0
    wrapped_lons = np.concatenate(([lons[-1] - 360], lons, [lons[0] + 360]))
    dx = np.diff(wrapped_lons).min() if len(lons) > 1 else 0
    rows = nearest(lats, pixel_lats)
    cols = (nearest(wrapped_lons, pixel_lons) - 1) % len(lons)
    result = values[np.ix_(rows, cols)]
    longitude_distance = np.abs((pixel_lons - lons[cols] + 180) % 360 - 180)
    covered = np.outer(
        np.abs(pixel_lats - lats[rows]) <= (dy or dx) / 2 + 1e-8,
        longitude_distance <= (dx or dy) / 2 + 1e-8,
    )
    result[~covered] = np.nan
    return result


def display_units(values, parameter: Parameter, product: Product):
    if parameter.short_name == "2t" and parameter.units == "K":
        if product == Product.SPREAD:
            return values, "degC", (0, 8)
        return values - 273.15, "degC", (-20, 35)
    if parameter.short_name in {"msl", "prmsl"} and parameter.units == "Pa":
        limits = (0, 12) if product == Product.SPREAD else (970, 1040)
        return values / 100, "hPa", limits
    return values, parameter.units, None


def render(grid: Grid, parameter: Parameter, product: Product, bounds: Bounds, size: int) -> Raster:
    values, unit, limits = display_units(sample(grid, bounds, size), parameter, product)
    valid = np.isfinite(values)
    if not valid.any():
        raise ValueError("No forecast values to render within these bounds")
    minimum, maximum = limits or (float(values[valid].min()), float(values[valid].max()))
    if minimum == maximum:
        minimum, maximum = minimum - 0.5, maximum + 0.5
    normalized = np.clip((values[valid] - minimum) / (maximum - minimum), 0, 1)
    rgba = np.zeros((*values.shape, 4), dtype=np.uint8)
    stops = np.linspace(0, 1, len(COLORS))
    rgba[valid, :3] = np.column_stack([np.interp(normalized, stops, channel) for channel in COLORS.T]).round()
    rgba[valid, 3] = 255
    buffer = BytesIO()
    Image.fromarray(rgba).save(buffer, format="PNG")
    return Raster(buffer.getvalue(), minimum, maximum, unit)
