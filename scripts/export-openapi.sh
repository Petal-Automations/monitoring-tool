#!/bin/sh
# Rewrites docs/openapi.json and the frontend types from the backend code.
set -eu
cd "$(dirname "$0")/.."
# Placeholder settings: the export connects to nothing.
export WP_ENVIRONMENT=test WP_REDIS_URL=redis://unused WP_PUBLIC_WEB_URL=http://localhost \
  WP_DATABASE_URL=postgresql+psycopg://unused WP_JWT_SECRET=export-only-export-only-export-only
(cd backend && uv run python -c "
import json
from app.main import app
print(json.dumps(app.openapi(), indent=1))") > docs/openapi.json.tmp
mv docs/openapi.json.tmp docs/openapi.json
npm --prefix frontend/web run --silent gen:api
