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
    payload = {"sub": student["email"], "name": student["name"], "iss": JWT_ISSUER,
               "iat": now, "exp": now + timedelta(hours=2)}
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")

def authenticated(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        token = request.cookies.get(COOKIE_NAME)
        if not token:
            return jsonify({"message": "Authentication required"}), 401
        try:
            payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"], issuer=JWT_ISSUER)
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
    valid = bcrypt.checkpw(password.encode("utf-8"), student["password_hash"].encode("utf-8"))
    if not valid:
        return jsonify({"message": "Invalid email or password"}), 401
    response = make_response(jsonify({"message": "Login successful"}))
    response.set_cookie(COOKIE_NAME, create_token(student), httponly=True,
        secure=os.getenv("COOKIE_SECURE", "false").lower() == "true",
        samesite="Lax", max_age=7200, path="/")
    return response

@app.get("/api/me")
@authenticated
def me():
    return jsonify({"email": request.student["sub"], "name": request.student["name"]})

@app.post("/api/logout")
def logout():
    response = make_response(jsonify({"message": "Logged out"}))
    response.delete_cookie(COOKIE_NAME, path="/")
    return response

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000)
