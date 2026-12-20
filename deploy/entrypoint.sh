#!/usr/bin/env sh
set -e

if [ "${RUN_MIGRATIONS_ON_START:-true}" = "true" ] || [ "${RUN_MIGRATIONS_ON_START:-true}" = "True" ]; then
  python manage.py migrate --noinput
fi

if [ "${RUN_COLLECTSTATIC_ON_START:-true}" = "true" ] || [ "${RUN_COLLECTSTATIC_ON_START:-true}" = "True" ]; then
  python manage.py collectstatic --noinput
fi

exec "$@"
