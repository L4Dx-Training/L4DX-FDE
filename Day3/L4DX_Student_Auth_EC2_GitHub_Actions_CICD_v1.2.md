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

## A1. EC2 security group and SSH

Before running commands, confirm the EC2 security group allows:
- TCP 22 from your current public IP only.
- TCP 80 from the audience or intended demo clients.
- Do not allow inbound TCP 5000 or 8000.

You are already logged in to the target EC2 instance as `ubuntu`; no additional SSH command is needed for this lab.

# 1. What we are building

A small Student Authentication application with three pages:

1. **Login page** — student enters email and password.
2. **Welcome page** — displays the authenticated student's name and a Logout option.
3. **Authentication Failed page** — shown when credentials are invalid.

There is no student CRUD functionality and no registration page. We seed two demo users into DynamoDB Local.

## Components

| Component | Technology | Responsibility |
|---|---|---|
| Frontend service | Apache HTTP Server + HTML/CSS/JavaScript | Serves browser pages and forwards `/api/*` requests |
| Backend/API service | Python 3 + Flask | Login validation, JWT cookie, session check, logout |
| Database service | DynamoDB Local | Stores demo user records and bcrypt password hashes |

**Important distinction:** Flask is a Python web framework used to expose HTTP API endpoints. Python contains the authentication logic. Apache serves the static frontend and reverse-proxies API requests to Flask. The three components are separate processes/services and can later become separate containers and Kubernetes Deployments/Services.

## Request flow

```text
Student browser
     |
     | GET /
     v
Apache frontend service :80
     |
     | serves HTML/CSS/JS
     |
     | POST /api/login
     v
Apache reverse proxy
     |
     v
Python Flask API :5000
     |
     | boto3 request
     v
DynamoDB Local :8000
```

Successful login sets an HttpOnly JWT cookie. The Welcome page calls `/api/me`; the backend validates the cookie and returns the student name. Logout calls `/api/logout`, which clears the cookie.

---

# 2. EC2 prerequisites

Use an Ubuntu 24.04 LTS EC2 instance. For a classroom lab, a small instance is sufficient.

In the EC2 Security Group, allow:
- TCP 22 from your own public IP (`your current public IP address with /32`)
- TCP 80 from the classroom audience or `0.0.0.0/0` if the demo must be publicly reachable

Do **not** expose ports 5000 or 8000 to the internet. Flask and DynamoDB Local will listen only on `127.0.0.1`.

You are already connected to the EC2 instance. Update packages:

```bash
sudo apt update
sudo apt upgrade -y
```

---

# 3. Install Apache HTTP Server

Ubuntu package name is `apache2` (often called httpd on other Linux distributions).

```bash
sudo apt install -y apache2
sudo systemctl enable --now apache2
sudo systemctl status apache2 --no-pager
```

Enable the proxy modules so Apache can forward API requests to Flask:

```bash
sudo a2enmod proxy
sudo a2enmod proxy_http
sudo a2enmod headers
sudo systemctl restart apache2
```

Test Apache:

```bash
curl -I http://localhost
```

Open `http://the EC2 public IP from the variables block` in a browser. You should see the Apache Ubuntu default page.

---

# 4. Install Python and Java

Python is used by the backend API. Java is required by DynamoDB Local.

```bash
sudo apt install -y python3 python3-venv python3-pip openjdk-17-jre-headless curl unzip
python3 --version
java -version
```

---

# 5. Create the project directories

```bash
sudo mkdir -p /opt/student-auth-app/backend
sudo mkdir -p /opt/student-auth-app/dynamodb/data
sudo mkdir -p /var/www/student-auth
sudo chown -R ubuntu:ubuntu /opt/student-auth-app
```

The project on the EC2 instance will be:

```text
/opt/student-auth-app/
├── backend/
│   ├── app.py
│   ├── database.py
│   ├── requirements.txt
│   └── .env
└── dynamodb/
    ├── DynamoDBLocal.jar
    ├── DynamoDBLocal_lib/
    └── data/

/var/www/student-auth/
├── index.html
├── welcome.html
├── auth-failed.html
└── app.js
```

---

# 6. Install DynamoDB Local

Download the official DynamoDB Local archive and extract it:

```bash
cd /opt/student-auth-app/dynamodb
curl -L https://s3.us-west-2.amazonaws.com/dynamodb-local/dynamodb_local_latest.tar.gz -o dynamodb_local_latest.tar.gz
tar -xzf dynamodb_local_latest.tar.gz
mkdir -p data
```

Create a systemd service so DynamoDB Local starts at boot:

```bash
sudo tee /etc/systemd/system/dynamodb-local.service > /dev/null <<'EOF'
[Unit]
Description=Amazon DynamoDB Local
After=network.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/opt/student-auth-app/dynamodb
ExecStart=/usr/bin/java -Djava.library.path=/opt/student-auth-app/dynamodb/DynamoDBLocal_lib -jar /opt/student-auth-app/dynamodb/DynamoDBLocal.jar -sharedDb -dbPath /opt/student-auth-app/dynamodb/data -port 8000
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now dynamodb-local
sudo systemctl status dynamodb-local --no-pager
```

Check the local endpoint:

```bash
curl -s http://127.0.0.1:8000
```

DynamoDB Local may return an HTTP error for a request without an AWS API operation header; that is acceptable as a basic process/port check. The next step validates it using boto3.

---

# 7. Create the Python backend

Create `requirements.txt`:

```bash
cat > /opt/student-auth-app/backend/requirements.txt <<'EOF'
Flask==3.1.1
boto3==1.38.36
bcrypt==4.3.0
PyJWT==2.10.1
python-dotenv==1.1.0
gunicorn==23.0.0
EOF
```

Create a virtual environment and install dependencies:

```bash
cd /opt/student-auth-app/backend
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

Create `database.py`:

```bash
cat > /opt/student-auth-app/backend/database.py <<'PY'
import os
import boto3
from boto3.dynamodb.conditions import Key

DYNAMODB_ENDPOINT = os.getenv("DYNAMODB_ENDPOINT", "http://127.0.0.1:8000")
AWS_REGION = os.getenv("AWS_REGION", "ap-south-1")

dynamodb = boto3.resource(
    "dynamodb",
    endpoint_url=DYNAMODB_ENDPOINT,
    region_name=AWS_REGION,
    aws_access_key_id="local",
    aws_secret_access_key="local"
)

TABLE_NAME = "Students"

def get_table():
    return dynamodb.Table(TABLE_NAME)

def get_student(email):
    response = get_table().get_item(Key={"email": email.lower().strip()})
    return response.get("Item")
PY
```

Create `app.py`:

```bash
cat > /opt/student-auth-app/backend/app.py <<'PY'
import os
from datetime import datetime, timedelta, timezone
from functools import wraps

import bcrypt
import jwt
from dotenv import load_dotenv
from flask import Flask, jsonify, request, make_response

from database import get_student

load_dotenv()

app = Flask(__name__)
JWT_SECRET = os.environ["JWT_SECRET"]
JWT_ISSUER = "student-auth-demo"
COOKIE_NAME = "student_auth"

def create_token(student):
    now = datetime.now(timezone.utc)
    payload = {
        "sub": student["email"],
        "name": student["name"],
        "iss": JWT_ISSUER,
        "iat": now,
        "exp": now + timedelta(hours=2)
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")

def authenticated(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        token = request.cookies.get(COOKIE_NAME)
        if not token:
            return jsonify({"message": "Authentication required"}), 401
        try:
            payload = jwt.decode(
                token,
                JWT_SECRET,
                algorithms=["HS256"],
                issuer=JWT_ISSUER
            )
        except jwt.InvalidTokenError:
            return jsonify({"message": "Authentication required"}), 401
        request.student = payload
        return fn(*args, **kwargs)
    return wrapper

@app.get("/api/health")
def health():
    return jsonify({"status": "ok", "service": "auth-api"})

@app.post("/api/login")
def login():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email", "")).lower().strip()
    password = str(data.get("password", ""))

    if not email or not password:
        return jsonify({"message": "Email and password are required"}), 400

    student = get_student(email)
    if not student:
        return jsonify({"message": "Invalid email or password"}), 401

    valid = bcrypt.checkpw(
        password.encode("utf-8"),
        student["password_hash"].encode("utf-8")
    )
    if not valid:
        return jsonify({"message": "Invalid email or password"}), 401

    response = make_response(jsonify({"message": "Login successful"}))
    response.set_cookie(
        COOKIE_NAME,
        create_token(student),
        httponly=True,
        secure=os.getenv("COOKIE_SECURE", "false").lower() == "true",
        samesite="Lax",
        max_age=7200,
        path="/"
    )
    return response

@app.get("/api/me")
@authenticated
def me():
    return jsonify({
        "email": request.student["sub"],
        "name": request.student["name"]
    })

@app.post("/api/logout")
def logout():
    response = make_response(jsonify({"message": "Logged out"}))
    response.delete_cookie(COOKIE_NAME, path="/")
    return response

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000)
PY
```

Create the environment file with a unique signing secret:

```bash
JWT_SECRET=$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')
cat > /opt/student-auth-app/backend/.env <<EOF
JWT_SECRET=$JWT_SECRET
DYNAMODB_ENDPOINT=http://127.0.0.1:8000
AWS_REGION=ap-south-1
COOKIE_SECURE=false
EOF
chmod 600 /opt/student-auth-app/backend/.env
```

**Lab note:** `COOKIE_SECURE=false` is required only because this initial demo uses plain HTTP. Set it to `true` after HTTPS is configured. Never use plain HTTP for real passwords.

---

# 8. Create and seed the DynamoDB table

Create `init-db.py`:

```bash
cat > /opt/student-auth-app/backend/init-db.py <<'PY'
import time
import bcrypt
from botocore.exceptions import ClientError
from database import dynamodb, TABLE_NAME, get_table

try:
    dynamodb.create_table(
        TableName=TABLE_NAME,
        KeySchema=[{"AttributeName": "email", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "email", "AttributeType": "S"}],
        BillingMode="PAY_PER_REQUEST"
    )
    print(f"Created table: {TABLE_NAME}")
except ClientError as error:
    if error.response["Error"]["Code"] != "ResourceInUseException":
        raise
    print(f"Table already exists: {TABLE_NAME}")

dynamodb.meta.client.get_waiter("table_exists").wait(TableName=TABLE_NAME)
table = get_table()

demo_users = [
    {"email": "rahul@example.com", "name": "Rahul Nair", "password": "Student@123"},
    {"email": "anita@example.com", "name": "Anita Menon", "password": "Student@123"}
]

for user in demo_users:
    password_hash = bcrypt.hashpw(
        user["password"].encode("utf-8"),
        bcrypt.gensalt()
    ).decode("utf-8")

    table.put_item(Item={
        "email": user["email"],
        "name": user["name"],
        "password_hash": password_hash
    })
    print(f"Seeded: {user['email']}")

print("Database initialization and seeding completed.")
PY
```

Run the seed script:

```bash
cd /opt/student-auth-app/backend
source .venv/bin/activate
python init-db.py
```

Demo credentials:

| Email | Password |
|---|---|
| rahul@example.com | Student@123 |
| anita@example.com | Student@123 |

These are classroom-only credentials. Change them before any shared or public deployment.

---

# 9. Run the backend as a systemd service

Create the service:

```bash
sudo tee /etc/systemd/system/student-auth-api.service > /dev/null <<'EOF'
[Unit]
Description=Student Authentication API
After=network.target dynamodb-local.service
Requires=dynamodb-local.service

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/opt/student-auth-app/backend
EnvironmentFile=/opt/student-auth-app/backend/.env
ExecStart=/opt/student-auth-app/backend/.venv/bin/gunicorn --workers 2 --bind 127.0.0.1:5000 app:app
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
```

Install Gunicorn:

```bash
cd /opt/student-auth-app/backend
source .venv/bin/activate
# Gunicorn is already installed from requirements.txt
```

Start the API:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now student-auth-api
sudo systemctl status student-auth-api --no-pager
```

Test it locally:

```bash
curl http://127.0.0.1:5000/api/health
```

Expected response:

```json
{"service":"auth-api","status":"ok"}
```

---

# 10. Create the frontend pages

Create the login page:

```bash
sudo tee /var/www/student-auth/index.html > /dev/null <<'HTML'
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Student Login</title>
  <link rel="stylesheet" href="/style.css">
</head>
<body>
  <main class="card">
    <h1>Student Login</h1>
    <p>Sign in to continue</p>
    <form id="loginForm">
      <label>Email</label>
      <input id="email" type="email" required autocomplete="username">
      <label>Password</label>
      <input id="password" type="password" required autocomplete="current-password">
      <button type="submit">Login</button>
    </form>
    <p id="error" class="error" role="alert"></p>
  </main>
  <script src="/app.js"></script>
</body>
</html>
HTML
```

Create the welcome page:

```bash
sudo tee /var/www/student-auth/welcome.html > /dev/null <<'HTML'
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Welcome</title>
  <link rel="stylesheet" href="/style.css">
</head>
<body>
  <main class="card">
    <h1>Welcome, <span id="studentName">Student</span>!</h1>
    <p>You have successfully authenticated.</p>
    <button id="logoutButton">Logout</button>
  </main>
  <script src="/app.js"></script>
</body>
</html>
HTML
```

Create the failed page:

```bash
sudo tee /var/www/student-auth/auth-failed.html > /dev/null <<'HTML'
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Authentication Failed</title>
  <link rel="stylesheet" href="/style.css">
</head>
<body>
  <main class="card">
    <h1>Authentication Failed</h1>
    <p>Invalid email or password. Please try again.</p>
    <a class="button" href="/">Back to Login</a>
  </main>
</body>
</html>
HTML
```

Create JavaScript:

```bash
sudo tee /var/www/student-auth/app.js > /dev/null <<'JS'
const loginForm = document.getElementById("loginForm");

if (loginForm) {
  loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();

    const errorBox = document.getElementById("error");
    errorBox.textContent = "";

    try {
      const response = await fetch("/api/login", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        credentials: "same-origin",
        body: JSON.stringify({
          email: document.getElementById("email").value,
          password: document.getElementById("password").value
        })
      });

      if (response.ok) {
        window.location.href = "/welcome.html";
      } else {
        window.location.href = "/auth-failed.html";
      }
    } catch (error) {
      errorBox.textContent = "Unable to contact authentication service.";
    }
  });
}

const studentName = document.getElementById("studentName");

if (studentName) {
  fetch("/api/me", {credentials: "same-origin"})
    .then(async response => {
      if (!response.ok) {
        window.location.href = "/";
        return null;
      }
      return response.json();
    })
    .then(data => {
      if (data) studentName.textContent = data.name;
    })
    .catch(() => window.location.href = "/");
}

const logoutButton = document.getElementById("logoutButton");

if (logoutButton) {
  logoutButton.addEventListener("click", async () => {
    await fetch("/api/logout", {
      method: "POST",
      credentials: "same-origin"
    });
    window.location.href = "/";
  });
}
JS
```

Create CSS:

```bash
sudo tee /var/www/student-auth/style.css > /dev/null <<'CSS'
* { box-sizing: border-box; }
body {
  margin: 0; min-height: 100vh; display: grid; place-items: center;
  background: #eef3f8; font-family: Arial, sans-serif; color: #17243a;
}
.card {
  width: min(92%, 420px); background: white; padding: 32px;
  border-radius: 14px; box-shadow: 0 8px 30px rgba(0,0,0,.08);
}
h1 { margin-top: 0; }
label { display: block; margin: 16px 0 6px; }
input {
  width: 100%; padding: 12px; border: 1px solid #cbd5e1;
  border-radius: 7px; font-size: 16px;
}
button, .button {
  display: inline-block; width: 100%; margin-top: 22px; padding: 12px;
  border: 0; border-radius: 7px; background: #087eaa; color: white;
  font-size: 16px; text-align: center; text-decoration: none; cursor: pointer;
}
.error { color: #b42318; }
CSS
```

---

# 11. Configure Apache as the frontend service

Create an Apache virtual host. Apache serves the frontend from `/var/www/student-auth` and proxies only `/api/` to the backend.

```bash
sudo tee /etc/apache2/sites-available/student-auth.conf > /dev/null <<'APACHE'
<VirtualHost *:80>
    ServerName _default_
    DocumentRoot /var/www/student-auth

    <Directory /var/www/student-auth>
        Options -Indexes
        AllowOverride None
        Require all granted
    </Directory>

    ProxyPreserveHost On
    ProxyPass /api/ http://127.0.0.1:5000/api/
    ProxyPassReverse /api/ http://127.0.0.1:5000/api/

    ErrorLog ${APACHE_LOG_DIR}/student-auth-error.log
    CustomLog ${APACHE_LOG_DIR}/student-auth-access.log combined
</VirtualHost>
APACHE

sudo a2dissite 000-default.conf
sudo a2ensite student-auth.conf
sudo apache2ctl configtest
sudo systemctl reload apache2
```

---

# 12. Test the application

Check all services:

```bash
sudo systemctl status apache2 --no-pager
sudo systemctl status student-auth-api --no-pager
sudo systemctl status dynamodb-local --no-pager
```

Check the API through Apache:

```bash
curl http://localhost/api/health
```

Open in a browser:

```text
http://the EC2 public IP from the variables block/
```

Test with the seeded accounts:

```text
rahul@example.com
Student@123
```

Expected:
- Correct credentials → Welcome page showing Rahul Nair and Logout.
- Incorrect credentials → Authentication Failed page.
- Directly opening `/welcome.html` without a valid cookie → redirected to login.
- Logout → returns to login; the welcome page is no longer accessible.

---

# 13. Useful troubleshooting commands

```bash
# Apache
sudo journalctl -u apache2 -n 100 --no-pager
sudo tail -f /var/log/apache2/student-auth-error.log

# Python API
sudo journalctl -u student-auth-api -n 100 --no-pager

# DynamoDB Local
sudo journalctl -u dynamodb-local -n 100 --no-pager

# Listening ports
sudo ss -lntp | grep -E ':80|:5000|:8000'

# Check API locally
curl http://127.0.0.1:5000/api/health

# Check API through Apache
curl http://127.0.0.1/api/health
```

---


---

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
