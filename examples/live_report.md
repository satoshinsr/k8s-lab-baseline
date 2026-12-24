# Live baseline check

37 passed, 0 failed.

## Nodes

| Result | Check | Detail |
| --- | --- | --- |
| pass | nodes ready | 1 of 1 |

## Objects

| Result | Check | Detail |
| --- | --- | --- |
| pass | Namespace/lab-apps | matches manifest |
| pass | Namespace/lab-ops | matches manifest |
| pass | ResourceQuota/lab-apps/lab-quota | matches manifest |
| pass | ResourceQuota/lab-ops/lab-quota | matches manifest |
| pass | LimitRange/lab-apps/lab-limits | matches manifest |
| pass | LimitRange/lab-ops/lab-limits | matches manifest |
| pass | NetworkPolicy/lab-apps/default-deny-all | matches manifest |
| pass | NetworkPolicy/lab-apps/allow-dns-egress | matches manifest |
| pass | NetworkPolicy/lab-ops/default-deny-all | matches manifest |
| pass | NetworkPolicy/lab-ops/allow-dns-egress | matches manifest |
| pass | ServiceAccount/lab-ops/lab-viewer | matches manifest |
| pass | ServiceAccount/lab-ops/lab-deployer | matches manifest |
| pass | Role/lab-apps/lab-viewer | matches manifest |
| pass | Role/lab-apps/lab-deployer | matches manifest |
| pass | RoleBinding/lab-apps/lab-viewer | matches manifest |
| pass | RoleBinding/lab-apps/lab-deployer | matches manifest |
| pass | extra policies in lab-apps | none |
| pass | extra policies in lab-ops | none |

## Access

| Result | Check | Detail |
| --- | --- | --- |
| pass | lab-viewer list pods in lab-apps | answer yes, expected yes |
| pass | lab-viewer create deployments.apps in lab-apps | answer no, expected no |
| pass | lab-viewer get secrets in lab-apps | answer no, expected no |
| pass | lab-viewer list pods in kube-system | answer no, expected no |
| pass | lab-deployer create deployments.apps in lab-apps | answer yes, expected yes |
| pass | lab-deployer create jobs.batch in lab-apps | answer yes, expected yes |
| pass | lab-deployer get secrets in lab-apps | answer no, expected no |
| pass | lab-deployer create pods/exec in lab-apps | answer no, expected no |
| pass | lab-deployer create rolebindings.rbac.authorization.k8s.io in lab-apps | answer no, expected no |
| pass | lab-deployer create deployments.apps in lab-ops | answer no, expected no |

## Admission

| Result | Check | Detail |
| --- | --- | --- |
| pass | compliant pod is accepted | accepted |
| pass | pod without a securityContext is refused | refused: PodSecurity |
| pass | container above the LimitRange max is refused | refused: maximum cpu usage |
| pass | pod above the quota is refused | refused: exceeded quota |

## Network policy enforcement

| Result | Check | Detail |
| --- | --- | --- |
| pass | DNS lookup from a restricted pod | resolved |
| pass | pod to pod under default-deny | blocked |
| pass | pod to pod with an allow rule | connected |
| pass | pod to pod after removing the rule | blocked |
