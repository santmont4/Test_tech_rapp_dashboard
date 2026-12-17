import json
from pathlib import Path

import pandas as pd
import pytest

from app.repositories.parquet_repository import ParquetRepository
from app.services.dataset import build_dataset, find_csv_files
from app.services.ingestion import DataValidationError
from scripts import build_dataset as script
from tests.conftest import TZ

META = "Plot name,metric (sf_metric),Value Prefix,Value Suffix"


def write_window(
    folder: Path, name: str, start: str, values: list[float | str], metric: str = "m"
) -> Path:
    """CSV ancho sintético con una columna cada 10 s desde `start` (hora de Bogotá)."""
    times = pd.date_range(f"2026-02-06 {start}", periods=len(values), freq="10s")
    headers = [
        t.strftime("%a %b %d %Y %H:%M:%S GMT-0500 (hora estándar de Colombia)") for t in times
    ]
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    row = ",".join(str(v) for v in values)
    path.write_text(f"{META},{','.join(headers)}\nNOW,{metric},,,{row}\n", encoding="utf-8")
    return path


def at(hms: str) -> pd.Timestamp:
    return pd.Timestamp(f"2026-02-06T{hms}", tz=TZ)


class TestFindFiles:
    def test_ignores_macos_junk_and_non_csv(self, tmp_path: Path) -> None:
        write_window(tmp_path, "a.csv", "10:00:00", [1, 2])
        write_window(tmp_path, "sub/b.csv", "10:01:00", [3])
        write_window(tmp_path, "__MACOSX/c.csv", "10:00:00", [9])
        write_window(tmp_path, "._d.csv", "10:00:00", [9])
        (tmp_path / ".DS_Store").write_bytes(b"\x00\x01")
        (tmp_path / "notes.txt").write_text("hola")
        names = [p.relative_to(tmp_path).as_posix() for p in find_csv_files(tmp_path)]
        assert names == ["a.csv", "sub/b.csv"]


class TestBuildDataset:
    def test_overlapping_windows_with_equal_values(self, tmp_path: Path) -> None:
        write_window(tmp_path, "w1.csv", "10:00:00", [1, 2, 3, 4, 5])
        write_window(tmp_path, "w2.csv", "10:00:20", [3, 4, 5, 6, 7])  # solapa 3 puntos
        df, manifest = build_dataset(tmp_path, TZ)
        assert df["value"].tolist() == [1, 2, 3, 4, 5, 6, 7]
        assert df["timestamp"].is_unique and df["timestamp"].is_monotonic_increasing
        assert manifest.rows_total == 10 and manifest.rows_final == 7
        assert manifest.exact_duplicates == 3 and manifest.conflicts == 0

    def test_conflict_keeps_last_file_by_name(self, tmp_path: Path) -> None:
        write_window(tmp_path, "b.csv", "10:00:00", [1, 2, 3])
        write_window(tmp_path, "a.csv", "10:00:10", [99, 3])  # 10:00:10 difiere
        df, manifest = build_dataset(tmp_path, TZ)
        assert df.set_index("timestamp")["value"][at("10:00:10")] == 2  # gana b.csv
        assert manifest.conflicts == 1 and manifest.exact_duplicates == 1
        (example,) = manifest.conflict_examples
        assert example.kept == 2 and example.kept_from == "b.csv"
        assert sorted(example.values) == [2, 99]

    def test_partial_window_is_merged(self, tmp_path: Path) -> None:
        write_window(tmp_path, "full.csv", "10:00:00", [1, 2, 3, 4])
        write_window(tmp_path, "partial.csv", "10:00:40", [5])
        df, manifest = build_dataset(tmp_path, TZ)
        assert len(df) == 5 and manifest.metrics["m"].gaps == []

    def test_gaps_are_reported_not_filled(self, tmp_path: Path) -> None:
        write_window(tmp_path, "w1.csv", "10:00:00", [1, 2, 3])
        write_window(tmp_path, "w2.csv", "10:05:00", [4, 5])
        df, manifest = build_dataset(tmp_path, TZ)
        assert len(df) == 5  # nada interpolado
        info = manifest.metrics["m"]
        assert info.step_seconds == 10 and info.n_points == 5
        (gap,) = info.gaps
        assert gap.start == at("10:00:20") and gap.end == at("10:05:00")
        assert gap.duration_seconds == 280

    def test_malformed_files_are_skipped(self, tmp_path: Path) -> None:
        write_window(tmp_path, "good.csv", "10:00:00", [1, 2])
        (tmp_path / "no_times.csv").write_text(f"{META},foo\nNOW,m,,,1\n", encoding="utf-8")
        (tmp_path / "binary.csv").write_bytes(b"\xff\xfe\x00garbage")
        write_window(tmp_path, "negative.csv", "11:00:00", [5, -1])
        df, manifest = build_dataset(tmp_path, TZ)
        assert manifest.files_read == ["good.csv"]
        skipped = {s.file: s.reason for s in manifest.files_skipped}
        assert set(skipped) == {"binary.csv", "negative.csv", "no_times.csv"}
        assert "columna de tiempo" in skipped["no_times.csv"]
        assert len(df) == 2

    def test_no_valid_file_raises(self, tmp_path: Path) -> None:
        (tmp_path / "bad.csv").write_text("a,b\n1,2\n", encoding="utf-8")
        with pytest.raises(DataValidationError, match="Ningún archivo"):
            build_dataset(tmp_path, TZ)


def test_script_writes_parquet_and_manifest(tmp_path: Path) -> None:
    write_window(tmp_path / "raw", "w1.csv", "10:00:00", [1, 2, 3])
    write_window(tmp_path / "raw", "w2.csv", "10:00:20", [3, 4])
    output = tmp_path / "out" / "availability.parquet"
    code = script.main(["--input", str(tmp_path / "raw"), "--output", str(output)])
    assert code == 0
    manifest = json.loads((tmp_path / "out" / "availability.manifest.json").read_text("utf-8"))
    assert manifest["rows_final"] == 4 and manifest["exact_duplicates"] == 1
    repo = ParquetRepository(output, TZ)
    assert repo.get_series("m", None, None).tolist() == [1, 2, 3, 4]


def test_script_fails_without_valid_files(tmp_path: Path) -> None:
    (tmp_path / "bad.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    assert script.main(["--input", str(tmp_path), "--output", str(tmp_path / "x.parquet")]) == 1
