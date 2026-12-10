# L4DX FDE — Student Authentication App
## EC2 Application + GitHub Actions CI/CD Runbook

**Version:** 1.2  
**Date:** 10 December 2026  
**Target:** Ubuntu EC2, Apache frontend, Python Flask/Gunicorn API, DynamoDB Local  
**Deployment model:** Working application on EC2 → GitHub push → GitHub Actions self-hosted runner on the same EC2 → local deployment

This runbook preserves the application deployment and verification steps that have already been tested. From Step 14 onward, it configures only a GitHub Actions CI/CD pipeline that deploys the application back to this same Ubuntu EC2 server. There is no Kubernetes, Docker, or separate deployment server in this lab.

**Where to run commands:** Run the shell commands in this document from the Ubuntu EC2 terminal, unless a step explicitly says to use the GitHub website. The application is already running on this server, so do not repeat the installation steps you have completed successfully.

## Central variables

Run this block on the **Ubuntu EC2 server as `ubuntu`**. Set the GitHub repository URL once. The CI/CD steps below reuse these values.

```bash
# ===== EDIT ONLY THIS VARIABLES BLOCK =====
export EC2_HOST="13.234.227.199"
export PROJECT_DIR="$HOME/student-auth-app"
export DEPLOY_USER="ubuntu"
export DEPLOY_BRANCH="main"
export GITHUB_REPO_URL="https://github.com/REPLACE_ORG/REPLACE_REPO.git"
export APP_BACKEND_DIR="/opt/student-auth-app/backend"
export APP_FRONTEND_DIR="/var/www/student-auth"
export RUNNER_DIR="$HOME/actions-runner"
# ===== END VARIABLES BLOCK =====
```

Replace only the GitHub repository URL in this block. The workflow is configured for the `main` branch. If you use another branch, update `DEPLOY_BRANCH` here and the workflow trigger in Step 17.

**Important security note:** this lab uses HTTP and DynamoDB Local. It is suitable for controlled training, not production authentication. Do not use real passwords. Do not expose ports 5000 or 8000 publicly. Do not put `.env`, SSH private keys, virtual environments or database files in Git.

---

# PART A — INITIAL APPLICATION DEPLOYMENT ON EC2

> If your EC2 server already has the working application, do not rerun the database installation, seed or service-creation steps. Verify it and continue to Part B. The commands in this part are for a fresh Ubuntu EC2 instance.



# PART B — GITHUB ACTIONS CI/CD: DEPLOY TO THIS EC2 SERVER

## CI/CD design for this lab

The GitHub Actions runner will be installed on the same EC2 instance that hosts the application. This is a **self-hosted runner**.

```text
Developer
   |
   | git push to main
   v
GitHub repository
   |
   | push event
   v
GitHub Actions workflow
   |
   | runs on the self-hosted runner
   v
Ubuntu EC2 (same server)
   |
   | validate source, copy files, restart API
   v
Apache frontend + Flask/Gunicorn API + DynamoDB Local
```

This is a good classroom demonstration because it avoids a second SSH connection from GitHub-hosted infrastructure into your EC2 instance. The runner connects outbound to GitHub over HTTPS and executes the deployment locally.

**Important lab security note:** A self-hosted runner can execute commands on the EC2 server. Use it only with a repository and branch controlled by trusted contributors. Do not run untrusted pull-request workflows on this runner. For production, use an isolated runner or a separate deployment environment.

## 14. Prepare the application source repository on EC2

Run as `ubuntu` on the EC2 server:

```bash
mkdir -p "$PROJECT_DIR/frontend" "$PROJECT_DIR/backend" "$PROJECT_DIR/.github/workflows"

# Copy the currently working frontend from Apache's document root
rsync -av --delete "$APP_FRONTEND_DIR/" "$PROJECT_DIR/frontend/"

# Copy backend source, but never copy server-specific runtime files
rsync -av \\
  --exclude='.env' \\
  --exclude='.venv/' \\
  --exclude='__pycache__/' \\
  --exclude='*.pyc' \\
  "$APP_BACKEND_DIR/" "$PROJECT_DIR/backend/"
```

**What this does:** It creates a Git working directory and copies the working application source into it. The backend `.env` file and Python virtual environment remain only in their existing runtime location under `/opt/student-auth-app/backend`.

Create `.gitignore`:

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

Check the source layout and ensure secrets are not copied:

```bash
cd "$PROJECT_DIR"
find frontend backend -maxdepth 2 -type f | sort
find . -name '.env' -o -name '*.pem' -o -name '.venv'
git status --short 2>/dev/null || true
```

Expected source files include `frontend/index.html`, `frontend/welcome.html`, `frontend/app.js`, `frontend/style.css`, `backend/app.py`, `backend/database.py`, and `backend/requirements.txt`.

## 15. Initialize Git and push the application to GitHub

If this directory is not already a Git repository, initialize it:

```bash
cd "$PROJECT_DIR"
if [ ! -d .git ]; then
  git init -b "$DEPLOY_BRANCH"
fi
```

Add the GitHub remote if it is not already configured:

```bash
if ! git remote get-url origin >/dev/null 2>&1; then
  git remote add origin "$GITHUB_REPO_URL"
else
  git remote set-url origin "$GITHUB_REPO_URL"
fi
```

Commit and push the application source:

```bash
cd "$PROJECT_DIR"
git add .gitignore frontend backend
git commit -m "Add Student Authentication application" || echo "No new changes to commit"
git push -u origin "$DEPLOY_BRANCH"
```

**Authentication:** GitHub must accept the push from this EC2 server. Use your approved GitHub authentication method (for example, a GitHub CLI login or a repository-scoped SSH deploy key). Do not put a personal access token directly in the remote URL or commit it to the repository.

If the remote repository already contains commits that are not present locally, stop and reconcile the Git history before pushing; do not force-push over existing work.

## 16. Create a self-hosted GitHub Actions runner on EC2

In your GitHub repository, open:

**Settings → Actions → Runners → New self-hosted runner**

Choose:
- Operating system: **Linux**
- Architecture: the architecture of this EC2 instance (normally **x64** for standard Intel/AMD Ubuntu instances)
- Add a custom label: **student-auth-ec2**

GitHub displays commands containing a runner download version and a temporary registration token. On the EC2 terminal, execute the commands shown by GitHub, using the runner directory from the variables block:

```bash
mkdir -p "$RUNNER_DIR"
cd "$RUNNER_DIR"
```

Then copy the **Download**, **Configure**, and **Start** commands displayed by GitHub into this terminal. Use the following configuration choices when prompted:

- Runner group: `Default`
- Runner name: `student-auth-ec2`
- Labels: include `student-auth-ec2`
- Work folder: accept `_work`

Do not reuse or publish the temporary registration token. It expires; always use the current token displayed by GitHub.

After the runner has been configured and tested interactively, install it as a service so it starts automatically after an EC2 reboot:

```bash
cd "$RUNNER_DIR"
sudo ./svc.sh install "$DEPLOY_USER"
sudo ./svc.sh start
sudo ./svc.sh status
```

**What this does:** It runs the GitHub Actions runner as the existing `ubuntu` account. No separate `deploy` user, deployment SSH key, or inbound SSH from GitHub Actions is required.

Check the GitHub repository's **Settings → Actions → Runners** page. The runner should show as **Idle** when it is online and waiting for a workflow.

## 17. Create the EC2 deployment script

The GitHub runner runs as `ubuntu`. The deployment script needs elevated permissions to write into Apache's document root and restart the systemd API service. We will allow `ubuntu` to run only this root-owned script without a password.

Create the script on EC2:

```bash
sudo tee /usr/local/sbin/deploy-student-auth > /dev/null <<'SCRIPT'
#!/usr/bin/env bash
set -Eeuo pipefail

SOURCE_DIR="${GITHUB_WORKSPACE:-}"
RUNNER_WORK_ROOT="/home/ubuntu/actions-runner/_work/"
FRONTEND_SOURCE="${SOURCE_DIR}/frontend/"
BACKEND_SOURCE="${SOURCE_DIR}/backend/"
FRONTEND_TARGET="/var/www/student-auth/"
BACKEND_TARGET="/opt/student-auth-app/backend/"
VENV="${BACKEND_TARGET}.venv"

# Accept only a workspace created under this EC2 runner's _work directory.
case "$SOURCE_DIR" in
  "${RUNNER_WORK_ROOT}"*) ;;
  *) echo "ERROR: GITHUB_WORKSPACE is missing or outside the runner work directory"; exit 1 ;;
esac

echo "[1/6] Checking application source and existing runtime configuration"
test -f "${FRONTEND_SOURCE}index.html"
test -f "${FRONTEND_SOURCE}welcome.html"
test -f "${BACKEND_SOURCE}app.py"
test -f "${BACKEND_SOURCE}database.py"
test -f "${BACKEND_SOURCE}requirements.txt"
test -f "${BACKEND_TARGET}.env"
test -x "${VENV}/bin/pip"

echo "[2/6] Deploying frontend files"
rsync -a --delete "${FRONTEND_SOURCE}" "${FRONTEND_TARGET}"
chown -R root:www-data /var/www/student-auth
find /var/www/student-auth -type d -exec chmod 755 {} \;
find /var/www/student-auth -type f -exec chmod 644 {} \;

echo "[3/6] Deploying backend source while preserving .env and .venv"
rsync -a --delete \\
  --exclude='.env' \\
  --exclude='.venv/' \\
  --exclude='__pycache__/' \\
  --exclude='*.pyc' \\
  "${BACKEND_SOURCE}" "${BACKEND_TARGET}"
chown -R ubuntu:ubuntu /opt/student-auth-app/backend

echo "[4/6] Installing backend dependencies into the existing virtual environment"
runuser -u ubuntu -- "${VENV}/bin/pip" install --disable-pip-version-check -r "${BACKEND_TARGET}requirements.txt"

echo "[5/6] Restarting the Flask/Gunicorn API service"
systemctl restart student-auth-api
systemctl is-active --quiet student-auth-api

echo "[6/6] Verifying the API through Apache"
HEALTH_OK="false"
for attempt in $(seq 1 15); do
  if curl --fail --silent http://127.0.0.1/api/health >/tmp/student-auth-health.json; then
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
```

Check the script syntax:

```bash
sudo bash -n /usr/local/sbin/deploy-student-auth
```

**What this script does:** It deploys the checked-out frontend and backend source, preserves the existing `.env`, `.venv`, DynamoDB Local installation and database data, installs Python dependencies, restarts only `student-auth-api`, and checks `/api/health`.

## 18. Allow the Ubuntu runner account to execute the deployment script

Run on EC2:

```bash
echo 'ubuntu ALL=(root) NOPASSWD: /usr/local/sbin/deploy-student-auth' \\
  | sudo tee /etc/sudoers.d/deploy-student-auth

sudo chmod 440 /etc/sudoers.d/deploy-student-auth
sudo visudo -cf /etc/sudoers.d/deploy-student-auth
```

Expected output includes:

```text
parsed OK
```

This grants the `ubuntu` account passwordless sudo only for this root-owned deployment script, not unrestricted sudo through the workflow.

## 19. Create the GitHub Actions workflow

Create the workflow file in the repository:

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
    name: Validate and deploy on EC2
    runs-on: [self-hosted, linux, x64, student-auth-ec2]
    timeout-minutes: 20

    steps:
      - name: Checkout source
        uses: actions/checkout@v4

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
        run: |
          python3 -m compileall -q backend

      - name: Deploy application to this EC2 server
        env:
          GITHUB_WORKSPACE: ${{ github.workspace }}
        run: |
          sudo --preserve-env=GITHUB_WORKSPACE /usr/local/sbin/deploy-student-auth

      - name: Verify deployed API
        run: |
          curl --fail --silent --show-error http://127.0.0.1/api/health
YAML
```

If you selected a branch other than `main`, update the `branches` entry to match `DEPLOY_BRANCH` from the variables block.

**Pipeline stages:**

| Stage | What happens |
|---|---|
| Trigger | A push to the configured GitHub branch starts the workflow. |
| Checkout | GitHub Actions checks out the pushed commit on the EC2 self-hosted runner. |
| CI validation | Required files and Python syntax are checked. A failure stops the pipeline before deployment. |
| Deployment | The workflow invokes the local deployment script on EC2. |
| Restart | The script updates frontend/backend files and restarts the Flask/Gunicorn API. |
| Verification | The workflow checks the API health endpoint and reports success or failure. |

No GitHub repository secrets for EC2 SSH access are needed because the runner and target server are the same machine.

## 20. Commit the workflow and trigger the first pipeline

Run on EC2:

```bash
cd "$PROJECT_DIR"
git add .github/workflows/deploy.yml .gitignore
git commit -m "Add GitHub Actions CI/CD deployment workflow"
git push origin "$DEPLOY_BRANCH"
```

Open GitHub → **Actions**. The workflow should be picked up by the online self-hosted runner.

If the workflow does not start, check that:
- The runner is online and shows Idle before the push.
- The workflow file is on the configured branch.
- The `runs-on` labels match the labels assigned to the runner.

## 21. Demonstrate CI/CD with a frontend change

Make a small visible change to the login page. For example, add a short paragraph below the heading in `frontend/index.html`, then commit and push:

```bash
cd "$PROJECT_DIR"
# Edit frontend/index.html and save the change.
git add frontend/index.html
git commit -m "Update login page for CI/CD demonstration"
git push origin "$DEPLOY_BRANCH"
```

Watch the GitHub Actions run. When it succeeds, refresh the application in the browser and show the updated page. This demonstrates continuous integration validation followed by automated deployment to EC2.

## 22. Demonstrate CI/CD with a backend change

Make a harmless comment-only change in `backend/app.py`, then:

```bash
cd "$PROJECT_DIR"
git add backend/app.py
git commit -m "Test backend CI/CD deployment"
git push origin "$DEPLOY_BRANCH"
```

Confirm in GitHub Actions that validation, deployment and the API health check all pass. The backend service should have restarted automatically.

## 23. Troubleshooting and operational checks

Run these on EC2:

```bash
# Runner service status
cd "$RUNNER_DIR"
sudo ./svc.sh status

# Runner service logs (service name is generated by GitHub's runner setup)
sudo journalctl -u 'actions.runner*' -n 100 --no-pager

# Application services
sudo systemctl status apache2 --no-pager
sudo systemctl status student-auth-api --no-pager
sudo systemctl status dynamodb-local --no-pager

# API logs
sudo journalctl -u student-auth-api -n 100 --no-pager

# Health check
curl --fail --silent --show-error http://127.0.0.1/api/health
```

| Symptom | Likely cause | Check |
|---|---|---|
| Workflow remains queued | Self-hosted runner offline or labels do not match | Repository Settings → Actions → Runners |
| Workflow cannot find runner | `runs-on` labels differ from runner labels | Compare workflow labels with GitHub runner settings |
| `sudo` asks for password | Sudoers rule missing or invalid | `sudo visudo -cf /etc/sudoers.d/deploy-student-auth` |
| Required file missing | Repository folder layout differs from workflow | Check `frontend/` and `backend/` in GitHub |
| `.env` or `.venv` missing | Existing runtime configuration was moved or deleted | Check `/opt/student-auth-app/backend/` |
| API restart fails | Python dependency or application error | `sudo journalctl -u student-auth-api -n 100 --no-pager` |
| Health check fails | API did not start or cannot reach DynamoDB Local | Check API and DynamoDB Local service logs |

## 24. What this CI/CD pipeline does and does not do

It does:
- Trigger automatically when code is pushed to the configured branch.
- Validate the application file structure and Python syntax.
- Deploy frontend and backend source to the existing EC2 application directories.
- Preserve `.env`, `.venv`, DynamoDB Local binaries and database data.
- Restart the Flask/Gunicorn API and verify its health endpoint.

It does not:
- Create or replace the EC2 instance.
- Install Apache or DynamoDB Local on each push.
- Recreate or reseed the DynamoDB table.
- Deploy to Docker or Kubernetes.
- Provide zero-downtime deployment or automatic rollback.

**Final demonstration outcome:** A developer changes application code, commits it and pushes to GitHub. GitHub Actions validates the commit and deploys it automatically to the same Ubuntu EC2 server. The audience sees the workflow run in GitHub Actions and the updated application served from EC2.

## Final CI/CD checklist

- [ ] Application is working on EC2 before CI/CD setup.
- [ ] Source is committed to the configured GitHub branch.
- [ ] `.gitignore` excludes `.env`, `.venv`, keys and database data.
- [ ] Self-hosted runner is online on the target EC2 instance.
- [ ] Runner service starts automatically after reboot.
- [ ] Root-owned deployment script passes its syntax check.
- [ ] `ubuntu` can invoke only the approved deployment script through passwordless sudo.
- [ ] GitHub Actions workflow is committed under `.github/workflows/deploy.yml`.
- [ ] A push triggers the workflow.
- [ ] Frontend change appears on the EC2-hosted website.
- [ ] Backend change triggers API restart.
- [ ] API health check passes.
- [ ] `.env`, `.venv` and DynamoDB Local data remain intact.
