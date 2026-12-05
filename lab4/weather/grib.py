import logging
import os
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from threading import Lock

import eccodes as ec
import numpy as np

from .domain import Field, FieldKey, Grid, Model, Parameter, Run

logger = logging.getLogger(__name__)
# The build uses the default ecCodes context without native thread support.
eccodes_lock = Lock()


def timestamp(date: int, time: int) -> datetime:
    return datetime.strptime(f"{date:08d}{time:04d}", "%Y%m%d%H%M").replace(tzinfo=UTC)


@dataclass(frozen=True)
class FileVersion:
    path: Path
    modified_ns: int
    size: int

    def open(self):
        stream = self.path.open("rb")
        info = os.fstat(stream.fileno())
        if (info.st_mtime_ns, info.st_size) != (self.modified_ns, self.size):
            stream.close()
            raise OSError("GRIB file changed during the request")
        return stream


@contextmanager
def open_grib(version: FileVersion, *, multi: bool):
    with eccodes_lock, version.open() as stream:
        if multi:
            ec.codes_grib_multi_support_on()
        else:
            ec.codes_grib_multi_support_off()
        try:
            yield stream
        finally:
            if multi:
                ec.codes_grib_multi_support_reset_file(stream)


@dataclass(frozen=True)
class Message:
    field: Field
    version: FileVersion
    offset: int
    subfield: int | None

    def read(self) -> Grid:
        with open_grib(self.version, multi=self.subfield is not None) as stream:
            stream.seek(self.offset)
            for _ in range(self.subfield or 0):
                ec.codes_release(self._read_handle(stream))
            handle = self._read_handle(stream)
            try:
                return _read_grid(handle)
            finally:
                ec.codes_release(handle)

    def _read_handle(self, stream):
        handle = ec.codes_grib_new_from_file(stream)
        if handle is None:
            raise ValueError("GRIB message is unavailable")
        if ec.codes_get_message_offset(handle) != self.offset:
            ec.codes_release(handle)
            raise ValueError("GRIB message no longer contains the selected field")
        return handle


def _read_grid(handle) -> Grid:
    values = ec.codes_get_values(handle)
    if ec.codes_get_long(handle, "bitmapPresent"):
        values[ec.codes_get_array(handle, "bitmap") == 0] = np.nan
    point_lats = ec.codes_get_array(handle, "latitudes")
    point_lons = (ec.codes_get_array(handle, "longitudes") + 180) % 360 - 180
    lats, rows = np.unique(point_lats.round(8), return_inverse=True)
    lons, cols = np.unique(point_lons.round(8), return_inverse=True)
    if len(lats) * len(lons) != len(values):
        raise ValueError("Expected a regular latitude/longitude grid without repeated endpoints")
    grid = np.full((len(lats), len(lons)), np.nan)
    grid[rows, cols] = values
    return Grid(lats[::-1], lons, grid[::-1])


@lru_cache(maxsize=128)
def index_file(model: Model, version: FileVersion) -> tuple[Message, ...]:
    messages = []
    previous_offset = None
    subfield = 0
    with open_grib(version, multi=True) as stream:
        while (handle := ec.codes_grib_new_from_file(stream, headers_only=True)) is not None:
            try:
                offset = ec.codes_get_message_offset(handle)
                subfield = subfield + 1 if offset == previous_offset else 0
                previous_offset = offset
                if subfield == 1 and messages and messages[-1].offset == offset:
                    messages[-1] = replace(messages[-1], subfield=0)
                if ec.codes_get_long(handle, "edition") != 2 or ec.codes_get(handle, "gridType") != "regular_ll":
                    continue
                initialized_at = timestamp(
                    ec.codes_get_long(handle, "dataDate"), ec.codes_get_long(handle, "dataTime")
                )
                valid_at = timestamp(
                    ec.codes_get_long(handle, "validityDate"), ec.codes_get_long(handle, "validityTime")
                )
                parameter = Parameter(
                    ec.codes_get(handle, "shortName"),
                    ec.codes_get(handle, "name"),
                    ec.codes_get(handle, "units"),
                    ec.codes_get_long(handle, "paramId"),
                )
                key = FieldKey(
                    Run(model, initialized_at),
                    parameter,
                    ec.codes_get(handle, "typeOfLevel"),
                    ec.codes_get_double(handle, "level"),
                    ec.codes_get(handle, "stepType"),
                    ec.codes_get(handle, "stepRange"),
                    valid_at,
                )
                member = None
                if ec.codes_is_defined(handle, "perturbationNumber"):
                    member = ec.codes_get_long(handle, "perturbationNumber")
                source = f"{model}/{version.path.name}:{version.modified_ns}:{version.size}:{offset}"
                if subfield:
                    source = f"{source}:{subfield}"
                field = Field(sha256(source.encode()).hexdigest()[:24], key, member)
                messages.append(Message(field, version, offset, subfield or None))
            finally:
                ec.codes_release(handle)
    return tuple(messages)


class GribCatalog:
    def __init__(self, root: Path):
        self.root = root

    def messages(self) -> dict[str, Message]:
        catalog = {}
        for model in Model:
            for path in sorted((self.root / model).glob("*.grib2")):
                try:
                    info = path.stat()
                    version = FileVersion(path, info.st_mtime_ns, info.st_size)
                    for message in index_file(model, version):
                        catalog[message.field.id] = message
                except (OSError, ec.CodesInternalError, ValueError):
                    logger.warning("Could not index %s", path, exc_info=True)
        return catalog
