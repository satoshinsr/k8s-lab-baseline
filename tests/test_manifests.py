from decimal import Decimal

import pytest

from lab_baseline.manifests import ManifestError, label, load_dir, quantity


@pytest.mark.parametrize("text, expected", [
    ("250m", "0.25"), ("1", "1"), (2, "2"), ("1Gi", str(1024 ** 3)), ("128Mi", str(128 * 1024 ** 2)),
    ("1k", "1000"), ("1.5", "1.5"), ("0.5Gi", str(512 * 1024 ** 2)),
])
def test_quantity(text, expected):
    assert quantity(text) == Decimal(expected)


@pytest.mark.parametrize("text", ["", "abc", "1Zi", "Mi", "NaN", None])
def test_quantity_rejects(text):
    with pytest.raises(ValueError):
        quantity(text)


def test_shipped_files_load(shipped):
    assert len(shipped) == 16
    assert len({label(o) for o in shipped}) == 16


def test_missing_directory(tmp_path):
    with pytest.raises(ManifestError, match="not a directory"):
        load_dir(tmp_path / "absent")


def test_empty_directory(tmp_path):
    with pytest.raises(ManifestError, match="no manifests"):
        load_dir(tmp_path)


@pytest.mark.parametrize("text, message", [
    ("a: [1", "bad.yaml"), ("- 1\n", "not a Kubernetes object"),
    ("kind: Role\nmetadata: {name: x}\n", "needs apiVersion"),
])
def test_bad_files(tmp_path, text, message):
    (tmp_path / "bad.yaml").write_text(text, encoding="utf-8")
    with pytest.raises(ManifestError, match=message):
        load_dir(tmp_path)
