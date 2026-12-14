#!/bin/sh
# Update the Capimax BRX API without taking the platform down (Control Center G-06).
#  1. (root) git pull in /opt/capimax-brx — the checkout the API runs from.
#  2. (user capimax) install the requirements, check the project, apply the migrations and collect
#     the static files while the running workers keep serving the previous code. Migrations must be
#     additive (new tables / columns / backfills, never a removed or renamed column) so the code still
#     running keeps working until the reload; a migration that removes or renames is shipped in two
#     releases (stop using it, then remove it).
#  3. Graceful reload: gunicorn (SIGHUP) starts new workers on the new code and lets the old ones finish
#     the requests they are serving — no connection is refused. Needs the reload drop-in once:
#       install -D -m 644 capimax-api-reload.conf /etc/systemd/system/capimax-api.service.d/reload.conf
#       systemctl daemon-reload
#  4. Health check of the API; on failure, say so (roll back with: git -C /opt/capimax-brx checkout <old>
#     and run this script again with --no-pull).
# The settings read backend/.env themselves: the file is never sourced or printed here.
# Usage: capimax-deploy-backend.sh [--no-pull]
set -eu
REPO=/opt/capimax-brx
API=$REPO/backend
[ "${1:-}" = "--no-pull" ] || git -C "$REPO" pull --ff-only -q
COMMIT=$(git -C "$REPO" log --oneline -1)
su -s /bin/sh capimax -c "
  set -e
  cd $API
  .venv/bin/pip install -q -r requirements.txt
  .venv/bin/python manage.py check
  .venv/bin/python manage.py migrate --noinput
  .venv/bin/python manage.py collectstatic --noinput -v 0
"
systemctl reload capimax-api
sleep 3
code=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/api/properties/ || true)
[ "$code" = "200" ] || { echo "API health check failed (HTTP $code) after deploying $COMMIT" >&2; exit 1; }
echo "backend deployed without downtime: $COMMIT"
