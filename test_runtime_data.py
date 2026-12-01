from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pandas as pd

from prepare_data import build_daily
from runtime_data import ensure_prepared, manifest_path, prepared_scores_current


class RuntimeDataTests(unittest.TestCase):
    def test_portable_prepared_data_runs_without_raw_and_rebuilds_changed_raw(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, output, metadata = root / "hourly.csv", root / "daily.parquet", root / "metadata.csv"
            metadata.write_text("building_id\nA\n", encoding="utf-8")
            hourly = pd.DataFrame({"timestamp": pd.date_range("2020-01-01", periods=48, freq="h"), "A": 1})
            hourly.to_csv(source, index=False)
            build_daily(source, output, chunksize=24, minimum_hours=18)
            self.assertTrue(prepared_scores_current(output, 18))
            self.assertFalse(prepared_scores_current(output, 24))
            source.unlink()
            before = output.read_bytes()
            ensure_prepared(output, source, metadata)
            self.assertEqual(before, output.read_bytes())
            hourly["A"] = 2
            hourly.to_csv(source, index=False)
            ensure_prepared(output, source, metadata)
            self.assertEqual(pd.read_parquet(output)["daily_reading"].tolist(), [48, 48])

    def test_missing_manifest_without_raw_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            metadata = root / "metadata.csv"
            metadata.write_text("building_id\nA\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Restore data/processed"):
                ensure_prepared(root / "daily.parquet", root / "hourly.csv", metadata)

    def test_changed_daily_without_raw_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, output, metadata = root / "hourly.csv", root / "daily.parquet", root / "metadata.csv"
            metadata.write_text("building_id\nA\n", encoding="utf-8")
            pd.DataFrame({"timestamp": pd.date_range("2020-01-01", periods=24, freq="h"), "A": 1}).to_csv(source, index=False)
            build_daily(source, output, chunksize=24, minimum_hours=18)
            self.assertTrue(manifest_path(output).is_file())
            source.unlink()
            output.write_bytes(output.read_bytes() + b"changed")
            self.assertFalse(prepared_scores_current(output, 18))
            with self.assertRaises(ValueError):
                ensure_prepared(output, source, metadata)


if __name__ == "__main__":
    unittest.main()
