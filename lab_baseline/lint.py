"""Offline rules. Nothing in this file talks to a cluster."""

from __future__ import annotations

from .manifests import label, quantity

API_VERSIONS = {
    "Namespace": "v1",
    "ResourceQuota": "v1",
    "LimitRange": "v1",
    "ServiceAccount": "v1",
    "NetworkPolicy": "networking.k8s.io/v1",
    "Role": "rbac.authorization.k8s.io/v1",
    "RoleBinding": "rbac.authorization.k8s.io/v1",
}
PSA_LABEL = "pod-security.kubernetes.io/enforce"
RISKY_VERBS = {"escalate", "bind", "impersonate"}
RISKY_RESOURCES = {"secrets", "pods/exec", "pods/attach", "serviceaccounts/token"}


def of_kind(objects: list[dict], kind: str, namespace: str | None = None) -> list[dict]:
    return [
        o for o in objects
        if o["kind"] == kind and (namespace is None or o["metadata"].get("namespace") == namespace)
    ]


def is_default_deny(policy: dict) -> bool:
    spec = policy.get("spec") or {}
    return (
        not spec.get("podSelector")
        and set(spec.get("policyTypes") or []) == {"Ingress", "Egress"}
        and not spec.get("ingress")
        and not spec.get("egress")
    )


def allows_dns(policy: dict) -> bool:
    spec = policy.get("spec") or {}
    if spec.get("podSelector"):
        return False
    ports = {
        (port.get("protocol", "TCP"), port.get("port"))
        for rule in spec.get("egress") or []
        for port in rule.get("ports") or []
    }
    return {("UDP", 53), ("TCP", 53)} <= ports


def check_structure(objects: list[dict]) -> list[str]:
    problems = []
    seen = set()
    declared = {o["metadata"]["name"] for o in of_kind(objects, "Namespace")}
    for obj in objects:
        name = label(obj)
        if name in seen:
            problems.append(f"{name}: defined twice")
        seen.add(name)
        expected = API_VERSIONS.get(obj["kind"])
        if expected is None:
            problems.append(f"{name}: kind is not part of the baseline")
            continue
        if obj["apiVersion"] != expected:
            problems.append(f"{name}: apiVersion is {obj['apiVersion']}, expected {expected}")
        if obj["kind"] == "Namespace":
            continue
        namespace = obj["metadata"].get("namespace")
        if not namespace:
            problems.append(f"{name}: no namespace")
        elif namespace not in declared:
            problems.append(f"{name}: namespace {namespace} is not declared")
    return problems


def check_namespaces(objects: list[dict]) -> list[str]:
    problems = []
    for namespace in of_kind(objects, "Namespace"):
        name = namespace["metadata"]["name"]
        if (namespace["metadata"].get("labels") or {}).get(PSA_LABEL) != "restricted":
            problems.append(f"Namespace/{name}: {PSA_LABEL} is not restricted")
        for kind in ("ResourceQuota", "LimitRange"):
            if not of_kind(objects, kind, name):
                problems.append(f"Namespace/{name}: no {kind}")
        policies = of_kind(objects, "NetworkPolicy", name)
        if not any(is_default_deny(p) for p in policies):
            problems.append(f"Namespace/{name}: no default-deny policy for both directions")
        if not any(allows_dns(p) for p in policies):
            problems.append(f"Namespace/{name}: no policy allows DNS on UDP and TCP 53")
    return problems


def check_limits(objects: list[dict]) -> list[str]:
    problems = []
    for limit_range in of_kind(objects, "LimitRange"):
        name = label(limit_range)
        namespace = limit_range["metadata"].get("namespace")
        for item in limit_range["spec"]["limits"]:
            if item.get("type") != "Container":
                continue
            for resource in ("cpu", "memory"):
                try:
                    request, default, maximum = (
                        quantity(item[key][resource]) for key in ("defaultRequest", "default", "max")
                    )
                except (KeyError, ValueError) as exc:
                    problems.append(f"{name}: {resource} needs a valid defaultRequest, default and max ({exc})")
                    continue
                if not request <= default <= maximum:
                    problems.append(f"{name}: {resource} must satisfy defaultRequest <= default <= max")
                for quota in of_kind(objects, "ResourceQuota", namespace):
                    hard = quota["spec"]["hard"].get(f"limits.{resource}")
                    if hard is not None and maximum > quantity(hard):
                        problems.append(f"{name}: {resource} max is above the namespace quota")
    return problems


def check_rbac(objects: list[dict]) -> list[str]:
    problems = []
    roles = {(o["metadata"].get("namespace"), o["metadata"]["name"]) for o in of_kind(objects, "Role")}
    accounts = {(o["metadata"].get("namespace"), o["metadata"]["name"]) for o in of_kind(objects, "ServiceAccount")}
    for account in of_kind(objects, "ServiceAccount"):
        if account.get("automountServiceAccountToken") is not False:
            problems.append(f"{label(account)}: automountServiceAccountToken is not false")
    for role in of_kind(objects, "Role"):
        for rule in role.get("rules") or []:
            verbs, resources = set(rule.get("verbs") or []), set(rule.get("resources") or [])
            if "*" in verbs | resources | set(rule.get("apiGroups") or []):
                problems.append(f"{label(role)}: wildcard in a rule")
            for bad in sorted(verbs & RISKY_VERBS) + sorted(resources & RISKY_RESOURCES):
                problems.append(f"{label(role)}: grants {bad}")
    for binding in of_kind(objects, "RoleBinding"):
        namespace, ref = binding["metadata"].get("namespace"), binding["roleRef"]
        if ref["kind"] != "Role" or (namespace, ref["name"]) not in roles:
            problems.append(f"{label(binding)}: roleRef {ref['kind']}/{ref['name']} is not a Role in {namespace}")
        for subject in binding.get("subjects") or []:
            if subject["kind"] != "ServiceAccount":
                problems.append(f"{label(binding)}: subject {subject['kind']}/{subject['name']} is not a ServiceAccount")
            elif (subject.get("namespace"), subject["name"]) not in accounts:
                problems.append(f"{label(binding)}: ServiceAccount {subject['name']} is not declared")
    return problems


def check_kustomization(files: list[str], resources: list[str]) -> list[str]:
    problems = [f"kustomization.yaml: {name} is not listed" for name in files if name not in resources]
    problems += [f"kustomization.yaml: {name} does not exist" for name in resources if name not in files]
    return problems


CHECKS = {
    "structure": check_structure,
    "namespaces": check_namespaces,
    "limits": check_limits,
    "rbac": check_rbac,
}
