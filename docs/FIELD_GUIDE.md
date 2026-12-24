# Field guide

For whoever runs this on a class machine, fixes it or changes it. The [README](../README.md) has the quick start and [HOW_IT_WORKS.md](HOW_IT_WORKS.md) lists the rules.

## What it is for

A new kind cluster lets any pod talk to any other, run as root and use all the memory on the laptop. That is convenient until a learner's exercise takes the machine down, or a security lesson has nothing to push against. This baseline puts ordinary limits in place first, so later exercises run into them.

## The pieces

| Path | Responsibility |
| --- | --- |
| `manifests/` | The baseline itself. Plain YAML with a kustomization, usable without the Python tool |
| `cluster/kind-config.yaml` | One control-plane node |
| `lab_baseline/manifests.py` | Loading YAML and converting quantities |
| `lab_baseline/lint.py` | Offline rules |
| `lab_baseline/live.py` | Checks against a cluster, including the probe |
| `lab_baseline/bootstrap.py` | Finding or creating a cluster, applying and removing the baseline |
| `lab_baseline/kube.py` | The only place that runs `kubectl` or `kind` |
| `lab_baseline/cli.py` | Arguments, reports and exit codes |

## Choices

**The context is passed on every kubectl call.** `verify` may read the active context, but it resolves the name once and passes it from then on. `teardown` refuses to guess and needs `--context`.

**Only kind clusters are created.** Installing k3s needs root and changes the host, and Docker Desktop's Kubernetes is a setting in its window. For those the tool looks for a context and says what to do if it isn't there.

**`restricted` is enforced from the start.** Many public example images run as root and will be refused. For a lab this is useful, but expect to add a `securityContext` to anything copied from a tutorial.

**Service account tokens aren't mounted.** A pod that needs the API has to ask for one.

## When it goes wrong

| What you see | Cause | What to do |
| --- | --- | --- |
| `kind could not list clusters` | Docker isn't running | Start it and run `bootstrap` again |
| `context was not found for specified context` | Wrong `--context` | `kubectl config get-contexts` |
| `no kubeconfig context named default` | k3s isn't installed, or its kubeconfig isn't merged | Follow the hint in the message |
| `violates PodSecurity "restricted"` on your own pod | No suitable `securityContext` | Copy the one in `pod()` in `lab_baseline/live.py` |
| `exceeded quota` | The namespace is full | Delete finished work, or raise the quota |
| Deployment has no pods and no error | The ReplicaSet was refused | `kubectl -n lab-apps describe replicaset` |
| `CONNECTED, policy is not enforced` | The network plugin ignores policies | Use a current kind release, or a plugin that enforces them |
| `extra policies` fails | Someone added a policy | Delete it, or add it to the manifests |

## Changing it

Edit the YAML, run `lint`, then `kubectl diff -k manifests` and `bootstrap`. Finish with `verify --probe`.

**Another namespace.** Add it to all of files 00 to 30. `lint` names whatever is missing.

**Another service account.** Add the account, role and binding to `40-rbac.yaml`, then rows to `ACCESS_MATRIX`. Include some that expect "no".

**A policy for a real exercise.** Keep it with the exercise. `verify` will report it as extra while it exists, which is a reminder to remove it afterwards.

## Removing it

```bash
python -m lab_baseline teardown --context kind-portfolio-lab
kind delete cluster --name portfolio-lab
```

The first command keeps the cluster. The second deletes it along with everything any other project put in it.
