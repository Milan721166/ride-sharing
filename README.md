# AutoFlow — Vehicle Rental Management System

Full-stack starter with a Python FastAPI API, MongoDB database, and React/Vite dashboard.

## Run it

1. Start MongoDB:

```bash
docker compose up -d mongodb
```

2. Start the API:

```bash
cd backend
python -m venv .venv
# Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

3. Start the React frontend in another terminal:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. Demo seeding is disabled by default; set `SEED_DEMO_DATA=true` only when you want sample records.

## Coolify deployment

The Compose file now contains three services: `web` (host port `8593`, the domain target), `api` (host port `2589`), and `mongodb`. In Coolify, deploy the repository and assign your domain to the `web` service on port `8593`. Add these environment variables in Coolify, using your existing MongoDB connection string as the value of `MONGODB_URL`:

```text
MONGODB_URL=your-mongodb-connection-string
DATABASE_NAME=autoflow
AUTH_SECRET=use-a-long-random-secret
SEED_DEMO_DATA=false
```

## Authentication

The app opens with a login screen. Choose **Create an account** once, then sign in with that email and password. Passwords are hashed with PBKDF2-SHA256, session tokens are signed by the API, and dashboard endpoints require a valid bearer token.

## API

- `GET /api/dashboard`
- `GET/POST /api/vehicles`
- `PATCH /api/vehicles/{id}?status=Available`
- `GET/POST /api/bookings`
- `GET/POST /api/customers`
- `GET /api/health`
- `POST /api/auth/register`
- `POST /api/auth/login`
- `GET /api/auth/me`

Set `MONGODB_URL` and `DATABASE_NAME` in `backend/.env` to use a different MongoDB instance.

