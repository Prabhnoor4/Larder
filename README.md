# larder

A FastAPI application for larder.

## Quick start

```bash
# Install dependencies (in a virtual environment)
make install

# Copy and fill in environment variables
cp .env.example .env

# Start backing services (Postgres, etc.)
make up

# Apply database migrations
make migrate

# Run the development server
make run
```

Other useful commands:

```bash
make test     # run the test suite
make lint     # run ruff and mypy
make ingest   # manually run the ingestion pipeline once
make down     # stop backing services
```

## Frontend

The frontend is a Next.js 15 app in [`./frontend`](./frontend). It is **not**
part of `docker-compose.yml` — run it separately for fast iteration:

```bash
cd frontend
npm install
npm run dev        # http://localhost:3000
```

It talks to the backend at `http://localhost:8000/api/v1` by default. Override
via `frontend/.env.local`:

```bash
NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1
NEXT_PUBLIC_ADMIN_TOKEN=dev-admin-token   # must match ADMIN_TOKEN in the backend .env
```

