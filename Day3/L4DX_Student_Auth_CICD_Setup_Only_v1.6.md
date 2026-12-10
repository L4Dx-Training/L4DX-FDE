# L4DX FDE — Student Authentication App
## GitHub Actions CI/CD Setup — GitHub-Hosted Runner to EC2

**Version:** 1.6  
**Scope:** CI/CD setup only  
**Target:** Existing Ubuntu EC2 application (Apache + Flask/Gunicorn + DynamoDB Local)  
**Runner:** GitHub-hosted `ubuntu-latest`  
**Deployment:** GitHub Actions → SSH → existing EC2 server

---

## 1. Purpose and existing prerequisites

This document covers only the CI/CD pipeline. It does not reinstall or redeploy the application from scratch.

Before starting, confirm:

- The Student Authentication application is already working on EC2.
- The source repository contains `frontend/` and `backend/` directories.
- The GitHub repository exists.
- You can run commands on EC2 as `ubuntu`.
- The existing application paths are:
  - Frontend: `/var/www/student-auth`
  - Backend: `/opt/student-auth-app/backend`
  - Backend virtual environment: `/opt/student-auth-app/backend/.venv`
  - Backend environment file: `/opt/student-auth-app/backend/.env`
- The API systemd service is `student-auth-api`.
- The health endpoint works locally:

```bash
curl http://127.0.0.1/api/health
```

Expected response:

```json
{"service":"auth-api","status":"ok"}
```

**Important:** This pipeline updates application source only. It must not overwrite `.env`, `.venv`, DynamoDB Local data, Apache configuration, or systemd service definitions.

## 2. Central variables

Run this block on the **Ubuntu EC2 server as `ubuntu`**. Edit the values here before continuing.

```bash
# ===== EDIT ONLY THIS VARIABLES BLOCK =====
export EC2_HOST="13.234.227.199"
export DEPLOY_BRANCH="main"
export GITHUB_REPO_URL="https://github.com/REPLACE_ORG/REPLACE_REPO.git"

export PROJECT_DIR="$HOME/student-auth-app"
export STAGING_DIR="$HOME/student-auth-staging"
export DEPLOY_KEY_PATH="$HOME/.ssh/github-actions-student-auth"

export APP_FRONTEND_DIR="/var/www/student-auth"
export APP_BACKEND_DIR="/opt/student-auth-app/backend"
# ===== END VARIABLES BLOCK =====
```

The workflow below uses the `main` branch. If your deployment branch differs, change `DEPLOY_BRANCH` and the `branches` value in the workflow.

## 3. Confirm the Git repository contains the application

Run on EC2 as `ubuntu`:

```bash
cd "$PROJECT_DIR"

git status
git remote -v
find frontend backend -maxdepth 2 -type f | sort
```

The repository should contain at least:

```text
student-auth-app/
├── frontend/
│   ├── index.html
│   ├── welcome.html
│   ├── auth-failed.html
│   ├── app.js
│   └── style.css
├── backend/
│   ├── app.py
│   ├── database.py
│   └── requirements.txt
└── .gitignore
```

If the repository has not yet been initialized or connected to GitHub, do that before proceeding. Do not overwrite or force-push an existing remote history.

Ensure `.gitignore` excludes runtime and secret files:

```bash
cat > "$PROJECT_DIR/.gitignore" <<'EOF'
.env
.env.*
!.env.example
.venv/
venv/
__pycache__/
*.py[cod]
.pytest_cache/
*.pem
*.key
dynamodb/data/
*.db
*.sqlite3
.DS_Store
.vscode/
.idea/
EOF
```

Check that secrets and runtime files are not tracked:

```bash
cd "$PROJECT_DIR"
git status --short
git ls-files | grep -E '(^|/)(\.env|\.venv)(/|$)|\.pem$|dynamodb/data' || true
```

If `.env`, private keys, or database data were previously committed, remove them from Git history as appropriate and rotate exposed secrets. Adding them to `.gitignore` does not remove already-tracked files.

## 4. Configure EC2 SSH access for GitHub-hosted runners

A GitHub-hosted runner is a temporary machine with changing public IP addresses. It must connect to EC2 over SSH for this pipeline.

For this controlled classroom demonstration, add this temporary inbound rule to the EC2 security group:

| Type | Protocol | Port | Source |
|---|---|---:|---|
| SSH | TCP | 22 | `0.0.0.0/0` — temporary lab rule only |

Keep your normal SSH rule restricted to your own public IP and keep TCP 80 available to the intended demo audience. Do not expose ports 5000 or 8000.

**Security warning:** The broad SSH rule exposes port 22 to connection attempts from the internet. Key authentication is still required, but this is a temporary classroom compromise. Remove the broad rule immediately after the demonstration. For production, use a controlled deployment network design rather than leaving SSH open to the world.

Confirm SSH is running on EC2:

```bash
sudo systemctl status ssh --no-pager
sudo ss -lntp | grep ':22'
```

## 5. Create an SSH key for GitHub Actions

Run on EC2 as `ubuntu`:

```bash
mkdir -p "$HOME/.ssh"
chmod 700 "$HOME/.ssh"

ssh-keygen -t ed25519 \
  -C "github-actions-student-auth" \
  -f "$DEPLOY_KEY_PATH" \
  -N ""
```

Add the public key to the existing Ubuntu account:

```bash
cat "$DEPLOY_KEY_PATH.pub" >> "$HOME/.ssh/authorized_keys"
chmod 600 "$HOME/.ssh/authorized_keys"
```

Display the private key:

```bash
cat "$DEPLOY_KEY_PATH"
```

Copy the complete private key, including the `BEGIN` and `END` lines. Do not paste it into chat, commit it, or place it in the repository.

After adding the private key to GitHub Secrets in Step 6, remove the private-key file from EC2:

```bash
rm -f "$DEPLOY_KEY_PATH"
```

The public key remains in `/home/ubuntu/.ssh/authorized_keys`. The private key is stored as an encrypted GitHub Actions secret.

## 6. Create GitHub repository secrets

In the GitHub repository, open:

**Settings → Secrets and variables → Actions → New repository secret**

Create these three repository secrets:

| Secret name | Value |
|---|---|
| `EC2_HOST` | EC2 public IPv4 address or public DNS name |
| `EC2_SSH_PRIVATE_KEY` | Complete private key copied in Step 5 |
| `EC2_SSH_HOST_FINGERPRINT` | Verified SHA256 fingerprint of the EC2 SSH Ed25519 host key |

### Get the EC2 SSH host-key fingerprint (no known_hosts file copying)

Run this on the **EC2 server**:

```bash
sudo ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub -E sha256
```

The output will look similar to this (your fingerprint will be different):

```text
256 SHA256:xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx root@ip-... (ED25519)
```

The command output contains several fields. Copy **only the fingerprint field beginning with `SHA256:`**. Do not copy the leading `256`, the hostname, or `(ED25519)`. In GitHub, create the repository secret:

- Name: `EC2_SSH_HOST_FINGERPRINT`
- Value: the exact `SHA256:...` fingerprint printed by EC2

This fingerprint is not a private key. It is a public identity check for your EC2 SSH server. Do not copy a `known_hosts` file and do not create an `EC2_SSH_KNOWN_HOSTS` secret. The workflow retrieves the Ed25519 host key with `ssh-keyscan`, calculates its SHA256 fingerprint, and compares it with this GitHub secret before using SSH. The comparison is exact, including the `SHA256:` prefix.

If the command reports that the Ed25519 host-key file does not exist, check the available host keys:

```bash
sudo ls -l /etc/ssh/ssh_host_*_key.pub
```

On a standard Ubuntu EC2 image, the Ed25519 host key should be present. Do not regenerate host keys just to complete this step unless you intentionally want to change the server's SSH identity.

## 7. Create the staging directories on EC2

Run on EC2 as `ubuntu`:

```bash
mkdir -p "$STAGING_DIR/frontend" "$STAGING_DIR/backend"
chmod 750 "$STAGING_DIR"
```

GitHub Actions will upload the new source into these staging folders before deployment.

## 8. Create the EC2 deployment script

The workflow will upload source to the staging directory. This script copies the staged source into the live frontend/backend locations, preserves server-specific files, restarts the API and checks application health.

Run on EC2:

```bash
sudo tee /usr/local/sbin/deploy-student-auth > /dev/null <<'SCRIPT'
#!/usr/bin/env bash
set -Eeuo pipefail

STAGING="/home/ubuntu/student-auth-staging"
FRONTEND_SOURCE="${STAGING}/frontend/"
BACKEND_SOURCE="${STAGING}/backend/"
FRONTEND_TARGET="/var/www/student-auth/"
BACKEND_TARGET="/opt/student-auth-app/backend/"
VENV="${BACKEND_TARGET}.venv"

echo "[1/6] Checking staged source and existing runtime files"
test -f "${FRONTEND_SOURCE}index.html"
test -f "${FRONTEND_SOURCE}welcome.html"
test -f "${BACKEND_SOURCE}app.py"
test -f "${BACKEND_SOURCE}database.py"
test -f "${BACKEND_SOURCE}requirements.txt"
test -f "${BACKEND_TARGET}.env"
test -x "${VENV}/bin/pip"

echo "[2/6] Deploying frontend"
rsync -a --delete "${FRONTEND_SOURCE}" "${FRONTEND_TARGET}"
chown -R root:www-data "${FRONTEND_TARGET}"
find "${FRONTEND_TARGET}" -type d -exec chmod 755 {} \;
find "${FRONTEND_TARGET}" -type f -exec chmod 644 {} \;

echo "[3/6] Deploying backend source while preserving .env and .venv"
rsync -a --delete \
  --exclude='.env' \
  --exclude='.venv/' \
  --exclude='__pycache__/' \
  --exclude='*.pyc' \
  "${BACKEND_SOURCE}" "${BACKEND_TARGET}"
chown -R ubuntu:ubuntu "${BACKEND_TARGET}"

echo "[4/6] Installing backend dependencies"
runuser -u ubuntu -- "${VENV}/bin/pip" install \
  --disable-pip-version-check \
  -r "${BACKEND_TARGET}requirements.txt"

echo "[5/6] Restarting student-auth-api"
systemctl restart student-auth-api
systemctl is-active --quiet student-auth-api

echo "[6/6] Checking API health through Apache"
HEALTH_OK="false"
for attempt in $(seq 1 15); do
  if curl --fail --silent \
      http://127.0.0.1/api/health >/tmp/student-auth-health.json; then
    HEALTH_OK="true"
    break
  fi
  sleep 2
done

if [[ "$HEALTH_OK" != "true" ]]; then
  echo "ERROR: API health check failed"
  systemctl --no-pager --full status student-auth-api || true
  journalctl -u student-auth-api -n 80 --no-pager || true
  exit 1
fi

cat /tmp/student-auth-health.json
echo "Deployment completed successfully."
SCRIPT

sudo chown root:root /usr/local/sbin/deploy-student-auth
sudo chmod 750 /usr/local/sbin/deploy-student-auth
sudo bash -n /usr/local/sbin/deploy-student-auth
```

**What the script does:**

1. Checks that the staged source and existing `.env` and `.venv` are present.
2. Updates the Apache frontend document root.
3. Updates backend source while excluding `.env` and `.venv`.
4. Installs backend dependencies into the existing virtual environment.
5. Restarts only `student-auth-api`.
6. Verifies `/api/health`.

It does not reinstall Apache, recreate DynamoDB Local, delete database data, or run `init-db.py`.

## 9. Allow Ubuntu to run the deployment script without an interactive password

First check whether Ubuntu already has passwordless sudo:

```bash
sudo -n true && echo "Passwordless sudo is already available"
```

If this succeeds, no additional sudoers file is required.

If it fails, add a command-specific rule:

```bash
echo 'ubuntu ALL=(root) NOPASSWD: /usr/local/sbin/deploy-student-auth' \
  | sudo tee /etc/sudoers.d/deploy-student-auth

sudo chmod 440 /etc/sudoers.d/deploy-student-auth
sudo visudo -cf /etc/sudoers.d/deploy-student-auth
```

Expected output includes:

```text
parsed OK
```

Test the invocation:

```bash
sudo -n /usr/local/sbin/deploy-student-auth
```

It may report missing staged files at this point. That is expected because GitHub Actions has not uploaded the files yet. The important check is that sudo does not request a password.

## 10. Create the GitHub Actions workflow

Run on EC2 as `ubuntu`:

```bash
cd "$PROJECT_DIR"
mkdir -p .github/workflows

cat > .github/workflows/deploy.yml <<'YAML'
name: Student Authentication - CI and EC2 Deployment

on:
  push:
    branches:
      - main

permissions:
  contents: read

concurrency:
  group: student-auth-ec2-deployment
  cancel-in-progress: false

jobs:
  validate-and-deploy:
    name: Validate and deploy to EC2
    runs-on: ubuntu-latest
    timeout-minutes: 20

    steps:
      - name: Checkout source
        uses: actions/checkout@v4

      - name: Set up Python
        uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      - name: Validate required application files
        run: |
          test -f frontend/index.html
          test -f frontend/welcome.html
          test -f frontend/auth-failed.html
          test -f frontend/app.js
          test -f frontend/style.css
          test -f backend/app.py
          test -f backend/database.py
          test -f backend/requirements.txt

      - name: Validate Python syntax
        run: python -m compileall -q backend

      - name: Install backend dependencies for CI validation
        run: |
          python -m pip install --upgrade pip
          python -m pip install -r backend/requirements.txt

      - name: Configure SSH and verify the EC2 host fingerprint
        env:
          EC2_HOST: ${{ secrets.EC2_HOST }}
          EC2_SSH_PRIVATE_KEY: ${{ secrets.EC2_SSH_PRIVATE_KEY }}
          EC2_SSH_HOST_FINGERPRINT: ${{ secrets.EC2_SSH_HOST_FINGERPRINT }}
        run: |
          set -euo pipefail
          install -m 700 -d ~/.ssh
          printf '%s\n' "$EC2_SSH_PRIVATE_KEY" > ~/.ssh/student-auth-deploy
          chmod 600 ~/.ssh/student-auth-deploy

          # Retrieve the EC2 Ed25519 public host key, then verify its fingerprint.
          ssh-keyscan -T 10 -t ed25519 "$EC2_HOST" > ~/.ssh/known_hosts 2>/dev/null
          test -s ~/.ssh/known_hosts
          chmod 600 ~/.ssh/known_hosts

          ACTUAL_FINGERPRINT="$(ssh-keygen -lf ~/.ssh/known_hosts -E sha256 | awk 'NR == 1 {print $2}')"
          if [ -z "$ACTUAL_FINGERPRINT" ] || [ "$ACTUAL_FINGERPRINT" != "$EC2_SSH_HOST_FINGERPRINT" ]; then
            echo "ERROR: EC2 SSH host fingerprint verification failed."
            echo "Expected: $EC2_SSH_HOST_FINGERPRINT"
            echo "Received: $ACTUAL_FINGERPRINT"
            exit 1
          fi
          echo "EC2 SSH host fingerprint verified."

      - name: Create remote staging directories
        env:
          EC2_HOST: ${{ secrets.EC2_HOST }}
        run: |
          ssh -i ~/.ssh/student-auth-deploy -o IdentitiesOnly=yes ubuntu@"$EC2_HOST" \
            "mkdir -p /home/ubuntu/student-auth-staging/frontend /home/ubuntu/student-auth-staging/backend"

      - name: Transfer frontend to EC2 staging
        env:
          EC2_HOST: ${{ secrets.EC2_HOST }}
        run: |
          rsync -az --delete \
            -e "ssh -i ~/.ssh/student-auth-deploy -o IdentitiesOnly=yes" \
            frontend/ ubuntu@"$EC2_HOST":/home/ubuntu/student-auth-staging/frontend/

      - name: Transfer backend to EC2 staging
        env:
          EC2_HOST: ${{ secrets.EC2_HOST }}
        run: |
          rsync -az --delete \
            --exclude='.env' \
            --exclude='.venv/' \
            --exclude='__pycache__/' \
            --exclude='*.pyc' \
            -e "ssh -i ~/.ssh/student-auth-deploy -o IdentitiesOnly=yes" \
            backend/ ubuntu@"$EC2_HOST":/home/ubuntu/student-auth-staging/backend/

      - name: Deploy application and verify health
        env:
          EC2_HOST: ${{ secrets.EC2_HOST }}
        run: |
          ssh -i ~/.ssh/student-auth-deploy -o IdentitiesOnly=yes ubuntu@"$EC2_HOST" \
            "sudo -n /usr/local/sbin/deploy-student-auth"
YAML
```

If your branch is not `main`, change the `branches` value to match `DEPLOY_BRANCH`.

### Workflow stages

| Stage | What happens |
|---|---|
| Trigger | A push to the configured branch starts the workflow. |
| Checkout | GitHub-hosted runner checks out the pushed commit. |
| CI validation | Checks required files, Python syntax and dependency installation. |
| Configure SSH | Loads the private key, retrieves the EC2 host key, and verifies its SHA256 fingerprint against GitHub Secrets. |
| Transfer | Copies frontend/backend source to EC2 staging. |
| Deployment | Runs the EC2 deployment script over SSH. |
| Verification | Confirms the API health endpoint responds successfully. |

No GitHub runner software is installed on EC2. The workflow runs on GitHub-hosted `ubuntu-latest`.

## 11. Commit the workflow and trigger the first pipeline

Run on EC2:

```bash
cd "$PROJECT_DIR"
git add .github/workflows/deploy.yml .gitignore
git commit -m "Add GitHub Actions CI/CD deployment workflow"
git push origin "$DEPLOY_BRANCH"
```

Open the GitHub repository → **Actions**. The workflow should start on a GitHub-hosted runner.

If it does not start, check:

- The workflow file is committed under `.github/workflows/deploy.yml`.
- The workflow file is on the configured branch.
- The branch trigger matches `DEPLOY_BRANCH`.
- The repository secrets have been created with the exact names.

## 12. Demonstrate CI/CD with a frontend change

Make a small visible change to `frontend/index.html`, save it, then run:

```bash
cd "$PROJECT_DIR"
git add frontend/index.html
git commit -m "Update login page for CI/CD demonstration"
git push origin "$DEPLOY_BRANCH"
```

Watch the Actions run. After it succeeds, refresh the application in the browser and show the updated page.

## 13. Demonstrate CI/CD with a backend change

Make a harmless comment-only change in `backend/app.py`, then run:

```bash
cd "$PROJECT_DIR"
git add backend/app.py
git commit -m "Test backend CI/CD deployment"
git push origin "$DEPLOY_BRANCH"
```

Confirm in GitHub Actions that validation, transfer, deployment, API restart and health verification all pass.

## 14. Troubleshooting

### SSH host fingerprint verification fails

The workflow stops before deployment if the fingerprint retrieved by `ssh-keyscan` does not exactly match `EC2_SSH_HOST_FINGERPRINT`. This is intentional; do not disable the check or set `StrictHostKeyChecking=no`.

1. Connect to the intended EC2 instance and run:

   ```bash
   sudo ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub -E sha256
   ```

2. In the output, identify the field beginning with `SHA256:`. For example, from an output such as:

   ```text
   256 SHA256:xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx root@ip-... (ED25519)
   ```

   the secret value is only `SHA256:xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx`. Do not include `256`, the hostname, or `(ED25519)`.

3. In GitHub, open **Settings → Secrets and variables → Actions**, edit `EC2_SSH_HOST_FINGERPRINT`, paste the exact `SHA256:...` value, and save. Do not add quotation marks or spaces.

4. Confirm `EC2_HOST` is the public IP address or DNS name of that same EC2 instance, then rerun the failed workflow.

If the fingerprints still differ, check that the public DNS/IP points to the intended EC2 instance and that no other server or load balancer is answering SSH on that address. If the EC2 host key was intentionally changed, retrieve the new fingerprint from the instance and update the secret. Never accept an unverified fingerprint.

| Symptom | Likely cause | Check |
|---|---|---|
| SSH connection timed out | Security group does not allow runner traffic or SSH daemon is unavailable | Check inbound TCP 22 and `sudo systemctl status ssh` |
| Permission denied (publickey) | GitHub private-key secret does not match the public key in Ubuntu `authorized_keys` | Recreate/update the key and secret |
| EC2 SSH host fingerprint verification failed | `EC2_SSH_HOST_FINGERPRINT` does not exactly match the EC2 Ed25519 host-key fingerprint, or `EC2_HOST` points to a different server | Run `sudo ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub -E sha256` on the intended EC2 instance; update the secret with only the `SHA256:...` field |
| Required file missing | Repository structure differs from workflow expectations | Check `frontend/` and `backend/` |
| `sudo` asks for a password | Passwordless command-specific sudo is not configured | Test `sudo -n` and validate the sudoers rule |
| API restart fails | Dependency or application error | `sudo journalctl -u student-auth-api -n 100 --no-pager` |
| Health check fails | API did not start or cannot reach DynamoDB Local | Check API and DynamoDB Local logs |

Useful EC2 checks:

```bash
sudo systemctl status ssh --no-pager
sudo systemctl status apache2 --no-pager
sudo systemctl status student-auth-api --no-pager
sudo systemctl status dynamodb-local --no-pager
sudo journalctl -u student-auth-api -n 100 --no-pager
curl --fail --silent --show-error http://127.0.0.1/api/health
```

## 15. Clean up after the classroom demonstration

Remove the temporary broad SSH ingress rule (`TCP 22` from `0.0.0.0/0`) from the EC2 security group. Retain SSH access only from your administration IP.

The GitHub-hosted runner is temporary and is automatically discarded after the workflow finishes. There is no self-hosted runner service to uninstall.

## Final CI/CD checklist

- [ ] Existing application works before CI/CD setup.
- [ ] GitHub repository contains `frontend/` and `backend/`.
- [ ] `.gitignore` excludes `.env`, `.venv`, private keys and database data.
- [ ] EC2 public SSH host key has been verified.
- [ ] Dedicated private key is stored in `EC2_SSH_PRIVATE_KEY`.
- [ ] Matching public key is in `/home/ubuntu/.ssh/authorized_keys`.
- [ ] GitHub secrets `EC2_HOST`, `EC2_SSH_PRIVATE_KEY`, and `EC2_SSH_HOST_FINGERPRINT` exist.
- [ ] `EC2_SSH_HOST_FINGERPRINT` contains only the exact `SHA256:...` field from the EC2 Ed25519 host-key fingerprint output.
- [ ] Deployment script passes its syntax check.
- [ ] Ubuntu can invoke the deployment script non-interactively.
- [ ] Workflow uses `runs-on: ubuntu-latest`.
- [ ] A push triggers GitHub Actions.
- [ ] Frontend change appears on the EC2-hosted website.
- [ ] Backend change triggers API restart.
- [ ] API health check passes.
- [ ] `.env`, `.venv` and DynamoDB Local data remain intact.
- [ ] Temporary broad SSH security-group rule is removed after the demo.
