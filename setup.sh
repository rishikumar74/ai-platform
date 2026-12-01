#!/usr/bin/env bash
# macOS / Linux setup (Windows users: run setup.bat)
set -e
cd "$(dirname "$0")/backend"
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
if [ ! -f .env ]; then
  cp .env.example .env
  python -c "import secrets;p='.env';s=open(p).read().replace('JWT_SECRET=change-me-to-a-long-random-string','JWT_SECRET='+secrets.token_hex(32));open(p,'w').write(s)"
fi
python seed.py
deactivate
cd ../frontend && npm install
echo "Setup complete. Run ./start.sh  (demo login: demo@example.com / demo123)"
