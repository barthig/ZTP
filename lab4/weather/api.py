import os
from collections import defaultdict
from dataclasses import asdict
from pathlib import Path

import eccodes as ec
import numpy as np
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from .domain import CENTRAL_EUROPE, Bounds, Ensemble, Field, FieldKey, Model, Product
from .grib import GribCatalog
from .mercator import MAX_LATITUDE, render

static = Path(__file__).with_name("static")
catalog = GribCatalog(Path(os.environ.get("WEATHER_DATA_DIR", "data")))
app = FastAPI(title="Jaka będzie pogoda?", description="Odczyt prognoz GFS i ECMWF IFS z plików GRIB2")


def geographic_bounds(
    west: float = Query(CENTRAL_EUROPE.west, ge=-180, le=180),
    south: float = Query(CENTRAL_EUROPE.south, ge=-90, le=90),
    east: float = Query(CENTRAL_EUROPE.east, ge=-180, le=180),
    north: float = Query(CENTRAL_EUROPE.north, ge=-90, le=90),
) -> Bounds:
    try:
        return Bounds(west, south, east, north)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


def matching_members(fields: list[Field]) -> dict[FieldKey, set[int]]:
    groups = defaultdict(set)
    for field in fields:
        if field.member is not None:
            groups[field.key].add(field.member)
    return groups


def grid_for(field_id: str, product: Product):
    messages = catalog.messages()
    if field_id not in messages:
        raise HTTPException(404, "Forecast field not found")
    message = messages[field_id]
    field = message.field
    try:
        if product == Product.MEMBER:
            return field, message.read()
        if field.member is None:
            raise ValueError("Select an ensemble member to request ensemble statistics")
        ensemble = Ensemble([m.field for m in messages.values() if m.field.key == field.key])
        return field, ensemble.aggregate(product, lambda member: messages[member.id].read())
    except OSError as error:
        raise HTTPException(409, "GRIB file changed. Refresh the field list.") from error
    except (ValueError, ec.CodesInternalError) as error:
        raise HTTPException(422, str(error)) from error


@app.get("/api/fields")
def list_fields(model: Model | None = None, parameter: str | None = None):
    fields = [
        message.field for message in catalog.messages().values()
        if (model is None or message.field.key.run.model == model)
        and (parameter is None or message.field.key.parameter.short_name == parameter)
    ]
    members = matching_members(fields)
    fields.sort(key=lambda field: (
        -field.key.run.initialized_at.timestamp(),
        field.key.run.model,
        field.key.valid_at,
        field.key.parameter.short_name,
        -1 if field.member is None else field.member,
    ))
    return [
        {**asdict(field), "available_members": sorted(members[field.key]) if field.member is not None else []}
        for field in fields
    ]


@app.get("/api/fields/{field_id}/values")
def field_values(field_id: str, product: Product = Product.MEMBER, bounds: Bounds = Depends(geographic_bounds)):
    field, grid = grid_for(field_id, product)
    try:
        grid = grid.within(bounds)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    values = np.where(np.isfinite(grid.values), grid.values, None)
    return {
        "field": asdict(field),
        "product": product,
        "latitudes": grid.latitudes.tolist(),
        "longitudes": grid.longitudes.tolist(),
        "values": values.tolist(),
    }


@app.get(
    "/api/fields/{field_id}/map.png",
    response_class=Response,
    responses={200: {"content": {"image/png": {}}}},
)
def field_map(
    field_id: str,
    product: Product = Product.MEMBER,
    bounds: Bounds = Depends(geographic_bounds),
    size: int = Query(900, ge=128, le=2048),
):
    field, grid = grid_for(field_id, product)
    try:
        raster = render(grid, field.key.parameter, product, bounds, size)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error
    return Response(raster.data, media_type="image/png", headers={
        "X-Scale-Min": str(raster.minimum),
        "X-Scale-Max": str(raster.maximum),
        "X-Scale-Unit": raster.unit.encode("ascii", "replace").decode("ascii"),
    })


@app.get("/api/map-config")
def map_config():
    return {"bounds": asdict(CENTRAL_EUROPE), "max_latitude": MAX_LATITUDE}


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(static / "index.html")


app.mount("/static", StaticFiles(directory=static), name="static")
