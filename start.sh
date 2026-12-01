#!/usr/bin/env bash
cd "$(dirname "$0")"
(cd backend && source venv/bin/activate && python -m uvicorn app.main:app --host 127.0.0.1 --port 8000) &
BACK=$!
trap "kill $BACK" EXIT
cd frontend && npm run dev
