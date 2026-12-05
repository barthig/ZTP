import argparse
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .domain import CENTRAL_EUROPE

NOAA = "https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_0p25.pl"
ECMWF = "https://data.ecmwf.int/forecasts"
USER_AGENT = "ZTP-Lab4-Weather/1.0"


def open_url(url, **headers):
    request = Request(url, headers={"User-Agent": USER_AGENT, **headers})
    return urlopen(request, timeout=30)


def check_grib(data):
    if not (data.startswith(b"GRIB") and data.endswith(b"7777")):
        raise ValueError("The provider did not return a complete GRIB message")
    return data


def gfs(run: datetime, step: int) -> bytes:
    bounds = CENTRAL_EUROPE
    params = {
        "dir": f"/gfs.{run:%Y%m%d}/{run:%H}/atmos",
        "file": f"gfs.t{run:%H}z.pgrb2.0p25.f{step:03d}",
        "var_TMP": "on",
        "var_PRMSL": "on",
        "lev_2_m_above_ground": "on",
        "lev_mean_sea_level": "on",
        "subregion": "",
        "leftlon": bounds.west,
        "rightlon": bounds.east,
        "bottomlat": bounds.south,
        "toplat": bounds.north,
    }
    with open_url(f"{NOAA}?{urlencode(params)}") as response:
        return check_grib(response.read())


def ifs_records(run: datetime, step: int, stream: str, product: str):
    base = (
        f"{ECMWF}/{run:%Y%m%d}/{run:%H}z/ifs/0p25/{stream}/"
        f"{run:%Y%m%d%H}0000-{step}h-{stream}-{product}"
    )
    with open_url(f"{base}.index") as response:
        return f"{base}.grib2", [json.loads(row) for row in response if row.strip()]


def ifs(run: datetime, step: int, members: tuple[int, ...], target: Path):
    stream, product = ("enfo", "ef") if members else ("oper", "fc")
    url, records = ifs_records(run, step, stream, product)
    wanted = {("2t", member) for member in members} if members else {("2t", None), ("msl", None)}
    with target.open("wb") as output:
        for record in records:
            number = int(record["number"]) if "number" in record else None
            key = (record["param"], number)
            if record["levtype"] != "sfc" or key not in wanted:
                continue
            offset, length = int(record["_offset"]), int(record["_length"])
            content_range = f"bytes {offset}-{offset + length - 1}/"
            with open_url(url, Range=f"bytes={offset}-{offset + length - 1}") as response:
                if response.status != 206 or not response.headers.get("Content-Range", "").startswith(content_range):
                    raise ValueError("ECMWF did not return the requested byte range")
                data = response.read(length + 1)
            if len(data) != length:
                raise ValueError("Incomplete ECMWF field")
            output.write(check_grib(data))
            wanted.remove(key)
    if wanted:
        raise ValueError(f"Selected ECMWF fields are absent from the index: {sorted(wanted)}")


def download(root: Path, run: datetime, step: int, members: tuple[int, ...]):
    prefix = f"{run:%Y%m%d%H}-f{step:03d}"
    destinations = {
        "gfs": root / "gfs" / f"{prefix}.grib2",
        "ifs": root / "ifs" / f"{prefix}.grib2",
    }
    if members:
        names = "-".join(map(str, members))
        destinations["ens"] = root / "ifs" / f"{prefix}-ens-{names}.grib2"
    root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=root) as staging:
        staged = {}
        for source, destination in destinations.items():
            if destination.is_file():
                continue
            destination.parent.mkdir(exist_ok=True)
            target = Path(staging) / f"{source}.grib2"
            if source == "gfs":
                target.write_bytes(gfs(run, step))
            else:
                ifs(run, step, members if source == "ens" else (), target)
            staged[target] = destination
        for target, destination in staged.items():
            target.replace(destination)
    return destinations.values()


def recent_runs():
    now = datetime.now(UTC)
    last = now.replace(hour=now.hour // 6 * 6, minute=0, second=0, microsecond=0)
    return (last - timedelta(hours=6 * index) for index in range(8))


def main():
    parser = argparse.ArgumentParser(description="Download GRIB2 fields from GFS and ECMWF IFS")
    parser.add_argument("--run", help="UTC run as YYYYMMDDHH, by default the latest common run")
    parser.add_argument("--step", type=int, default=24, choices=range(0, 91, 3), metavar="0..90 (every 3h)")
    parser.add_argument("--members", type=int, nargs="*", default=[1, 2, 3], metavar="1..50")
    parser.add_argument("--data", type=Path, default=Path(os.environ.get("WEATHER_DATA_DIR", "data")))
    args = parser.parse_args()
    members = tuple(sorted(set(args.members)))
    if any(not 1 <= member <= 50 for member in members):
        parser.error("member numbers must be in the range 1–50")

    runs = recent_runs()
    if args.run:
        try:
            run = datetime.strptime(args.run, "%Y%m%d%H").replace(tzinfo=UTC)
        except ValueError:
            parser.error("--run must use the format YYYYMMDDHH")
        if len(args.run) != 10 or run.hour % 6:
            parser.error("--run must specify a 00, 06, 12 or 18 UTC run")
        runs = (run,)

    for run in runs:
        try:
            paths = download(args.data, run, args.step, members)
        except HTTPError as error:
            if not args.run and error.code == 404:
                continue
            parser.exit(1, f"Download failed: {error}\n")
        except (ValueError, URLError, OSError) as error:
            parser.exit(1, f"Download failed: {error}\n")
        print(f"Run {run:%Y-%m-%d %H:%M} UTC, +{args.step} h")
        for path in paths:
            print(path)
        return
    parser.exit(1, "No common GFS and IFS run is available in the last eight cycles\n")


if __name__ == "__main__":
    main()
