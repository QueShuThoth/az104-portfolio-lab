# AI-200 Lab, Session 4: AKS deployment with manifests and troubleshooting

**Date:** Dec 9
**Where:** `ai200-lab` (its own Terraform state, separate from the AZ Lab)

## What I did
- Verified `Microsoft.ContainerService` registration, `kubectl` client (`v1.36.1`), and East US VM quotas and SKU restrictions before deploying
- Provisioned a 1-node Free-tier AKS cluster (`aks-ai200-eus`, Kubernetes `v1.36.6`, Azure CNI overlay, `Standard_D2as_v4`) using a gitignored folder-local kubeconfig
- Deployed `ConfigMap`, `Secret`, `Deployment` (2 replicas with readiness and liveness probes), and `LoadBalancer` Service manifests, then inspected logs, environment variables, and live CPU/memory metrics
- Scaled the Deployment out to 3 replicas and back to 2, triggered and diagnosed an `ImagePullBackOff` failure (`:v99`) with rollback, fixed a mismatched `ClusterIP` Service selector with empty endpoints, and tested internal connectivity with `kubectl port-forward`
- Cleaned up all Kubernetes objects and local kubeconfig, destroyed all 3 Terraform resources, and verified the subscription cost check

## Verify
- Apply: `Apply complete! Resources: 1 added, 0 changed, 0 destroyed.` after switching `aks_vm_size` to `Standard_D2as_v4` (3 total resources in state; cluster created in **4m 38s**). `kubectl get nodes` showed 1 node (`Ready`, Kubernetes `v1.36.6`)
- **Part 1, deploy manifests:** `configmap/hello-config`, `secret/hello-secret`, `deployment.apps/hello`, and `service/hello` created; both pods reached `1/1 Running` after passing readiness probes; `LoadBalancer` Service received an external IP in **17 s**, and the browser rendered **`AI-200 Lab on AKS`** from the `ConfigMap`
- **Part 2, inspect:** `kubectl describe deployment hello` showed `Scaled up replica set hello-58b4544b89 from 0 to 2`; `kubectl logs -l app=hello --tail=5` showed live `kube-probe/1.36` HTTP 200 checks; `kubectl exec deploy/hello -- printenv TITLE LOG_LEVEL` printed **`AI-200 Lab on AKS`** and **`info`**; `kubectl top pods` reported **`1m` CPU / `47Mi` RAM** and **`1m` CPU / `48Mi` RAM**
- **Part 3, scale:** `kubectl scale deployment hello --replicas=3` launched a 3rd pod (`kw2hp`), and scaling back to 2 terminated it cleanly
- **Part 4, bad image tag (`:v99`) and rollback:** New pod (`hello-698ff8f778-nz9fp`) entered **`ErrImagePull`** then **`ImagePullBackOff`** while both `v1` pods stayed `1/1 Running` and kept the site live. `kubectl get events` reported `rpc error: code = NotFound` on `:v99`. `kubectl rollout undo deployment/hello` rolled back cleanly (`deployment "hello" successfully rolled out`, 2 healthy `1/1 Running` pods)
- **Part 5, mismatched Service selector:** `broken-service.yaml` (`ClusterIP`, `Selector: app=helo`) had empty `Endpoints:` while pods carried label `app=hello`. Changed selector to `app: hello` and re-applied; `kubectl get endpoints hello-broken` populated both private overlay pod endpoints (**`10.244.0.24:80,10.244.0.247:80`**)
- **Part 6, port-forward:** `kubectl port-forward service/hello-broken 8080:80` logged `Handling connection for 8080` and served **`AI-200 Lab on AKS`** at `http://localhost:8080` over the private `ClusterIP` service
- **Part 7, cleanup and destroy:** `kubectl delete -f k8s/` removed all 5 Kubernetes objects and `kubeconfig-ai200` was deleted. `terraform destroy` finished with `Destroy complete! Resources: 3 destroyed.` (AKS cluster **5m 3s**, resource group **1m 9s**)

## What broke
- **Pre-flight nested `k8s/` folder and 0-byte manifests:** The 5 YAML files were initially nested inside `ai200-lab/k8s/k8s/` (with an extra empty `k8s/k8s/k8s/` folder) and `service.yaml` and `broken-service.yaml` were 0 bytes. Moved all 5 files directly under `ai200-lab/k8s/`, populated both Service manifests, and deleted the nested folders before apply
- **`Standard_B2s` rejected in East US (`400 BadRequest`):** Although `Standard BS Family` showed 0/10 vCPU quota, East US restricted `Standard_B2s` for the subscription. Checking live East US quotas also showed `standardBsv2Family` and `standardBasv2Family` at 0 vCPU quota (so `Standard_B2s_v2` would fail too). Switched `aks_vm_size` in `today.auto.tfvars` to `Standard_D2as_v4` (0 restrictions, 0/10 `standardDASv4Family` quota), and apply succeeded on the next run
- Terminal screenshots contain subscription IDs in Terraform paths and an ephemeral LoadBalancer public IP; kept out of this log and all committed files

## What I learned
- AKS Free tier runs the control plane at zero cost (no uptime SLA; Standard tier adds an SLA). System node pools require at least 2 vCPUs and 4 GiB RAM
- Azure CNI overlay assigns pods IPs from a private overlay range (`10.244.x.x`) without exhausting VNet subnet addresses
- `readinessProbe` gates Service traffic (`READY 1/1` only after it passes); `livenessProbe` restarts an unhealthy container. Rolling updates keep existing `Ready` pods alive when a new revision fails with `ImagePullBackOff`
- For `ImagePullBackOff`, `kubectl logs` has no output because the container never started; `kubectl describe pod` and `kubectl get events` surface the image pull error fastest. For `CrashLoopBackOff`, check `kubectl logs <pod> --previous`
- Empty `Endpoints` (or `EndpointSlice` in Kubernetes 1.33+) on a Service usually point to a selector/label mismatch or failing readiness probes
- `kubectl port-forward` tests an internal `ClusterIP` Service from a workstation without exposing a public IP. For private ACR pulls on AKS, `az aks update --attach-acr` grants `AcrPull` to the kubelet managed identity instead of storing registry passwords

## Azure cost check
- `az group list`: only `azure-signup-rg` and `NetworkWatcherRG` (both `rg-ai200-lab-eus` and `MC_rg-ai200-lab-eus_aks-ai200-eus_eastus` are gone). Nothing left billing
- `Standard_D2as_v4` (~`$0.10/hr`) plus 30 GB OS disk and Standard Load Balancer with public IPs, up about 27 minutes: roughly 6 to 7 cents (check Cost Management tomorrow to confirm)

## Next
- AI-200 Lab, Session 5: Custom container on Azure App Service (ACR Tasks cloud build, managed identity `AcrPull`, app settings, Key Vault reference, `WEBSITES_PORT`, tags, and log stream)
