# Build log

Initial release, December 2026.

## Test environment

Windows 11 with Docker Desktop (engine 29.10.2), kind v0.33.0, kubectl v1.36.1 and Python 3.14.6. The cluster was one kind node running Kubernetes v1.37.0.

## What was run

Offline:

- `python -m pytest`: 77 passed, 0 skipped, 0 failed.
- `python -m lab_baseline lint`: 5 passed, 0 failed, over 16 objects.
- kubeconform in strict mode, with the Kubernetes 1.36.0 schemas: 16 valid, 0 invalid, 0 skipped. That is one minor version behind the cluster.

Against the live cluster:

- `bootstrap` found the existing kind cluster and applied all 16 objects.
- `verify --probe`: 37 passed, 0 failed. The output is in [examples/live_report.md](../examples/live_report.md).
- Network policies are enforced by the plugin in this kind release (`kindnetd` v20260820). The probe was blocked, connected with an allow rule, and was blocked again without it.
- Drift: the quota was changed by hand and a permissive policy was added. `verify` reported exactly those two and exited with code 1. Both were then put back.
- An unknown context, and `--provider k3s` with no k3s context, each gave a one-line error and exit code 2.
- `bootstrap --name lab-create-test` created a second kind cluster from nothing and applied the baseline. `teardown` then removed both namespaces and left the cluster running. That test cluster was deleted afterwards.

## What was not run

- k3s and Docker Desktop's Kubernetes, beyond the missing-context message.
- Linux and macOS hosts.
- Clusters with more than one node.

## Decisions

- One Python tool replaces separate Bash and PowerShell scripts, so there is a single version to test.
- The checks compare against the manifests instead of a second list of expected values, which would drift. The access matrix is the exception, because it has to state what should be refused.
