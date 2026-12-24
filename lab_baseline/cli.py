"""Command line entry point."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import bootstrap, lint, live
from .kube import ClusterError, Kubectl, current_context
from .manifests import ManifestError, kustomization_resources, load_dir

DEFAULT_MANIFESTS = bootstrap.ROOT / "manifests"


def lint_results(directory: Path) -> list[live.Result]:
    objects = load_dir(directory)
    results = []
    for name, check in lint.CHECKS.items():
        problems = check(objects)
        results += [(name, False, p) for p in problems] or [(name, True, f"{len(objects)} objects checked")]
    files = sorted(p.name for p in directory.glob("*.yaml") if p.name != "kustomization.yaml")
    problems = lint.check_kustomization(files, kustomization_resources(directory))
    results += [("kustomization", False, p) for p in problems] or [("kustomization", True, f"{len(files)} files listed")]
    return results


def live_sections(kubectl: Kubectl, directory: Path, probe: bool) -> list[tuple[str, list[live.Result]]]:
    sections = [
        ("Nodes", live.check_nodes(kubectl)),
        ("Objects", live.check_objects(kubectl, load_dir(directory))),
        ("Access", live.check_access(kubectl)),
        ("Admission", live.check_admission(kubectl)),
    ]
    if probe:
        sections.append(("Network policy enforcement", live.check_enforcement(kubectl)))
    return sections


def count(sections) -> tuple[int, int]:
    outcomes = [passed for _, results in sections for _, passed, _ in results]
    return outcomes.count(True), outcomes.count(False)


def as_text(sections) -> str:
    lines = []
    for title, results in sections:
        lines.append(title)
        lines += [f"  {'PASS' if ok else 'FAIL'}  {name}: {detail}" for name, ok, detail in results]
    passed, failed = count(sections)
    return "\n".join([*lines, f"{passed} passed, {failed} failed"])


def as_markdown(sections, probe: bool) -> str:
    passed, failed = count(sections)
    lines = ["# Live baseline check", "", f"{passed} passed, {failed} failed."]
    if not probe:
        lines += ["", "The network policy probe was not run, so enforcement is unknown."]
    for title, results in sections:
        lines += ["", f"## {title}", "", "| Result | Check | Detail |", "| --- | --- | --- |"]
        for name, ok, detail in results:
            cell = detail.replace("|", "\\|")
            lines.append(f"| {'pass' if ok else 'FAIL'} | {name} | {cell} |")
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lab_baseline", description=__doc__)
    parser.add_argument("--manifests", type=Path, default=DEFAULT_MANIFESTS, help="manifest directory")
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("lint", help="check the manifests offline")

    boot = commands.add_parser("bootstrap", help="find or create a cluster and apply the baseline")
    boot.add_argument("--provider", choices=["kind", "k3s", "docker-desktop"], default="kind")
    boot.add_argument("--name", default="portfolio-lab", help="kind cluster name")
    boot.add_argument("--context", help="kubeconfig context, if it is not the provider's usual one")

    verify = commands.add_parser("verify", help="compare a live cluster with the manifests")
    verify.add_argument("--context", help="kubeconfig context. Default: the active one")
    verify.add_argument("--probe", action="store_true", help="also run temporary pods to test NetworkPolicy enforcement")
    verify.add_argument("--out", type=Path, help="write a Markdown report")
    verify.add_argument("--json", action="store_true", help="print JSON instead of text")

    down = commands.add_parser("teardown", help="delete the lab namespaces, but not the cluster")
    down.add_argument("--context", required=True, help="kubeconfig context. Has to be named, because this deletes things")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "lint":
            sections = [("Offline lint", lint_results(args.manifests))]
            print(as_text(sections))
            return 1 if count(sections)[1] else 0

        if args.command == "bootstrap":
            context, note = bootstrap.ensure_cluster(args.provider, args.name, args.context)
            print(note)
            print(bootstrap.apply_baseline(Kubectl(context), args.manifests), end="")
            print(f"Next: python -m lab_baseline verify --context {context} --probe")
            return 0

        if args.command == "teardown":
            print(bootstrap.remove_baseline(Kubectl(args.context), args.manifests), end="")
            return 0

        context = args.context or current_context()
        print(f"context: {context}", file=sys.stderr)
        sections = live_sections(Kubectl(context), args.manifests, args.probe)
        if args.json:
            print(json.dumps({title: [dict(zip(("check", "passed", "detail"), r)) for r in results]
                              for title, results in sections}, indent=2))
        else:
            print(as_text(sections))
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(as_markdown(sections, args.probe), encoding="utf-8", newline="\n")
        return 1 if count(sections)[1] else 0
    except (ManifestError, ClusterError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
