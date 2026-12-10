# L4DX FDE — Student Authentication App

Training application using Apache, HTML/CSS/JavaScript, Python Flask, Gunicorn and DynamoDB Local.

## Structure

- `frontend/` — login, welcome and authentication-failed pages, JavaScript and CSS.
- `backend/` — Flask API, DynamoDB access, database initialization and Python dependencies.

## Demo credentials

| Email | Password |
|---|---|
| rahul@example.com | Student@123 |
| anita@example.com | Student@123 |

Classroom-only credentials. Do not use real passwords.

## EC2 environment file

Create `/opt/student-auth-app/backend/.env` on EC2 (do not commit it):

```dotenv
JWT_SECRET=replace-with-a-long-random-secret
DYNAMODB_ENDPOINT=http://127.0.0.1:8000
AWS_REGION=ap-south-1
COOKIE_SECURE=false
```

This ZIP contains application source only. Apache configuration, systemd units, DynamoDB Local binaries/data, environment secrets and GitHub Actions workflow are configured separately in the deployment/CI-CD runbook. The lab uses HTTP and DynamoDB Local and is not production-ready.
