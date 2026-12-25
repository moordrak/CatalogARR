#!/bin/bash
# Run as root in a Debian 13 container, from the folder with these files. The same for an upgrade.
set -eo pipefail
O=/opt/catalogarr D=/var/lib/catalogarr
command -v python3 >/dev/null || { apt-get update -qq; apt-get -y -qq -o DPkg::Lock::Timeout=300 install --no-install-recommends python3 ca-certificates; }
id catalogarr >/dev/null 2>&1 || useradd --system --home-dir $D --no-create-home --shell /usr/sbin/nologin catalogarr
install -d -m 755 $O $O/web; install -d -m 755 -o catalogarr -g catalogarr $D
python3 -B -m unittest test_web test_programs test_users 2>&1 | tail -1
install -m 644 refresh.py web.py programs.py users.py title_requests.py critics.json $O/; install -m 644 web/* $O/web/
install -m 644 catalogarr*.service catalogarr*.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable -q catalogarr catalogarr-refresh.timer
systemctl restart catalogarr catalogarr-refresh.timer
systemctl start catalogarr-refresh.service || echo "The lists were not refreshed. The next try is tomorrow, or now with: systemctl start catalogarr-refresh"
