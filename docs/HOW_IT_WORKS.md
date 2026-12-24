# How it works

A reference to the rules. The [field guide](FIELD_GUIDE.md) covers running and changing them.

## Offline lint

`lint` reads every `.yaml` file in `manifests/` and applies the rules in `lab_baseline/lint.py`.

| Group | A problem is reported when |
| --- | --- |
| `structure` | An object is defined twice, has the wrong `apiVersion`, is of a kind the baseline doesn't use, or names a namespace that isn't declared |
| `namespaces` | A namespace doesn't enforce `restricted`, or lacks a quota, a limit range, a default-deny policy for both directions, or a DNS rule on UDP and TCP 53 |
| `limits` | `defaultRequest <= default <= max` doesn't hold, or a container maximum is larger than the namespace quota |
| `rbac` | A role has a wildcard, or grants Secrets, `pods/exec`, `pods/attach`, `serviceaccounts/token`, `escalate`, `bind` or `impersonate`. A binding points at something undeclared, or at anything other than a Role and a ServiceAccount |
| `kustomization` | A file exists but isn't listed, or is listed but doesn't exist |

This is a policy check, not a schema check. A misspelt field gets past it. `kubectl apply --dry-run=server` or kubeconform catches those.

## Comparing with the cluster

`differences()` walks the manifest and looks for each value in the live object. Fields that only exist on the live side are ignored, because the API server adds defaults, a UID and status. Quantities are compared by value, so `1000m` equals `1`.

The consequence is that an extra field added by hand to a live object isn't reported. Network policies get a separate check for this, since they add up: one additional permissive policy cancels a default deny. Any policy in the two namespaces that isn't in the manifests is a failure.

## Access

`ACCESS_MATRIX` in `lab_baseline/live.py` lists ten questions with expected answers. Each goes to `kubectl auth can-i --as`, so your own account needs permission to impersonate. The admin user that kind creates has it. Six of the ten expect "no".

## Admission

Four pods are sent with `--dry-run=server`. The API server runs admission in full and creates nothing. One pod should be accepted, and the other three should be refused by pod security, the limit range and the quota. The refusal text is checked too, so a refusal for some other reason counts as a failure.

## Network policy probe

A cluster accepts NetworkPolicy objects whether or not its network plugin enforces them. The probe finds out:

1. Start `probe-server` (listening on 8080) and `probe-client` in `lab-apps`.
2. Resolve `kubernetes.default.svc.cluster.local` from the client.
3. Try to connect. It should be blocked.
4. Add an ingress rule and an egress rule for this one port, and try again. It should connect.
5. Remove the rules and try once more. It should be blocked again.

Step 4 is the control. Without it, a server that never started would look the same as a policy that works. Both directions need a rule because the default deny covers both.

Policies take a moment to reach the network layer, so each step retries for up to 20 seconds. The pods and rules carry the label `app=lab-baseline-probe` and are deleted at the end, including after an error.
