"""Checks against a running cluster. Each one returns (name, passed, detail) tuples."""

from __future__ import annotations

import json
import time

from .kube import ClusterError, Kubectl
from .lint import of_kind
from .manifests import label, quantity

Result = tuple[str, bool, str]
PROBE_IMAGE = "busybox:1.37.0"
PROBE_LABEL = "lab-baseline-probe"

# (service account, verb, resource, namespace, expected answer)
ACCESS_MATRIX = [
    ("lab-viewer", "list", "pods", "lab-apps", True),
    ("lab-viewer", "create", "deployments.apps", "lab-apps", False),
    ("lab-viewer", "get", "secrets", "lab-apps", False),
    ("lab-viewer", "list", "pods", "kube-system", False),
    ("lab-deployer", "create", "deployments.apps", "lab-apps", True),
    ("lab-deployer", "create", "jobs.batch", "lab-apps", True),
    ("lab-deployer", "get", "secrets", "lab-apps", False),
    ("lab-deployer", "create", "pods/exec", "lab-apps", False),
    ("lab-deployer", "create", "rolebindings.rbac.authorization.k8s.io", "lab-apps", False),
    ("lab-deployer", "create", "deployments.apps", "lab-ops", False),
]


def differences(wanted, live, path: str = "") -> list[str]:
    """List the places where the live object lacks something the manifest asks for."""
    if isinstance(wanted, dict):
        if not wanted and live in (None, {}):
            return []
        if not isinstance(live, dict):
            return [f"{path or 'object'} is missing"]
        found = []
        for key, value in wanted.items():
            found += differences(value, live.get(key), f"{path}.{key}" if path else key)
        return found
    if isinstance(wanted, list):
        if not isinstance(live, list) or len(live) != len(wanted):
            return [f"{path} has a different number of entries"]
        return [d for i, pair in enumerate(zip(wanted, live)) for d in differences(*pair, f"{path}[{i}]")]
    if wanted == live:
        return []
    try:
        if not isinstance(wanted, bool) and quantity(wanted) == quantity(live):
            return []
    except ValueError:
        pass
    return [f"{path} is {live!r}, manifest has {wanted!r}"]


def check_nodes(kubectl: Kubectl) -> list[Result]:
    nodes = kubectl.items("nodes")
    ready = [
        n for n in nodes
        if any(c["type"] == "Ready" and c["status"] == "True" for c in n["status"].get("conditions", []))
    ]
    return [("nodes ready", bool(nodes) and len(ready) == len(nodes), f"{len(ready)} of {len(nodes)}")]


def check_objects(kubectl: Kubectl, objects: list[dict]) -> list[Result]:
    results = []
    for obj in objects:
        meta = obj["metadata"]
        live = kubectl.get(obj["kind"], meta["name"], meta.get("namespace"))
        if live is None:
            results.append((label(obj), False, "not found"))
            continue
        found = differences(obj, live)
        results.append((label(obj), not found, "; ".join(found) or "matches manifest"))
    for namespace in of_kind(objects, "Namespace"):
        name = namespace["metadata"]["name"]
        known = {o["metadata"]["name"] for o in of_kind(objects, "NetworkPolicy", name)}
        try:
            live_policies = {p["metadata"]["name"] for p in kubectl.items("networkpolicies", name)}
        except ClusterError as exc:
            results.append((f"extra policies in {name}", False, str(exc)))
            continue
        extra = sorted(live_policies - known)
        results.append((f"extra policies in {name}", not extra, ", ".join(extra) or "none"))
    return results


def check_access(kubectl: Kubectl) -> list[Result]:
    results = []
    for account, verb, resource, namespace, expected in ACCESS_MATRIX:
        answer = kubectl(
            "auth", "can-i", verb, resource, "-n", namespace, "--as", f"system:serviceaccount:lab-ops:{account}"
        ).stdout.strip()
        wanted = "yes" if expected else "no"
        results.append((f"{account} {verb} {resource} in {namespace}", answer.split(" ")[0] == wanted,
                        f"answer {answer or 'none'}, expected {wanted}"))
    return results


def pod(name: str, namespace: str, containers: list[dict], restricted: bool = True) -> dict:
    spec: dict = {"restartPolicy": "Never", "automountServiceAccountToken": False, "containers": []}
    if restricted:
        spec["securityContext"] = {
            "runAsNonRoot": True, "runAsUser": 65534, "seccompProfile": {"type": "RuntimeDefault"},
        }
    for number, extra in enumerate(containers):
        container = {"name": f"c{number}", "image": PROBE_IMAGE, "command": ["sleep", "300"], **extra}
        if restricted:
            container["securityContext"] = {
                "allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True, "capabilities": {"drop": ["ALL"]},
            }
        spec["containers"].append(container)
    return {
        "apiVersion": "v1", "kind": "Pod",
        "metadata": {"name": name, "namespace": namespace, "labels": {"app": PROBE_LABEL, "probe": name}},
        "spec": spec,
    }


def check_admission(kubectl: Kubectl) -> list[Result]:
    """Send pods as a server-side dry run. Admission runs in full and nothing is created."""
    big = {"resources": {"limits": {"cpu": "1", "memory": "128Mi"}}}
    cases = [
        ("compliant pod is accepted", pod("dry-ok", "lab-ops", [{}]), None),
        ("pod without a securityContext is refused", pod("dry-psa", "lab-ops", [{}], restricted=False), "PodSecurity"),
        ("container above the LimitRange max is refused",
         pod("dry-max", "lab-ops", [{"resources": {"limits": {"cpu": "2"}}}]), "maximum cpu usage"),
        ("pod above the quota is refused", pod("dry-quota", "lab-ops", [big, big, big]), "exceeded quota"),
    ]
    results = []
    for name, manifest, expected in cases:
        result = kubectl("create", "--dry-run=server", "-f", "-", stdin=json.dumps(manifest))
        if expected is None:
            results.append((name, result.returncode == 0, "accepted" if result.returncode == 0 else "refused"))
        else:
            hit = result.returncode != 0 and expected in result.stderr
            results.append((name, hit, f"refused: {expected}" if hit else "not refused for the expected reason"))
    return results


def allow_policies() -> dict:
    def policy(name: str, probe: str, direction: str, peer: str, side: str) -> dict:
        return {
            "apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
            "metadata": {"name": name, "namespace": "lab-apps", "labels": {"app": PROBE_LABEL}},
            "spec": {
                "podSelector": {"matchLabels": {"probe": probe}},
                "policyTypes": [direction],
                direction.lower(): [{
                    side: [{"podSelector": {"matchLabels": {"probe": peer}}}],
                    "ports": [{"protocol": "TCP", "port": 8080}],
                }],
            },
        }
    return {"apiVersion": "v1", "kind": "List", "items": [
        policy("probe-allow-in", "probe-server", "Ingress", "probe-client", "from"),
        policy("probe-allow-out", "probe-client", "Egress", "probe-server", "to"),
    ]}


def check_enforcement(kubectl: Kubectl) -> list[Result]:
    """Show that default-deny blocks traffic, using an allow rule as the positive control."""
    server = pod("probe-server", "lab-apps", [{"command": ["httpd", "-f", "-p", "8080", "-h", "/etc"]}])
    client = pod("probe-client", "lab-apps", [{}])
    selector = f"app={PROBE_LABEL}"

    def cleanup() -> None:
        kubectl.ok("delete", "networkpolicy,pod", "-n", "lab-apps", "-l", selector,
                   "--ignore-not-found", "--grace-period=1", timeout=90)

    def connects(address: str) -> bool:
        return kubectl("exec", "-n", "lab-apps", "probe-client", "--",
                       "nc", "-z", "-w", "2", address, "8080").returncode == 0

    def wait_for(address: str, wanted: bool) -> bool:
        """Policies reach the data plane shortly after the API accepts them, so allow a few seconds."""
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if connects(address) == wanted:
                return True
            time.sleep(1)
        return False

    cleanup()
    try:
        kubectl.ok("create", "-f", "-", stdin=json.dumps({"apiVersion": "v1", "kind": "List", "items": [server, client]}))
        kubectl.ok("wait", "-n", "lab-apps", "--for=condition=Ready", "pod", "-l", selector, "--timeout=90s", timeout=100)
        address = kubectl.get("pod", "probe-server", "lab-apps")["status"]["podIP"]
        dns = kubectl("exec", "-n", "lab-apps", "probe-client", "--",
                      "nslookup", "kubernetes.default.svc.cluster.local").returncode == 0
        denied = wait_for(address, False)
        kubectl.ok("create", "-f", "-", stdin=json.dumps(allow_policies()))
        allowed = wait_for(address, True)
        kubectl.ok("delete", "networkpolicy", "-n", "lab-apps", "-l", selector)
        denied_again = wait_for(address, False)
    finally:
        cleanup()
    return [
        ("DNS lookup from a restricted pod", dns, "resolved" if dns else "failed"),
        ("pod to pod under default-deny", denied, "blocked" if denied else "CONNECTED, policy is not enforced"),
        ("pod to pod with an allow rule", allowed, "connected" if allowed else "blocked"),
        ("pod to pod after removing the rule", denied_again, "blocked" if denied_again else "CONNECTED"),
    ]
