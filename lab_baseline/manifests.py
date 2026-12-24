"""Load manifest files into plain dictionaries."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from pathlib import Path

import yaml

SUFFIXES = {
    "": Decimal(1), "m": Decimal("0.001"),
    "k": Decimal(1000), "M": Decimal(1000) ** 2, "G": Decimal(1000) ** 3, "T": Decimal(1000) ** 4,
    "Ki": Decimal(1024), "Mi": Decimal(1024) ** 2, "Gi": Decimal(1024) ** 3, "Ti": Decimal(1024) ** 4,
}


class ManifestError(ValueError):
    """A manifest file cannot be read."""


def load_dir(directory: Path) -> list[dict]:
    """Return every object in the directory's YAML files, in file name order."""
    if not directory.is_dir():
        raise ManifestError(f"{directory} is not a directory")
    objects = []
    for path in sorted(directory.glob("*.yaml")):
        if path.name == "kustomization.yaml":
            continue
        try:
            documents = list(yaml.safe_load_all(path.read_text(encoding="utf-8")))
        except (yaml.YAMLError, UnicodeDecodeError) as exc:
            raise ManifestError(f"{path.name}: {exc}") from None
        for number, doc in enumerate(documents, start=1):
            if doc is None:
                continue
            if not isinstance(doc, dict) or not isinstance(doc.get("metadata"), dict):
                raise ManifestError(f"{path.name}: document {number} is not a Kubernetes object")
            if not (doc.get("apiVersion") and doc.get("kind") and doc["metadata"].get("name")):
                raise ManifestError(f"{path.name}: document {number} needs apiVersion, kind and metadata.name")
            objects.append(doc)
    if not objects:
        raise ManifestError(f"{directory} has no manifests")
    return objects


def kustomization_resources(directory: Path) -> list[str]:
    path = directory / "kustomization.yaml"
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise ManifestError(f"kustomization.yaml: {exc}") from None
    return list(data.get("resources") or [])


def label(obj: dict) -> str:
    """Return Kind/namespace/name, or Kind/name for cluster objects."""
    meta = obj["metadata"]
    parts = [obj["kind"], meta.get("namespace"), meta["name"]]
    return "/".join(part for part in parts if part)


def quantity(value) -> Decimal:
    """Convert a Kubernetes quantity such as 250m or 2Gi to a number."""
    text = str(value).strip()
    for length in (2, 1, 0):
        suffix = text[len(text) - length:] if length else ""
        if suffix in SUFFIXES and len(suffix) == length:
            try:
                number = Decimal(text[: len(text) - length] if length else text)
            except InvalidOperation:
                continue
            if number.is_finite():
                return number * SUFFIXES[suffix]
    raise ValueError(f"not a quantity: {value!r}")
