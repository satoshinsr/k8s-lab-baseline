# k8s-lab-baseline

A starting point for a local Kubernetes teaching cluster. It creates two namespaces with quotas, default limits, default-deny network policies and two limited service accounts, then checks that the running cluster matches the files.

[Sample report](examples/live_report.md) · [Field guide](docs/FIELD_GUIDE.md) · [How it works](docs/HOW_IT_WORKS.md) · [Build log](docs/BUILD_LOG.md) · [Licence](LICENSE)

## Requirements

- Python 3.10 or later, and PyYAML
- `kubectl`
- A local cluster: kind with Docker, Docker Desktop's Kubernetes, or k3s

## Quickstart with kind

Run these from the repository root.

```bash
python -m pip install -r requirements.txt
python -m lab_baseline lint
python -m lab_baseline bootstrap --provider kind --name portfolio-lab
python -m lab_baseline verify --context kind-portfolio-lab --probe
```

`bootstrap` creates the kind cluster if there isn't one with that name, waits for the nodes and applies `manifests/`. Running it again is safe.

For the other two providers the cluster has to exist first:

| Provider | Context it looks for | What you do beforehand |
| --- | --- | --- |
| `docker-desktop` | `docker-desktop` | Turn on Kubernetes in Docker Desktop's settings |
| `k3s` | `default` | Install k3s and merge `/etc/rancher/k3s/k3s.yaml` into your kubeconfig |

Use `--context` if yours has a different name. Only kind has been tested; see the [build log](docs/BUILD_LOG.md).

## What gets applied

| File | Contents |
| --- | --- |
| `manifests/00-namespaces.yaml` | `lab-apps` and `lab-ops`, both enforcing the `restricted` pod security standard |
| `manifests/10-resourcequotas.yaml` | Caps on CPU, memory and pod count. No NodePort or LoadBalancer services |
| `manifests/20-limitranges.yaml` | Default and maximum CPU and memory for each container |
| `manifests/30-networkpolicies.yaml` | Default deny in both directions, plus DNS to `kube-system` |
| `manifests/40-rbac.yaml` | `lab-viewer` and `lab-deployer`, limited to `lab-apps` |

## Commands

| Command | What it does |
| --- | --- |
| `lint` | Checks the files offline |
| `bootstrap` | Finds or creates the cluster and applies the files |
| `verify` | Compares a live cluster with the files. Uses the active context unless you pass `--context` |
| `verify --probe` | Also starts two temporary pods in `lab-apps` to see whether network policies are enforced |
| `teardown --context NAME` | Deletes both namespaces and everything in them. The cluster stays |

`verify` takes `--out FILE` for a Markdown report and `--json` for JSON.

Exit codes are 0 when every check passes, 1 when one fails, and 2 when the tool can't run, for example because the context doesn't exist.

## Limits

- It is for a lab on one machine. There is no ingress, storage, monitoring or backup.
- `lab-deployer` can't read Secrets directly, but anyone who can create a Deployment can mount a Secret from the same namespace into it. Treat that account as able to read them.
- A network policy only works if the cluster's network plugin enforces it. Run `verify --probe` before relying on one.

## Tests

```bash
python -m pip install pytest
python -m pytest
```

These need no cluster. The [build log](docs/BUILD_LOG.md) says what was run live.
