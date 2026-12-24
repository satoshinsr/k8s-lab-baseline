"""A thin wrapper around kubectl. Every call names its context."""

from __future__ import annotations

import json
import subprocess


class ClusterError(RuntimeError):
    """kubectl is missing, timed out, or could not reach the cluster."""


def run(command: list[str], stdin: str | None = None, timeout: int = 60) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            command, input=stdin, capture_output=True, text=True, encoding="utf-8", timeout=timeout, check=False
        )
    except FileNotFoundError:
        raise ClusterError(f"{command[0]} is not installed or not on PATH") from None
    except subprocess.TimeoutExpired:
        raise ClusterError(f"{command[0]} did not finish within {timeout} seconds") from None


def current_context() -> str:
    result = run(["kubectl", "config", "current-context"])
    if result.returncode:
        raise ClusterError("kubeconfig has no current context")
    return result.stdout.strip()


def contexts() -> list[str]:
    return run(["kubectl", "config", "get-contexts", "-o", "name"]).stdout.split()


class Kubectl:
    def __init__(self, context: str):
        self.context = context

    def __call__(self, *args: str, stdin: str | None = None, timeout: int = 60) -> subprocess.CompletedProcess:
        return run(["kubectl", "--context", self.context, *args], stdin=stdin, timeout=timeout)

    def ok(self, *args: str, stdin: str | None = None, timeout: int = 60) -> str:
        """Run a command that has to succeed, and return its output."""
        result = self(*args, stdin=stdin, timeout=timeout)
        if result.returncode:
            lines = result.stderr.strip().splitlines()
            raise ClusterError(f"kubectl {args[0]} failed: {lines[-1] if lines else 'no message'}")
        return result.stdout

    def get(self, kind: str, name: str, namespace: str | None = None) -> dict | None:
        """Return one object, or None if it does not exist."""
        args = ["get", kind, name, "-o", "json", "--ignore-not-found"]
        if namespace:
            args += ["-n", namespace]
        output = self.ok(*args)
        return json.loads(output) if output.strip() else None

    def items(self, kind: str, namespace: str | None = None) -> list[dict]:
        args = ["get", kind, "-o", "json"]
        if namespace:
            args += ["-n", namespace]
        return json.loads(self.ok(*args))["items"]
