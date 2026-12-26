#!/bin/bash
# Run as root in a Debian 13 container, from the folder with these files. The same for an upgrade.
set -eo pipefail
O=/opt/catalogarr D=/var/lib/catalogarr
python3 -c "import PIL" 2>/dev/null || { apt-get update -qq; apt-get -y -qq -o DPkg::Lock::Timeout=300 install --no-install-recommends python3 python3-pil ca-certificates; }
id catalogarr >/dev/null 2>&1 || useradd --system --home-dir $D --no-create-home --shell /usr/sbin/nologin catalogarr
install -d -m 755 $O $O/web $O/fonts; install -d -m 755 -o catalogarr -g catalogarr $D
python3 -B -m unittest test_web test_programs test_users test_jellyfin test_coming test_covers test_search test_extras 2>&1 | tail -1
install -m 644 refresh.py web.py search.py extras.py programs.py jellyfin.py coming.py covers.py users.py title_requests.py critics.json $O/; install -m 644 web/* $O/web/; install -m 644 fonts/* $O/fonts/
install -m 644 catalogarr*.service catalogarr*.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable -q catalogarr catalogarr-refresh.timer
systemctl restart catalogarr catalogarr-refresh.timer
systemctl start --no-block catalogarr-refresh.service  # the lists fill up in the background
