import pytest

from lab_baseline import lint


def has(problems, text):
    return any(text in p for p in problems)


def test_shipped_manifests_are_clean(objects):
    assert [p for check in lint.CHECKS.values() for p in check(objects)] == []


def test_duplicate(objects):
    assert has(lint.check_structure(objects + [objects[0]]), "defined twice")


def test_undeclared_namespace(objects, find):
    find("ResourceQuota", "lab-quota", "lab-apps")["metadata"]["namespace"] = "elsewhere"
    assert has(lint.check_structure(objects), "elsewhere is not declared")


def test_missing_namespace(objects, find):
    del find("Role", "lab-viewer", "lab-apps")["metadata"]["namespace"]
    assert has(lint.check_structure(objects), "no namespace")


def test_old_api_version(objects, find):
    find("NetworkPolicy", "default-deny-all", "lab-apps")["apiVersion"] = "extensions/v1beta1"
    assert has(lint.check_structure(objects), "expected networking.k8s.io/v1")


def test_unexpected_kind(objects):
    objects.append({"apiVersion": "v1", "kind": "Secret", "metadata": {"name": "x", "namespace": "lab-apps"}})
    assert has(lint.check_structure(objects), "not part of the baseline")


def test_weak_pod_security(objects, find):
    find("Namespace", "lab-apps")["metadata"]["labels"][lint.PSA_LABEL] = "baseline"
    assert has(lint.check_namespaces(objects), "is not restricted")


@pytest.mark.parametrize("kind, name, message", [
    ("ResourceQuota", "lab-quota", "no ResourceQuota"), ("LimitRange", "lab-limits", "no LimitRange"),
    ("NetworkPolicy", "default-deny-all", "no default-deny"), ("NetworkPolicy", "allow-dns-egress", "allows DNS"),
])
def test_namespace_missing_a_piece(objects, find, kind, name, message):
    objects.remove(find(kind, name, "lab-ops"))
    problems = lint.check_namespaces(objects)
    assert len(problems) == 1 and message in problems[0]


@pytest.mark.parametrize("change", [
    {"policyTypes": ["Ingress"]}, {"podSelector": {"matchLabels": {"a": "b"}}}, {"ingress": [{}]}, {"egress": [{}]},
])
def test_not_a_default_deny(find, change):
    policy = find("NetworkPolicy", "default-deny-all", "lab-apps")
    policy["spec"].update(change)
    assert not lint.is_default_deny(policy)


def test_dns_needs_both_protocols(find):
    policy = find("NetworkPolicy", "allow-dns-egress", "lab-apps")
    policy["spec"]["egress"][0]["ports"].pop()
    assert not lint.allows_dns(policy)


def test_limit_order(objects, find):
    find("LimitRange", "lab-limits", "lab-apps")["spec"]["limits"][0]["default"]["cpu"] = "2"
    assert has(lint.check_limits(objects), "defaultRequest <= default <= max")


def test_limit_above_quota(objects, find):
    find("LimitRange", "lab-limits", "lab-ops")["spec"]["limits"][0]["max"]["memory"] = "8Gi"
    assert has(lint.check_limits(objects), "above the namespace quota")


def test_limit_missing_default(objects, find):
    del find("LimitRange", "lab-limits", "lab-ops")["spec"]["limits"][0]["default"]
    assert has(lint.check_limits(objects), "needs a valid")


@pytest.mark.parametrize("field, value, message", [
    ("verbs", "*", "wildcard"), ("resources", "*", "wildcard"), ("apiGroups", "*", "wildcard"),
    ("verbs", "escalate", "grants escalate"), ("resources", "secrets", "grants secrets"),
    ("resources", "pods/exec", "grants pods/exec"),
])
def test_risky_rules(objects, find, field, value, message):
    find("Role", "lab-viewer", "lab-apps")["rules"][0][field].append(value)
    assert has(lint.check_rbac(objects), message)


def test_binding_to_cluster_role(objects, find):
    find("RoleBinding", "lab-viewer", "lab-apps")["roleRef"] = {"kind": "ClusterRole", "name": "cluster-admin"}
    assert has(lint.check_rbac(objects), "ClusterRole/cluster-admin")


def test_binding_to_unknown_account(objects, find):
    find("RoleBinding", "lab-viewer", "lab-apps")["subjects"][0]["name"] = "ghost"
    assert has(lint.check_rbac(objects), "ghost is not declared")


def test_binding_to_a_user(objects, find):
    find("RoleBinding", "lab-viewer", "lab-apps")["subjects"][0].update(kind="User", name="someone")
    assert has(lint.check_rbac(objects), "is not a ServiceAccount")


def test_token_mounting(objects, find):
    del find("ServiceAccount", "lab-viewer", "lab-ops")["automountServiceAccountToken"]
    assert has(lint.check_rbac(objects), "automountServiceAccountToken")


def test_kustomization():
    problems = lint.check_kustomization(["a.yaml", "b.yaml"], ["a.yaml", "c.yaml"])
    assert has(problems, "b.yaml is not listed") and has(problems, "c.yaml does not exist")
