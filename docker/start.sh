#!/bin/sh
# The page runs all the time; the lists are refreshed in the background once they are older than 20 hours (a failed try is repeated in an hour).
[ -w /data ] || { echo "The data folder is not writable by user 1000."; exit 1; }
(
  while :; do
    { [ -n "$(find /data/titles.json -mmin -1200 2>/dev/null)" ] && ! grep -q '"partial": true' /data/titles.json; } || python /app/refresh.py /data || echo "The lists were not refreshed, trying again in an hour."
    python /app/search.py /data || echo "The search data was not downloaded, trying again tomorrow."  # new files once a week
    sleep 3600
  done
) &
exec python /app/web.py /data 8080
