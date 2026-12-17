import os
import base64
import hashlib
import hmac
import json
import secrets
from datetime import datetime
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from pymongo import MongoClient

load_dotenv()

app = FastAPI(title="AutoFlow Vehicle Rental API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

client = MongoClient(os.getenv("MONGODB_URL", "mongodb://localhost:27017"), serverSelectionTimeoutMS=1500)
db = client[os.getenv("DATABASE_NAME", "autoflow")]
vehicles = db.vehicles
bookings = db.bookings
customers = db.customers
users = db.users
DEMO_VEHICLE_REGISTRATIONS = ["AF-2048", "AF-1932", "AF-2210", "AF-0876"]
DEMO_CUSTOMER_EMAILS = ["olivia.martin@email.com", "liam.chen@email.com", "ava.williams@email.com"]

class AuthPayload(BaseModel):
    email: str
    password: str
    name: Optional[str] = None

def hash_password(password: str, salt: Optional[bytes] = None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 120000)
    return base64.urlsafe_b64encode(salt).decode() + "." + base64.urlsafe_b64encode(digest).decode()

def verify_password(password: str, stored: str):
    try:
        salt_text, digest_text = stored.split(".")
        salt = base64.urlsafe_b64decode(salt_text.encode())
        expected = base64.urlsafe_b64decode(digest_text.encode())
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 120000)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False

def make_token(user):
    payload = {"sub": str(user["_id"]), "email": user["email"], "exp": int(datetime.utcnow().timestamp()) + 86400}
    raw = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")
    secret = os.getenv("AUTH_SECRET", "change-me-in-production").encode()
    signature = hmac.new(secret, raw.encode(), hashlib.sha256).hexdigest()
    return raw + "." + signature

def current_user(authorization: Optional[str] = Header(None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "Please sign in")
    try:
        raw, signature = authorization[7:].split(".")
        secret = os.getenv("AUTH_SECRET", "change-me-in-production").encode()
        expected = hmac.new(secret, raw.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise HTTPException(401, "Invalid session")
        padded = raw + "=" * (-len(raw) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode()))
        if payload["exp"] < int(datetime.utcnow().timestamp()):
            raise HTTPException(401, "Session expired")
        user = users.find_one({"_id": __import__('bson').ObjectId(payload["sub"])})
        if not user:
            raise HTTPException(401, "User not found")
        return clean(user)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(401, "Invalid session")

class Vehicle(BaseModel):
    name: str
    type: str
    registration: str
    status: str = "Available"
    price_per_day: float
    location: str = "Downtown branch"
    image: str = "🚙"

class Booking(BaseModel):
    vehicle_id: str
    customer: str
    start_date: str
    end_date: str
    total: float
    status: str = "Confirmed"

class Customer(BaseModel):
    name: str
    email: str
    phone: str

def clean(doc):
    if not doc:
        return None
    doc["id"] = str(doc.pop("_id"))
    return doc

@app.get("/api/health")
def health():
    try:
        client.admin.command("ping")
        return {"status": "ok", "database": "connected"}
    except Exception as exc:
        return {"status": "ok", "database": "offline", "detail": str(exc)}

@app.post("/api/auth/register", status_code=201)
def register(payload: AuthPayload):
    email = payload.email.strip().lower()
    if len(payload.password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters")
    if users.find_one({"email": email}):
        raise HTTPException(409, "An account with this email already exists")
    user = {"name": (payload.name or email.split("@")[0]).strip(), "email": email, "password_hash": hash_password(payload.password), "role": "admin", "created_at": datetime.utcnow()}
    result = users.insert_one(user)
    user["_id"] = result.inserted_id
    return {"token": make_token(user), "user": {"name": user["name"], "email": user["email"], "role": user["role"]}}

@app.post("/api/auth/login")
def login(payload: AuthPayload):
    user = users.find_one({"email": payload.email.strip().lower()})
    if not user or not verify_password(payload.password, user.get("password_hash", "")):
        raise HTTPException(401, "Incorrect email or password")
    return {"token": make_token(user), "user": {"name": user["name"], "email": user["email"], "role": user.get("role", "admin")}}

@app.get("/api/auth/me")
def me(user=__import__('fastapi').Depends(current_user)):
    return user

@app.get("/api/dashboard")
def dashboard(user=__import__('fastapi').Depends(current_user)):
    now = datetime.utcnow()
    monthly = []
    for offset in range(5, -1, -1):
        month = now.month - offset
        year = now.year + (month - 1) // 12
        month = (month - 1) % 12 + 1
        total = sum(x.get("total", 0) for x in bookings.find({"customer": {"$ne": "demo"}, "created_at": {"$gte": datetime(year, month, 1), "$lt": datetime(year + (1 if month == 12 else 0), 1 if month == 12 else month + 1, 1)}}))
        monthly.append({"label": datetime(year, month, 1).strftime("%b"), "value": total})
    return {
        "revenue": sum(x.get("total", 0) for x in bookings.find({"customer": {"$ne": "demo"}})),
        "active_bookings": bookings.count_documents({"customer": {"$ne": "demo"}, "status": {"$in": ["Confirmed", "Active"]}}),
        "fleet_size": vehicles.count_documents({"registration": {"$nin": DEMO_VEHICLE_REGISTRATIONS}}),
        "available": vehicles.count_documents({"registration": {"$nin": DEMO_VEHICLE_REGISTRATIONS}, "status": "Available"}),
        "rented": vehicles.count_documents({"registration": {"$nin": DEMO_VEHICLE_REGISTRATIONS}, "status": "Rented"}),
        "maintenance": vehicles.count_documents({"registration": {"$nin": DEMO_VEHICLE_REGISTRATIONS}, "status": "Maintenance"}),
        "revenue_by_month": monthly,
        "recent_bookings": [clean(x) for x in bookings.find({"customer": {"$ne": "demo"}}).sort("created_at", -1).limit(5)],
    }

@app.get("/api/vehicles")
def list_vehicles(search: Optional[str] = Query(None), status: Optional[str] = Query(None), user=__import__('fastapi').Depends(current_user)):
    query = {"registration": {"$nin": DEMO_VEHICLE_REGISTRATIONS}}
    if search:
        query = {"$and": [query, {"$or": [{"name": {"$regex": search, "$options": "i"}}, {"registration": {"$regex": search, "$options": "i"}}]}]}
    if status and status != "All vehicles":
        query["status"] = status
    return [clean(x) for x in vehicles.find(query).sort("name", 1)]

@app.post("/api/vehicles", status_code=201)
def create_vehicle(vehicle: Vehicle, user=__import__('fastapi').Depends(current_user)):
    payload = vehicle.model_dump()
    result = vehicles.insert_one({**payload, "created_at": datetime.utcnow()})
    return clean(vehicles.find_one({"_id": result.inserted_id}))

@app.patch("/api/vehicles/{vehicle_id}")
def update_vehicle(vehicle_id: str, status: str, user=__import__('fastapi').Depends(current_user)):
    from bson import ObjectId
    result = vehicles.update_one({"_id": ObjectId(vehicle_id)}, {"$set": {"status": status}})
    if not result.matched_count:
        raise HTTPException(404, "Vehicle not found")
    return clean(vehicles.find_one({"_id": ObjectId(vehicle_id)}))

@app.get("/api/bookings")
def list_bookings(user=__import__('fastapi').Depends(current_user)):
    data = []
    for item in bookings.find({"customer": {"$ne": "demo"}}).sort("created_at", -1):
        item = clean(item)
        vehicle = vehicles.find_one({"_id": __import__('bson').ObjectId(item["vehicle_id"])}) if item.get("vehicle_id") else None
        item["vehicle"] = vehicle.get("name") if vehicle else "Unknown vehicle"
        data.append(item)
    return data

@app.post("/api/bookings", status_code=201)
def create_booking(booking: Booking, user=__import__('fastapi').Depends(current_user)):
    if not vehicles.find_one({"_id": __import__('bson').ObjectId(booking.vehicle_id)}):
        raise HTTPException(404, "Vehicle not found")
    payload = booking.model_dump()
    result = bookings.insert_one({**payload, "created_at": datetime.utcnow()})
    vehicles.update_one({"_id": __import__('bson').ObjectId(booking.vehicle_id)}, {"$set": {"status": "Rented"}})
    return clean(bookings.find_one({"_id": result.inserted_id}))

@app.get("/api/customers")
def list_customers(user=__import__('fastapi').Depends(current_user)):
    return [clean(x) for x in customers.find({"email": {"$nin": DEMO_CUSTOMER_EMAILS}}).sort("name", 1)]

@app.post("/api/customers", status_code=201)
def create_customer(customer: Customer, user=__import__('fastapi').Depends(current_user)):
    result = customers.insert_one({**customer.model_dump(), "created_at": datetime.utcnow()})
    return clean(customers.find_one({"_id": result.inserted_id}))

def seed():
    if vehicles.count_documents({}) == 0:
        vehicles.insert_many([
            {"name": "Tesla Model 3", "type": "Electric Sedan", "registration": "AF-2048", "status": "Available", "price_per_day": 89, "location": "Downtown branch", "image": "⚡"},
            {"name": "Range Rover Evoque", "type": "Premium SUV", "registration": "AF-1932", "status": "Rented", "price_per_day": 145, "location": "Airport branch", "image": "🚙"},
            {"name": "Toyota Corolla", "type": "Compact Sedan", "registration": "AF-2210", "status": "Available", "price_per_day": 54, "location": "Downtown branch", "image": "🚗"},
            {"name": "Mercedes Sprinter", "type": "Passenger Van", "registration": "AF-0876", "status": "Maintenance", "price_per_day": 125, "location": "North branch", "image": "🚐"},
        ])
    if customers.count_documents({}) == 0:
        customers.insert_many([
            {"name": "Olivia Martin", "email": "olivia.martin@email.com", "phone": "+1 415 555 0134"},
            {"name": "Liam Chen", "email": "liam.chen@email.com", "phone": "+1 415 555 0178"},
            {"name": "Ava Williams", "email": "ava.williams@email.com", "phone": "+1 415 555 0199"},
        ])

@app.on_event("startup")
def startup():
    try:
        client.admin.command("ping")
        if os.getenv("SEED_DEMO_DATA", "false").lower() == "true":
            seed()
    except Exception:
        pass

