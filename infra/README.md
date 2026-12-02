# Infrastructure and Monitoring (AWS)

The RAG application is provisioned with **Terraform**, configured and deployed with **Ansible**, and monitored with **Nagios Core** (NRPE agent plus a custom Python AI-health plugin) on two EC2 instances.

## Architecture

| Server | Type | Disk | Runs |
|---|---|---|---|
| `rag-devops-app` | m7i-flex.large (2 vCPU, 8 GiB) | 30 GB gp3, encrypted | Docker Compose stack (api, postgres, qdrant), NRPE agent |
| `rag-devops-monitor` | t3.small (2 vCPU, 2 GiB) | 12 GB gp3, encrypted | Nagios Core 4.4.6, Apache, `check_nrpe`, custom AI plugin |

- Region: `ap-southeast-2` (Sydney), default VPC, Ubuntu 24.04 LTS (latest Canonical AMI, found with a Terraform data source).
- Only x86 types are used, because the PyTorch CPU wheel is x86-64 only.
- Both servers get swap files from the `common` role (4 GiB on the app server, 1 GiB on the monitor), because the 1.5B model uses about 6 GiB of the app server's 7.6 GiB.
- Nagios reaches the app server over its **private IP**. Security-group rules that reference another security group only match private addresses.

### Security groups

| Server | Port | Allowed from | Purpose |
|---|---|---|---|
| app | 22 | my IP /32 | SSH / Ansible |
| app | 8000 | my IP /32 and the monitor's security group | App (it has no authentication) |
| app | 5666 | monitor's security group only | NRPE |
| app | ICMP | monitor's security group only | Host-alive check |
| monitor | 22 | my IP /32 | SSH / Ansible |
| monitor | 80 | my IP /32 | Nagios web UI |

All outbound traffic is allowed (apt, Docker images, model download). Nothing is open to `0.0.0.0/0` inbound. Docker publishes port 8000 directly and bypasses the host firewall, so the security group is what restricts access.

## Repository layout

```
infra/
  terraform/   versions.tf, variables.tf, main.tf, outputs.tf, terraform.tfvars.example
  ansible/
    ansible.cfg, site.yml, gen_inventory.sh, nagios_status.sh
    group_vars/        all/vars.yml, all/vault.yml (encrypted), app.yml, monitor.yml
    roles/             common, docker, app, nrpe, nagios_server
```

Git-ignored on purpose: `terraform.tfvars`, `*.tfstate`, `.terraform/`, `tfplan`, `.vault_pass`, `inventory.ini`, `*.pem`, `*.key`.

## Deploy

### Prerequisites (WSL/Linux)
Terraform, Ansible, AWS CLI and git installed, an AWS CLI profile named `project-rag`, and an SSH key pair:

```bash
ssh-keygen -t ed25519 -f ~/.ssh/rag-devops -N "" -C "rag-devops"
```

### 1. Terraform: create the servers

```bash
cd infra/terraform
echo "my_ip_cidr = \"$(curl -s https://checkip.amazonaws.com)/32\"" > terraform.tfvars
terraform init
terraform plan -out=tfplan
terraform apply tfplan
terraform output
```

`variables.tf` rejects any instance type outside the free-plan x86 list (t3.micro, t3.small, c7i-flex.large, m7i-flex.large) and any `my_ip_cidr` that is not a single `/32`. The plan creates 14 resources: 1 key pair, 2 security groups, 9 rules and 2 instances.

### 2. Ansible: configure and deploy

```bash
cd ../ansible
./gen_inventory.sh                 # builds inventory.ini from Terraform outputs
ansible all -m ping
ansible-playbook site.yml
```

Secrets are in an Ansible Vault file (`group_vars/all/vault.yml`). The vault password is in `infra/ansible/.vault_pass` (not in git). **To reproduce this setup you must create your own vault**: put `vault_postgres_password` and `vault_nagios_admin_password` in a new `group_vars/all/vault.yml` and encrypt it with `ansible-vault encrypt`.

The first run takes roughly 10 to 15 minutes, mostly the Docker install, the image build and the 3.1 GB model download. The app role starts the stack in the background and polls `/health` for up to 30 minutes (it does not use `docker compose up --wait`, which gave up after 327 s while the model was still downloading). It then runs `scripts/smoke_test.py` on the server, which also uploads `tests/sample.pdf`.

### Roles

| Role | Hosts | What it does |
|---|---|---|
| `common` | all | apt cache, base packages, timezone, swap file |
| `docker` | app | Docker Engine and Compose plugin from Docker's apt repository |
| `app` | app | clones the repo to `/opt/rag-app`, writes `.env` from a template, starts Compose, waits for `/health`, runs the smoke test |
| `nrpe` | app | NRPE agent, load/disk/process checks, custom memory and Docker checks |
| `nagios_server` | monitor | Nagios Core, Apache with login, host and service definitions, custom AI plugin |

All roles are idempotent: a second run reports `changed=0`.

### Model profile
`llm_model` in `roles/app/defaults/main.yml` selects the model (`Qwen/Qwen2.5-1.5B-Instruct` "full", or `Qwen/Qwen2.5-0.5B-Instruct` "light"). Other settings such as `llm_max_new_tokens` are variables in the same file.

### Destroy

```bash
cd infra/terraform
terraform destroy
```

## Monitoring

Nagios Core runs on the monitor server. Web UI: `http://<monitor_public_ip>/nagios4/` (login `nagiosadmin`; the password is in the Ansible Vault). Access is limited to the operator's IP by the security group and to a login by Apache Digest authentication.

Checks run every minute with 2 attempts (a failure first shows as SOFT, then HARD after the retry). Notifications are off because there is no mail server; the web UI shows the state. The AI Answer Check runs every 5 minutes, because each run costs the app about 16 s of CPU work.

### What is monitored

| Check | How | OK / WARNING / CRITICAL |
|---|---|---|
| Host availability | ICMP ping to the app's private IP | `check_ping`: warning at 3000 ms or 80 % loss, critical at 5000 ms or 100 % loss |
| CPU Load | NRPE `check_load` | critical above 6 / 5 / 4 (1/5/15 min), warning above 4 / 3.5 / 3 |
| Memory | NRPE, custom `check_mem.py` (stdlib) | warning below 10 % available, critical below 5 % |
| Root Disk | NRPE `check_disk` | warning below 20 % free, critical below 10 % |
| Total Processes | NRPE `check_procs` | warning above 300, critical above 500 |
| Docker Containers | NRPE, custom `check_docker_containers.py`, run through one narrow sudo rule | critical if api, postgres or qdrant is missing, stopped or unhealthy |
| App Health Endpoint | `check_http` on `/health` | `/health` returns 503 when postgres, qdrant or a model is unhealthy |
| AI Answer Check | custom `check_rag_ask.py` (stdlib) | see below |

NRPE listens on port 5666 and accepts only localhost and the monitor's private IP (`allowed_hosts`), in addition to the security group. The `nagios` user is not in the `docker` group; it may run only the Docker check script via sudo.

### Custom AI Answer Check

`check_rag_ask.py` asks "Who founded the Zorblax project?", measures the response time, and checks that the reply is valid JSON in the expected format (`answer`, `sources`, `timings_ms`), non-empty, not the "I don't know" refusal, and contains "Maria Santos". It prints performance data (`response_time`, `retrieval_ms`, `generation_ms`, `sources`).

| Situation | Result |
|---|---|
| Correct answer in under 25 s | OK |
| Correct answer, 25 to 45 s | WARNING |
| Correct answer, 45 s or slower, or no reply within 50 s | CRITICAL |
| HTTP 503 "LLM queue is full" | WARNING: the app is busy, not broken |
| Other 5xx, connection failure, invalid JSON or wrong format | CRITICAL |
| Empty answer, refusal, or missing "Maria Santos" | CRITICAL |
| Bad plugin arguments or a 4xx response | UNKNOWN |

The thresholds come from measurements on the EC2 app server: `/ask` takes 14 to 18 s there, against 7 to 8 s on the development PC. The brief's 5 s / 15 s limits would report a healthy system as CRITICAL. The 50 s request timeout stays below Nagios's own 60 s service check timeout. Thresholds are variables in `roles/nagios_server/defaults/main.yml`.

## Tests and results

All tests ran on the live AWS servers on 1-2 December 2026. Logs are in `docs/test-evidence/infra/`; screenshots of the Nagios Services page are in `docs/test-evidence/infra/screenshots/`. Nagios time stamps are in IST (the servers' time zone); the WSL shell used UTC.

| Test | What was done | Result | Evidence |
|---|---|---|---|
| Terraform provision | `terraform plan`, then `apply` | 14 resources created in about 20 s; both servers reachable by SSH | `terraform-state.log` (state list, clean plan) |
| Ansible idempotency | full playbook run twice, then once more at the end | second and final runs: `changed=0`, `failed=0` on both servers | `ansible-final-idempotency.log`, `app-deploy-run4-idempotency.log`, `nagios-role-run*.log`, `nrpe-role-run*.log` |
| Deployment | app role on a fresh server | stack healthy in about 5 minutes; smoke test passed on the server | `app-deploy-run2.log` |
| Redeployment | changed `llm_max_new_tokens` 200 → 150 → 200 | `.env` rewritten, api container recreated each time, `printenv` showed 150 inside the container, `/health` 200 afterwards; second run `changed=0` | `test5-redeployment.log`, `test5b-redeploy-back.log`, `test5c-final-value.log` |
| Container failure | `docker stop` on the api container | Docker Containers, App Health Endpoint and AI Answer Check went CRITICAL (SOFT, then HARD); the host stayed UP; after `docker start`, `/health` was back in about 50 s and all services returned to OK | `test1-container-failure.log`, `screenshots/test1-container-failure.png` |
| Slow AI answers | one request already in progress, then the plugin | WARNING at 29.4 s (warning at 25 s) | `test2-slow-and-busy.log` |
| Busy app (queue full) | three requests in flight, then the plugin | instant HTTP 503, reported as WARNING "busy, not broken" | `test2-slow-and-busy.log` |
| Invalid AI answer | deleted the document the app answers from | `/health` stayed 200 and all stock checks stayed OK; only AI Answer Check went CRITICAL ("refused to answer"); re-uploading `sample.pdf` restored OK | `test3-invalid-answer.log`, `screenshots/test3-invalid-answer.png` |
| CPU exhaustion | 8 busy-loop processes on the 2-vCPU app server | CPU Load CRITICAL (load 6.95, then 8.90); AI Answer Check slowed from about 15 s to about 50 s and went CRITICAL; memory, disk and Docker stayed OK; after the burners stopped, the AI check returned to OK | `test4-cpu-exhaustion.log`, `screenshots/test4-cpu.png` |
| Disk exhaustion | 10 GB then 12.5 GB temporary file on the app server (84% then 92% used) | Root Disk WARNING at 16% free, CRITICAL at 8% free (SOFT, then HARD); all other checks and `/health` stayed OK; after deleting the file the disk returned to 49% and Root Disk to OK | `test6-disk-exhaustion.log`, `screenshots/test6-disk.png` |
| Plugin unit tests | six runs of `check_rag_ask.py` | exit codes 0, 1, 2, 2, 2, 3 as designed | `plugin-tests.log` |

### Measured baseline on EC2

| Measure | Value |
|---|---|
| `/ask` generation time (1.5B float32, 2 vCPU) | 14.4 to 17.2 s, against 7 to 8 s on the development PC |
| Retrieval | about 30 ms |
| App container memory | about 6.0 GiB; the 4 GiB swap file holds about 2 GiB |
| Stack start-up after a stop/start | `/health` healthy in about 50 s |

### Known limitations and trade-offs

- The app has no authentication; the security groups are its only protection.
- Terraform ran with an administrator IAM user. The allowed instance types are enforced by a variable validation in `variables.tf`, not by an IAM policy.
- SSH host-key checking is disabled in `ansible.cfg` because a destroy/recreate gives new host keys. The SSH key has no passphrase.
- Public IPs change when instances are stopped and started; `terraform apply -refresh-only` and `gen_inventory.sh` bring the state and inventory up to date.
- Nagios notifications are off (no mail server); the web UI is the alert channel.
- The Nagios forced-check view did not catch the slow-answer WARNING in test 2 (the request had finished); the plugin runs themselves show it.
- Docker publishes port 8000 directly, bypassing the host firewall.
- The Nagios web password and database password are in an encrypted Ansible Vault; the vault password file is not in git.


## Architecture diagram

```mermaid
flowchart LR
    user["Operator (my IP /32)"]

    subgraph aws["AWS ap-southeast-2, default VPC"]
        subgraph mon["rag-devops-monitor (t3.small)"]
            nagios["Nagios Core 4.4.6 + Apache"]
            plug["check_rag_ask.py, check_http, check_ping, check_nrpe"]
        end
        subgraph app["rag-devops-app (m7i-flex.large)"]
            nrpe["NRPE agent :5666"]
            subgraph dock["Docker Compose"]
                api["api (FastAPI + Qwen 1.5B) :8000"]
                pg[("postgres")]
                qd[("qdrant")]
            end
        end
    end

    user -- "SSH 22 / Ansible" --> mon
    user -- "HTTP 80 (login)" --> nagios
    user -- "SSH 22 / Ansible" --> app
    user -- "HTTP 8000" --> api
    nagios --> plug
    plug -- "NRPE 5666: load, memory, disk, procs, docker" --> nrpe
    plug -- "HTTP 8000: /health and /ask" --> api
    plug -- "ICMP ping" --> app
    api --> pg
    api --> qd
```

Terraform creates the two servers and the security groups; Ansible installs Docker, deploys the stack, and configures NRPE and Nagios. Monitor-to-app traffic uses private IPs and is allowed by security-group references, not IP ranges.
