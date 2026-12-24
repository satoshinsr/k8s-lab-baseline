"""The live checks, run against a stand-in for kubectl."""

import copy
import json
import subprocess

import pytest

from lab_baseline import bootstrap, cli, kube, live
from lab_baseline.kube import ClusterError


class FakeKubectl:
    """Serves objects from a list and answers commands from a function."""

    def __init__(self, objects=(), answer=None):
        self.objects = list(objects)
        self.answer = answer or (lambda args, stdin: (0, "", ""))
        self.calls = []

    def __call__(self, *args, stdin=None, timeout=60):
        self.calls.append(args)
        code, out, err = self.answer(args, stdin)
        return subprocess.CompletedProcess(args, code, out, err)

    def ok(self, *args, stdin=None, timeout=60):
        result = self(*args, stdin=stdin)
        if result.returncode:
            raise ClusterError(result.stderr)
        return result.stdout

    def get(self, kind, name, namespace=None):
        for obj in self.objects:
            if (obj["kind"].lower(), obj["metadata"]["name"], obj["metadata"].get("namespace")) == (kind.lower(), name, namespace):
                return obj
        return None

    def items(self, kind, namespace=None):
        wanted = {"networkpolicies": "NetworkPolicy", "nodes": "Node"}[kind]
        return [o for o in self.objects if o["kind"] == wanted and o["metadata"].get("namespace") == namespace]


def node(ready):
    return {"kind": "Node", "metadata": {"name": "n"},
            "status": {"conditions": [{"type": "Ready", "status": "True" if ready else "False"}]}}


def test_server_defaults_are_ignored():
    assert live.differences({"a": 1, "b": ["x"]}, {"a": 1, "b": ["x"], "uid": "zzz"}) == []


def test_equal_quantities_match():
    assert live.differences({"cpu": "1000m"}, {"cpu": "1"}) == []


@pytest.mark.parametrize("wanted, found", [
    ({"a": "20"}, {"a": "50"}), ({"a": [1, 2]}, {"a": [1]}), ({"a": {"b": 1}}, {}), ({"a": False}, {"a": True}),
])
def test_drift_is_found(wanted, found):
    assert len(live.differences(wanted, found)) == 1


def test_empty_selector_matches_missing_one():
    assert live.differences({"podSelector": {}}, {}) == []


def test_objects_match(objects):
    results = live.check_objects(FakeKubectl(copy.deepcopy(objects)), objects)
    assert len(results) == 18 and all(ok for _, ok, _ in results)


def test_objects_missing_and_extra(objects):
    present = copy.deepcopy(objects)[:-1]
    present.append({"kind": "NetworkPolicy", "metadata": {"name": "open-door", "namespace": "lab-apps"}})
    failed = {name: detail for name, ok, detail in live.check_objects(FakeKubectl(present), objects) if not ok}
    assert failed == {"RoleBinding/lab-apps/lab-deployer": "not found", "extra policies in lab-apps": "open-door"}


@pytest.mark.parametrize("nodes, passed", [([True], True), ([True, False], False), ([], False)])
def test_nodes(nodes, passed):
    assert live.check_nodes(FakeKubectl([node(n) for n in nodes]))[0][1] is passed


def test_access_compares_with_the_matrix():
    everything_allowed = live.check_access(FakeKubectl(answer=lambda a, s: (0, "yes\n", "")))
    assert [ok for _, ok, _ in everything_allowed] == [row[4] for row in live.ACCESS_MATRIX]


def test_admission_needs_the_right_reason():
    results = live.check_admission(FakeKubectl(answer=lambda a, s: (1, "", "connection refused")))
    assert not any(ok for _, ok, _ in results)


def enforcement(enforced):
    """Model a cluster whose network plugin does, or does not, apply policies."""
    state = {"allow": False}

    def answer(args, stdin):
        if args[0] == "create" and "probe-allow-in" in stdin:
            state["allow"] = True
        if args[:2] == ("delete", "networkpolicy"):
            state["allow"] = False
        if args[0] == "exec" and "nc" in args:
            return (0 if state["allow"] or not enforced else 1, "", "")
        return 0, "", ""

    server = {"kind": "Pod", "metadata": {"name": "probe-server", "namespace": "lab-apps"},
              "status": {"podIP": "192.0.2.10"}}
    return FakeKubectl([server], answer)


@pytest.fixture
def fast_clock(monkeypatch):
    now = [0.0]
    monkeypatch.setattr(live.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(live.time, "sleep", lambda s: now.__setitem__(0, now[0] + s))


def test_enforcement_detected(fast_clock):
    assert all(ok for _, ok, _ in live.check_enforcement(enforcement(True)))


def test_plugin_that_ignores_policies_fails(fast_clock):
    results = {name: ok for name, ok, _ in live.check_enforcement(enforcement(False))}
    assert results["pod to pod under default-deny"] is False
    assert results["pod to pod with an allow rule"] is True


def test_probe_cleans_up_after_an_error(fast_clock):
    fake = FakeKubectl(answer=lambda a, s: (1, "", "timed out") if a[0] == "wait" else (0, "", ""))
    with pytest.raises(ClusterError):
        live.check_enforcement(fake)
    assert fake.calls[-1][:2] == ("delete", "networkpolicy,pod")


def test_probe_pods_meet_the_restricted_profile():
    spec = live.pod("x", "lab-apps", [{}])["spec"]
    context = spec["containers"][0]["securityContext"]
    assert spec["securityContext"]["runAsNonRoot"] and not context["allowPrivilegeEscalation"]
    assert context["capabilities"]["drop"] == ["ALL"]


def completed(code=0, out="", err=""):
    return subprocess.CompletedProcess([], code, out, err)


def test_existing_kind_cluster_is_reused(monkeypatch):
    commands = []
    monkeypatch.setattr(bootstrap, "run", lambda c, **k: commands.append(c) or completed(out="portfolio-lab\n"))
    assert bootstrap.ensure_cluster("kind", "portfolio-lab", None)[0] == "kind-portfolio-lab"
    assert commands == [["kind", "get", "clusters"]]


def test_kind_cluster_is_created(monkeypatch):
    commands = []
    monkeypatch.setattr(bootstrap, "run", lambda c, **k: commands.append(c) or completed())
    assert "created" in bootstrap.ensure_cluster("kind", "demo", None)[1]
    assert commands[1][:5] == ["kind", "create", "cluster", "--name", "demo"]


@pytest.mark.parametrize("provider, name", [("k3s", "default"), ("docker-desktop", "docker-desktop")])
def test_other_providers_need_a_context(monkeypatch, provider, name):
    monkeypatch.setattr(bootstrap, "contexts", lambda: [])
    with pytest.raises(ClusterError, match=name):
        bootstrap.ensure_cluster(provider, "x", None)
    monkeypatch.setattr(bootstrap, "contexts", lambda: [name])
    assert bootstrap.ensure_cluster(provider, "x", None)[0] == name


def test_missing_binary():
    with pytest.raises(ClusterError, match="not installed"):
        kube.run(["definitely-not-a-real-command"])


def test_lint_exit_codes(tmp_path, capsys):
    assert cli.main(["lint"]) == 0
    assert "5 passed, 0 failed" in capsys.readouterr().out
    assert cli.main(["--manifests", str(tmp_path), "lint"]) == 2


def test_lint_reports_a_broken_copy(tmp_path):
    for source in cli.DEFAULT_MANIFESTS.glob("*.yaml"):
        (tmp_path / source.name).write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    path = tmp_path / "00-namespaces.yaml"
    path.write_text(path.read_text(encoding="utf-8").replace("restricted", "privileged"), encoding="utf-8")
    assert cli.main(["--manifests", str(tmp_path), "lint"]) == 1


def test_verify_exit_codes_and_report(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(cli, "live_sections", lambda *a: [("Nodes", [("nodes ready", False, "0 of 1")])])
    out = tmp_path / "reports" / "r.md"
    assert cli.main(["verify", "--context", "x", "--json", "--out", str(out)]) == 1
    assert json.loads(capsys.readouterr().out)["Nodes"][0]["passed"] is False
    assert "| FAIL | nodes ready | 0 of 1 |" in out.read_text(encoding="utf-8")
    assert "enforcement is unknown" in out.read_text(encoding="utf-8")


def test_teardown_needs_a_context():
    with pytest.raises(SystemExit):
        cli.main(["teardown"])
