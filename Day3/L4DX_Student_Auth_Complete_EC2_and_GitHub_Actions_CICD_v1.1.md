# L4DX FDE — Student Authentication App
## Complete EC2 Deployment + GitHub Actions CI/CD Runbook

**Version:** 1.1  
**Date:** 10 December 2026  
**Target:** Ubuntu EC2, Apache frontend, Python Flask/Gunicorn API, DynamoDB Local  
**Deployment model:** Initial EC2 deployment → GitHub push → GitHub Actions → SSH → EC2

This is the complete learning runbook. Part A installs the working Student Authentication application on a fresh Ubuntu EC2 instance. Part B transfers that working source into GitHub. Part C onward configures secure automatic deployments. If you are using the already-working EC2 server, do not repeat Part A; verify the existing services and continue directly to Part B.
## Create an ssh key to login to server 
ssh-keygen -t rsa

Your private key will be in /home/ubuntu/.ssh/id_rsa.pub

## Central variables

Run this block on your **Mac terminal**. Change the values here once. The commands below use these variables for SSH and GitHub operations.

```bash
# ===== EDIT ONLY THIS VARIABLES BLOCK =====
export PROJECT_DIR="$HOME/student-auth-app"
export EC2_HOST="13.234.227.199".  #### change with your IP
export EC2_LOGIN_USER="ubuntu"
export EC2_KEY="/home/ubuntu/.ssh/id_rsa.pub"
export GITHUB_REPO_URL="https://github.com/REPLACE_ORG/REPLACE_REPO.git".  ### change with your repo url
export DEPLOY_BRANCH="main"

# Deployment uses the same Ubuntu account
export DEPLOY_USER="ubuntu"
export DEPLOY_KEY="$EC2_KEY"
# ===== END VARIABLES BLOCK =====
```

The only values that must be replaced are in this block. `GITHUB_REPO_URL` is the HTTPS or SSH clone URL of the repository you create. The deploy workflow below is configured for the `main` branch; if you select another branch, change the single `branches` value in the workflow.

**Important security note:** this lab uses HTTP and DynamoDB Local. It is suitable for controlled training, not production authentication. Do not use real passwords. Do not expose ports 5000 or 8000 publicly. Do not put `.env`, SSH private keys, virtual environments or database files in Git.

---

# PART A — INITIAL APPLICATION DEPLOYMENT ON EC2

> If your EC2 server already has the working application, do not rerun the database installation, seed or service-creation steps. Verify it and continue to Part B. The commands in this part are for a fresh Ubuntu EC2 instance.

## A1. EC2 security group and SSH

Before running commands, confirm the EC2 security group allows:
- TCP 22 from your current public IP only.
- TCP 80 from the audience or intended demo clients.
- Do not allow inbound TCP 5000 or 8000.

On your Mac, confirm the key path and connect:

```bash
test -f "$EC2_KEY" && echo "EC2 key found"
ssh -i "$EC2_KEY" "$EC2_LOGIN_USER@$EC2_HOST"
```

Run the remaining Part A shell commands inside this SSH session.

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

Connect:

```bash
ssh -i "$EC2_KEY" "$EC2_LOGIN_USER@$EC2_HOST"
```

Update packages:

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

# 14. How we move the same application to Kubernetes

The application source code and API contract stay the same. We package each component independently:

| EC2 component | Container image | Kubernetes resource |
|---|---|---|
| Apache frontend | `student-auth-frontend` | Deployment + Service |
| Flask API | `student-auth-backend` | Deployment + Service |
| DynamoDB Local | Official DynamoDB Local image | StatefulSet + Service + PVC |

For Kubernetes:
- Frontend Apache reverse proxy changes its backend target from `127.0.0.1:5000` to `http://auth-api-service:5000`.
- Backend connects to `http://dynamodb-service:8000`.
- The JWT secret becomes a Kubernetes Secret.
- DynamoDB Local data uses a PersistentVolumeClaim.
- Frontend is exposed through Ingress or a LoadBalancer Service.

**The application code should not contain EC2 IP addresses or Kubernetes service names.** Keep service endpoints in environment/configuration settings so deployment configuration can change without changing business logic.

---

# 15. Classroom demonstration sequence

1. Show the three components and their responsibilities.
2. Open the login page served by Apache.
3. Demonstrate a successful login.
4. Show the authenticated student's name.
5. Logout.
6. Demonstrate an invalid login.
7. Show the three running Linux services: Apache, Python API and DynamoDB Local.
8. Show the API health endpoint.
9. Show the DynamoDB table and seeded records.
10. Explain how each component will become a separate container and Kubernetes workload.

## Important lab limitations

- DynamoDB Local is for local development/testing and classroom demonstration, not a highly available production database.
- The initial lab uses HTTP. Use HTTPS before transmitting real credentials over an untrusted network.
- The sample JWT cookie is HttpOnly and SameSite=Lax. Set `COOKIE_SECURE=true` when HTTPS is enabled.
- Add login rate limiting, stronger operational secret management, monitoring and security hardening before any production use.
- Keep ports 5000 and 8000 private to the EC2 host. Only Apache port 80 is exposed in this initial lab.


---

# PART B — PREPARE THE GITHUB REPOSITORY

# 5. Prepare the GitHub repository on your Mac

First, ensure Git is installed:

```bash
git --version
```

Create the local repository directory by cloning the GitHub repository:

```bash
git clone --branch "$DEPLOY_BRANCH" "$GITHUB_REPO_URL" "$PROJECT_DIR"
cd "$PROJECT_DIR"
```

**What this does:** It creates a local working copy of the selected GitHub branch. If the GitHub repository is empty and has no `main` branch yet, create the repository without a README or license, then use the empty-repository initialization procedure shown later in this section.

Create the expected folders:

```bash
mkdir -p frontend backend .github/workflows
```

Copy the currently working application files from EC2 to the local repository. Run on your **Mac**:

```bash
rsync -avz \
  -e "ssh -i $EC2_KEY" \
  --exclude='.env' \
  --exclude='.venv/' \
  --exclude='__pycache__/' \
  --exclude='*.pyc' \
  "$EC2_LOGIN_USER@$EC2_HOST:/opt/student-auth-app/backend/" \
  "$PROJECT_DIR/backend/"

rsync -avz \
  -e "ssh -i $EC2_KEY" \
  "$EC2_LOGIN_USER@$EC2_HOST:/var/www/student-auth/" \
  "$PROJECT_DIR/frontend/"
```

**What this does:**

- Downloads the backend source from the known working EC2 deployment.
- Downloads the frontend pages, JavaScript and CSS.
- Explicitly excludes `.env` and `.venv`.
- Does not download DynamoDB Local files or database data.

Review the local files:

```bash
cd "$PROJECT_DIR"
find frontend backend -maxdepth 2 -type f | sort
```

You should see the frontend pages and the backend Python files, including `requirements.txt`.

## 5.1 Add `.gitignore`

Run on your Mac:

```bash
cat > .gitignore <<'EOF'
# Python virtual environments and cache
.venv/
venv/
__pycache__/
*.py[cod]
.pytest_cache/

# Environment and credentials
.env
.env.*
!.env.example
*.pem
*.key

# Local databases and runtime data
dynamodb/data/
*.db
*.sqlite3

# Editor / OS files
.DS_Store
.vscode/
.idea/
EOF
```

**What this does:** It prevents environment files, credentials, Python virtual environments, local data and editor files from entering Git.

Confirm that `.env` is not present in the Git working tree:

```bash
find . -name '.env' -o -name '*.pem' -o -name '.venv'
git status --short
```

If a secret was ever committed to Git, deleting the file in a later commit is not enough. Rotate that secret.

## 5.2 Commit and push the application

```bash
cd "$PROJECT_DIR"
git add .gitignore frontend backend
git commit -m "Add Student Authentication application"
git push -u origin "$DEPLOY_BRANCH"
```

**What this does:**

- Stages the application source and `.gitignore`.
- Creates a versioned Git commit.
- Pushes the source to the selected GitHub branch.

### If the GitHub repository is completely empty

Use this only if `git clone` could not find the branch because the repository has no commits:

```bash
mkdir -p "$PROJECT_DIR"
cd "$PROJECT_DIR"
git init -b "$DEPLOY_BRANCH"
git remote add origin "$GITHUB_REPO_URL"
mkdir -p frontend backend .github/workflows
```

Then perform the EC2-to-Mac `rsync` commands, create `.gitignore`, and run:

```bash
git add .gitignore frontend backend
git commit -m "Add Student Authentication application"
git push -u origin "$DEPLOY_BRANCH"
```

Do not use this empty-repository procedure if the remote repository already contains commits you need to preserve.

---


# PART C — PREPARE SECURE EC2 DEPLOYMENT ACCESS

# 6. Create a dedicated SSH key on your Mac

Run on your **Mac**:

```bash
mkdir -p "$HOME/.ssh"
chmod 700 "$HOME/.ssh"

ssh-keygen -t ed25519 -C "github-actions-student-auth-deploy" -f "$DEPLOY_KEY"
```

When prompted for a passphrase, use an empty passphrase for this non-interactive lab key. Protect the private key carefully; it is used only by the GitHub Actions deployment workflow.

Check the files:

```bash
ls -l "$DEPLOY_KEY" "$DEPLOY_KEY.pub"
```

The private key is `student-auth-deploy`; the `.pub` file is the public key. **Never upload the private key to GitHub as a repository file.**

# 7. Create a dedicated deploy account on EC2

Connect using the existing Ubuntu key:

```bash
ssh -i "$EC2_KEY" "$EC2_LOGIN_USER@$EC2_HOST"
```

Run on EC2:

```bash
sudo adduser --disabled-password --gecos "" deploy
sudo install -d -o deploy -g deploy -m 700 /home/deploy/.ssh
sudo install -d -o deploy -g deploy -m 700 /home/deploy/student-auth-staging
sudo install -d -o deploy -g deploy -m 700 /home/deploy/student-auth-staging/frontend
sudo install -d -o deploy -g deploy -m 700 /home/deploy/student-auth-staging/backend
```

**What this does:**

- Creates a non-root `deploy` account.
- Creates a private SSH directory.
- Creates staging folders where GitHub Actions can upload files.
- Does not change the existing application service accounts or database.

# 8. Authorize the GitHub Actions SSH key

Keep the EC2 SSH session open. Open a **second Mac terminal** and run:

```bash
cat "$DEPLOY_KEY.pub" | ssh -i "$EC2_KEY" "$EC2_LOGIN_USER@$EC2_HOST" \
  "sudo tee -a /home/deploy/.ssh/authorized_keys > /dev/null && \
   sudo chown deploy:deploy /home/deploy/.ssh/authorized_keys && \
   sudo chmod 600 /home/deploy/.ssh/authorized_keys"
```

**What this does:** It installs only the public key on EC2. GitHub Actions will later use the matching private key to authenticate as `deploy`.

Test the new account from your Mac:

```bash
ssh -i "$DEPLOY_KEY" -o IdentitiesOnly=yes "$DEPLOY_USER@$EC2_HOST" \
  "whoami && hostname"
```

Expected:

```text
deploy
<your-ec2-hostname>
```

If this fails, do not continue to GitHub Actions until SSH key authentication works.

# 9. Create the root-owned deployment script on EC2

The deploy user must not have unrestricted sudo access. Instead, it will be permitted to execute one fixed script.

Connect as Ubuntu:

```bash
ssh -i "$EC2_KEY" "$EC2_LOGIN_USER@$EC2_HOST"
```

Create the deployment script:

```bash
sudo tee /usr/local/sbin/deploy-student-auth > /dev/null <<'SCRIPT'
#!/usr/bin/env bash
set -Eeuo pipefail

STAGING="/home/deploy/student-auth-staging"
FRONTEND_SOURCE="$STAGING/frontend/"
BACKEND_SOURCE="$STAGING/backend/"
FRONTEND_TARGET="/var/www/student-auth/"
BACKEND_TARGET="/opt/student-auth-app/backend/"
VENV="$BACKEND_TARGET/.venv"

echo "[1/6] Checking staged application files"
test -f "${FRONTEND_SOURCE}index.html"
test -f "${FRONTEND_SOURCE}welcome.html"
test -f "${BACKEND_SOURCE}app.py"
test -f "${BACKEND_SOURCE}database.py"
test -f "${BACKEND_SOURCE}requirements.txt"
test -f "${BACKEND_TARGET}.env"
test -x "${VENV}/bin/pip"

echo "[2/6] Deploying frontend files"
rsync -a --delete \
  "${FRONTEND_SOURCE}" "${FRONTEND_TARGET}"
chown -R root:www-data /var/www/student-auth
find /var/www/student-auth -type d -exec chmod 755 {} \;
find /var/www/student-auth -type f -exec chmod 644 {} \;

echo "[3/6] Deploying backend source (preserving .env and .venv)"
rsync -a --delete \
  --exclude='.env' \
  --exclude='.venv/' \
  --exclude='__pycache__/' \
  --exclude='*.pyc' \
  "${BACKEND_SOURCE}" "${BACKEND_TARGET}"
chown -R ubuntu:ubuntu /opt/student-auth-app/backend

echo "[4/6] Installing backend dependencies"
runuser -u ubuntu -- "${VENV}/bin/pip" install \
  --disable-pip-version-check \
  -r "${BACKEND_TARGET}requirements.txt"

echo "[5/6] Restarting the API service"
systemctl restart student-auth-api
systemctl is-active --quiet student-auth-api

echo "[6/6] Verifying API health"
HEALTH_OK="false"
for attempt in $(seq 1 15); do
  if curl --fail --silent --show-error \
      http://127.0.0.1/api/health >/tmp/student-auth-health.json 2>/dev/null; then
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

**What this script does:**

1. Checks that required application files and the existing `.env` and virtual environment are present.
2. Synchronizes frontend files into Apache's document root.
3. Synchronizes backend source while excluding `.env` and `.venv`.
4. Installs Python dependencies into the existing virtual environment.
5. Restarts only the Flask/Gunicorn API service.
6. Checks the API health endpoint and returns a failure if it does not respond.

**Important:** The script does not run `init-db.py`, does not restart DynamoDB Local, and does not overwrite Apache configuration or the API systemd unit.

# 10. Grant the deploy user permission to run only that script

Run on EC2:

```bash
echo 'deploy ALL=(root) NOPASSWD: /usr/local/sbin/deploy-student-auth' \
  | sudo tee /etc/sudoers.d/deploy-student-auth

sudo chmod 440 /etc/sudoers.d/deploy-student-auth
sudo visudo -cf /etc/sudoers.d/deploy-student-auth
```

Expected final line:

```text
parsed OK
```

**What this does:** It allows the `deploy` user to run the one root-owned deployment script without a password. It does not grant unrestricted root access.

Test it from your Mac:

```bash
ssh -i "$DEPLOY_KEY" -o IdentitiesOnly=yes "$DEPLOY_USER@$EC2_HOST" \
  "sudo -n /usr/local/sbin/deploy-student-auth"
```

At this point the script may report that staged files are missing. That is expected until the first CI/CD file transfer. The important test here is that SSH and the restricted sudo permission work.

---

# PART D — CONFIGURE GITHUB ACTIONS

# 11. Create GitHub repository secrets

Open your GitHub repository in a browser:

**Settings → Secrets and variables → Actions → New repository secret**

Create these three secrets:

| Secret name | Value |
|---|---|
| `EC2_HOST` | `13.234.227.199` |
| `EC2_SSH_PRIVATE_KEY` | Entire contents of the Mac file `$DEPLOY_KEY` |
| `EC2_SSH_KNOWN_HOSTS` | Verified SSH host-key line for this EC2 server |

To display the private key on your Mac for copying into the GitHub Secret:

```bash
cat "$DEPLOY_KEY"
```

Copy the entire output, including the `BEGIN` and `END` lines, into `EC2_SSH_PRIVATE_KEY`. Do not paste it into chat, a source file or a terminal command that will be committed.

## 11.1 Prepare the known-hosts value

On your Mac:

```bash
ssh-keyscan -H "$EC2_HOST" > "$HOME/student-auth-known-hosts"
cat "$HOME/student-auth-known-hosts"
```

Before trusting it, verify the EC2 SSH host-key fingerprint through a trusted route, such as the EC2 console or a separately trusted existing SSH connection. Then copy the complete file content into the `EC2_SSH_KNOWN_HOSTS` GitHub Secret.

**Why this matters:** The workflow should verify the server identity instead of blindly trusting whichever SSH server answers at that IP.

# 12. Create the GitHub Actions workflow

On your Mac:

```bash
cd "$PROJECT_DIR"

mkdir -p .github/workflows

cat > .github/workflows/deploy.yml <<'YAML'
name: Student Authentication - EC2 Deployment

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

      - name: Validate required files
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
          python -m compileall -q backend

      - name: Install backend dependencies
        run: |
          python -m pip install --upgrade pip
          python -m pip install -r backend/requirements.txt

      - name: Configure SSH
        env:
          EC2_SSH_PRIVATE_KEY: ${{ secrets.EC2_SSH_PRIVATE_KEY }}
          EC2_SSH_KNOWN_HOSTS: ${{ secrets.EC2_SSH_KNOWN_HOSTS }}
        run: |
          install -m 700 -d ~/.ssh
          printf '%s\n' "$EC2_SSH_PRIVATE_KEY" > ~/.ssh/student-auth-deploy
          chmod 600 ~/.ssh/student-auth-deploy
          printf '%s\n' "$EC2_SSH_KNOWN_HOSTS" > ~/.ssh/known_hosts
          chmod 600 ~/.ssh/known_hosts

      - name: Create remote staging directories
        env:
          EC2_HOST: ${{ secrets.EC2_HOST }}
        run: |
          ssh -i ~/.ssh/student-auth-deploy \
            -o IdentitiesOnly=yes \
            deploy@"$EC2_HOST" \
            "mkdir -p /home/deploy/student-auth-staging/frontend /home/deploy/student-auth-staging/backend"

      - name: Transfer frontend
        env:
          EC2_HOST: ${{ secrets.EC2_HOST }}
        run: |
          rsync -az --delete \
            -e "ssh -i ~/.ssh/student-auth-deploy -o IdentitiesOnly=yes" \
            frontend/ \
            deploy@"$EC2_HOST":/home/deploy/student-auth-staging/frontend/

      - name: Transfer backend source
        env:
          EC2_HOST: ${{ secrets.EC2_HOST }}
        run: |
          rsync -az --delete \
            --exclude='.env' \
            --exclude='.venv/' \
            --exclude='__pycache__/' \
            --exclude='*.pyc' \
            -e "ssh -i ~/.ssh/student-auth-deploy -o IdentitiesOnly=yes" \
            backend/ \
            deploy@"$EC2_HOST":/home/deploy/student-auth-staging/backend/

      - name: Deploy and verify on EC2
        env:
          EC2_HOST: ${{ secrets.EC2_HOST }}
        run: |
          ssh -i ~/.ssh/student-auth-deploy \
            -o IdentitiesOnly=yes \
            deploy@"$EC2_HOST" \
            "sudo -n /usr/local/sbin/deploy-student-auth"
YAML
```

**What this workflow does:**

| Step | Purpose |
|---|---|
| Checkout source | Downloads the exact Git commit that triggered the workflow. |
| Set up Python | Uses Python 3.12 for validation on the GitHub runner. |
| Validate required files | Stops if expected application files are missing. |
| Validate Python syntax | Detects Python syntax errors before deployment. |
| Install dependencies | Checks that backend requirements can be installed on the runner. |
| Configure SSH | Loads the private key and trusted host key from GitHub Secrets. |
| Create staging directories | Prepares the EC2 staging area. |
| Transfer frontend | Copies frontend source to EC2 staging. |
| Transfer backend | Copies backend source, excluding server-only files. |
| Deploy and verify | Runs the restricted EC2 deployment script and checks health. |

The workflow is triggered by a push to `main`. If you choose a different branch, change the branch in the variables section and the `branches` entry in the workflow before the first push.

# 13. Commit and push the workflow

Run on your Mac:

```bash
cd "$PROJECT_DIR"

git add .github/workflows/deploy.yml .gitignore
git commit -m "Add GitHub Actions EC2 deployment pipeline"
git push origin "$DEPLOY_BRANCH"
```

**What this does:** It adds the workflow to the repository. The push triggers GitHub Actions. Open the repository's **Actions** tab to watch each step.

# 14. Test the pipeline with a frontend change

On your Mac:

```bash
cd "$PROJECT_DIR"

date >> frontend/deployment-test.txt

git add frontend/deployment-test.txt
git commit -m "Test automated EC2 deployment"
git push origin "$DEPLOY_BRANCH"
```

**What this does:** It creates a harmless frontend file change and pushes it to the deployment branch. GitHub Actions should transfer the frontend and backend source, run the EC2 deployment script, restart the API and verify health.

Check the deployed file from your Mac:

```bash
curl -I "http://$EC2_HOST/deployment-test.txt"
```

A successful HTTP response confirms Apache can serve the newly deployed file. Remove the test file afterward:

```bash
rm frontend/deployment-test.txt
git add -A
git commit -m "Remove deployment test file"
git push origin "$DEPLOY_BRANCH"
```

# 15. Test a backend change

Make a small, safe change to a backend comment or add a harmless log statement. Then:

```bash
cd "$PROJECT_DIR"
git add backend
git commit -m "Test backend deployment"
git push origin "$DEPLOY_BRANCH"
```

Open GitHub → Actions and confirm:

- The validation steps pass.
- The backend transfer step passes.
- The remote deployment script runs.
- The API service restarts.
- The health check passes.

Check directly from your Mac:

```bash
curl -sS "http://$EC2_HOST/api/health"
```

Expected:

```json
{"service":"auth-api","status":"ok"}
```

---

# PART E — OPERATIONS AND TROUBLESHOOTING

# 16. Useful commands on EC2

Check application services:

```bash
sudo systemctl status apache2 --no-pager
sudo systemctl status student-auth-api --no-pager
sudo systemctl status dynamodb-local --no-pager
```

View API logs:

```bash
sudo journalctl -u student-auth-api -n 100 --no-pager
```

View Apache errors:

```bash
sudo tail -n 100 /var/log/apache2/student-auth-error.log
```

Check listening ports:

```bash
sudo ss -lntp | grep -E ':80|:5000|:8000'
```

Expected exposure:

- Apache: port 80, publicly reachable according to the EC2 security group.
- Flask/Gunicorn: `127.0.0.1:5000`, local only.
- DynamoDB Local: `127.0.0.1:8000`, local only.

Never open ports 5000 or 8000 to the internet for this lab.

# 17. Common pipeline failures

| Symptom | Likely cause | Check |
|---|---|---|
| SSH permission denied | Wrong private key or public key not installed | Test SSH as `deploy` from Mac |
| Host key verification failed | Known-hosts secret missing or incorrect | Re-verify and update `EC2_SSH_KNOWN_HOSTS` |
| `sudo` asks for a password | Sudoers rule missing or invalid | `sudo visudo -cf /etc/sudoers.d/deploy-student-auth` |
| Required file missing | Repository folder structure does not match workflow | Inspect `frontend/` and `backend/` |
| `.env` permission error | Backend service user cannot read `.env` | `sudo ls -l /opt/student-auth-app/backend/.env` |
| API restart fails | Python dependency or application error | `sudo journalctl -u student-auth-api -n 100 --no-pager` |
| Health check fails | API did not start or backend cannot reach DynamoDB Local | Check API and DynamoDB Local service logs |
| Frontend returns 404 | Wrong frontend files or target directory | `sudo find /var/www/student-auth -maxdepth 2 -type f` |

# 18. What this pipeline deliberately does not do

- It does not provision a new EC2 instance.
- It does not install or upgrade Apache on every push.
- It does not download or recreate DynamoDB Local on every push.
- It does not delete or recreate the DynamoDB Local database.
- It does not run `init-db.py` during deployment.
- It does not upload `.env`, `.venv`, SSH keys or secrets to GitHub.
- It does not modify the Apache virtual-host configuration or systemd service definition.
- It does not provide a zero-downtime or automatic rollback guarantee.

For a production-grade pipeline, the next evolution should be immutable release artifacts, a tested rollback procedure, HTTPS, stronger application security, automated tests, and eventually Docker image builds followed by deployment to a container platform.

---

# PART F — FINAL END-TO-END CHECKLIST

- [ ] Existing EC2 application works before pipeline setup.
- [ ] Repository contains `frontend/` and `backend/`.
- [ ] `.gitignore` excludes `.env`, `.venv`, credentials and database data.
- [ ] Source code is committed and pushed to the deployment branch.
- [ ] Dedicated `deploy` account exists on EC2.
- [ ] SSH key authentication as `deploy` works from the Mac.
- [ ] Deploy user can invoke only the approved deployment script through sudo.
- [ ] GitHub Secrets contain the server host, private key and verified known-hosts value.
- [ ] Workflow YAML is committed under `.github/workflows/deploy.yml`.
- [ ] A push triggers the workflow.
- [ ] Frontend change appears on the EC2-hosted website.
- [ ] Backend deployment restarts the API successfully.
- [ ] `/api/health` returns a successful response.
- [ ] `.env` and DynamoDB Local data remain intact.

**End state:** A developer pushes a code change to the selected GitHub branch. GitHub Actions validates the source, securely transfers the frontend and backend files, invokes a restricted deployment script on EC2, restarts the API, and verifies the health endpoint.
