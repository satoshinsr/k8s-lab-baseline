"""Find or create a local cluster, then apply the baseline to that context only."""

from __future__ import annotations

from pathlib import Path

from .kube import ClusterError, Kubectl, contexts, run

ROOT = Path(__file__).resolve().parent.parent


def kind_exists(name: str) -> bool:
    result = run(["kind", "get", "clusters"])
    if result.returncode:
        raise ClusterError("kind could not list clusters. Is the Docker daemon running?")
    return name in result.stdout.split()


def ensure_cluster(provider: str, name: str, context: str | None) -> tuple[str, str]:
    """Return (context, what happened). Only kind clusters are created here."""
    if provider == "kind":
        target = context or f"kind-{name}"
        if kind_exists(name):
            return target, f"kind cluster {name} already exists"
        result = run(
            ["kind", "create", "cluster", "--name", name, "--config", str(ROOT / "cluster" / "kind-config.yaml"),
             "--wait", "180s"], timeout=600,
        )
        if result.returncode:
            raise ClusterError(f"kind create cluster failed: {result.stderr.strip().splitlines()[-1:]}")
        return target, f"created kind cluster {name}"
    target = context or {"docker-desktop": "docker-desktop", "k3s": "default"}[provider]
    if target not in contexts():
        hint = {
            "docker-desktop": "enable Kubernetes in Docker Desktop settings first",
            "k3s": "install k3s and merge /etc/rancher/k3s/k3s.yaml into your kubeconfig first",
        }[provider]
        raise ClusterError(f"no kubeconfig context named {target}; {hint}")
    return target, f"using existing context {target}"


def apply_baseline(kubectl: Kubectl, manifests: Path) -> str:
    kubectl.ok("wait", "--for=condition=Ready", "nodes", "--all", "--timeout=120s", timeout=130)
    return kubectl.ok("apply", "-k", str(manifests))


def remove_baseline(kubectl: Kubectl, manifests: Path) -> str:
    """Delete the lab namespaces and everything in them. The cluster itself stays."""
    return kubectl.ok("delete", "-k", str(manifests), "--ignore-not-found", "--timeout=120s", timeout=180)
