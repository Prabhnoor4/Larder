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
make test   # run the test suite
make lint   # run ruff and mypy
make down   # stop backing services
```
