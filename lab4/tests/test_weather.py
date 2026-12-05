from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import eccodes as ec
import numpy as np
from PIL import Image

from weather.domain import Bounds, Ensemble, Field, FieldKey, Grid, Model, Parameter, Product, Run
from weather.grib import GribCatalog
from weather.mercator import render, sample

PARAMETER = Parameter("2t", "2 metre temperature", "K", 167)


class GribCatalogTests(TestCase):
    def test_fields_in_one_grib_message_are_indexed_and_read_separately(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "gfs" / "wind.grib2"
            path.parent.mkdir()
            self.write_wind_message(path)
            fields = {
                message.field.key.parameter.short_name: message
                for message in GribCatalog(root).messages().values()
            }

            self.assertEqual(set(fields), {"10u", "10v", "2t"})
            self.assertEqual(fields["10u"].offset, fields["10v"].offset)
            self.assertNotEqual(fields["10u"].field.id, fields["10v"].field.id)
            for name, expected in (("10u", 3.0), ("2t", 279.0), ("10v", 7.0), ("10u", 3.0)):
                np.testing.assert_allclose(fields[name].read().values, expected)

    @staticmethod
    def write_wind_message(path):
        zonal = ec.codes_grib_new_from_samples("regular_ll_sfc_grib2")
        meridional = ec.codes_clone(zonal)
        temperature = ec.codes_clone(zonal)
        bundle = ec.codes_grib_multi_new()
        try:
            for handle, name, value in ((zonal, "10u", 3.0), (meridional, "10v", 7.0), (temperature, "2t", 279.0)):
                ec.codes_set(handle, "shortName", name)
                ec.codes_set_values(handle, np.full(ec.codes_get_size(handle, "values"), value))
            ec.codes_grib_multi_append(zonal, 0, bundle)
            ec.codes_grib_multi_append(meridional, 4, bundle)
            with path.open("wb") as output:
                ec.codes_grib_multi_write(bundle, output)
                ec.codes_write(temperature, output)
        finally:
            ec.codes_grib_multi_release(bundle)
            ec.codes_release(meridional)
            ec.codes_release(zonal)
            ec.codes_release(temperature)


class EnsembleTests(TestCase):
    def test_statistics_use_available_values_per_grid_point(self):
        date = datetime(2026, 1, 1, tzinfo=UTC)
        key = FieldKey(Run(Model.IFS, date), PARAMETER, "heightAboveGround", 2, "instant", "0", date)
        fields = [Field(str(number), key, number) for number in (1, 2, 3)]
        arrays = {
            1: [[272.0, np.nan, np.nan]],
            2: [[274.0, 282.0, np.nan]],
            3: [[276.0, np.nan, np.nan]],
        }

        def load(field):
            return Grid(np.array([50.0]), np.array([15.0, 16.0, 17.0]), np.array(arrays[field.member]))

        ensemble = Ensemble(fields)
        mean = ensemble.aggregate(Product.MEAN, load)
        spread = ensemble.aggregate(Product.SPREAD, load)
        np.testing.assert_allclose(mean.values, [[274.0, 282.0, np.nan]])
        np.testing.assert_allclose(spread.values, [[np.sqrt(8 / 3), np.nan, np.nan]])


class MercatorTests(TestCase):
    def test_center_pixel_uses_inverse_mercator_latitude(self):
        lats = np.arange(80.0, 59.0, -1.0)
        lons = np.arange(10.0, 12.0)
        grid = Grid(lats, lons, np.repeat(lats[:, None], len(lons), axis=1))

        values = sample(grid, Bounds(10, 60, 11, 80), longest_edge=101)

        self.assertEqual(values[50, 0], 73)
        self.assertEqual(values[0, 0], 80)
        self.assertEqual(values[-1, 0], 60)

    def test_png_keeps_dateline_crossing_grid_transparent_outside_coverage(self):
        grid = Grid(np.array([1.0, 0.0]), np.array([-180.0, 179.0]), np.full((2, 2), 280.0))
        raster = render(grid, PARAMETER, Product.MEMBER, Bounds(-180, 0, 180, 1), 720)

        with Image.open(BytesIO(raster.data)) as image:
            self.assertEqual(image.format, "PNG")
            self.assertEqual(image.getpixel((0, 0))[3], 255)
            self.assertEqual(image.getpixel((360, 0))[3], 0)
            self.assertEqual(image.getpixel((719, 0))[3], 255)
