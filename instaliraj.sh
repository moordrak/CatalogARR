#!/bin/bash
# Pokreće se kao root u Debian 13 kontejneru, iz mape s ovim datotekama. Isto za nadogradnju.
set -eo pipefail
O=/opt/imdb-lista D=/var/lib/imdb-lista
command -v python3 >/dev/null || { apt-get update -qq; apt-get -y -qq -o DPkg::Lock::Timeout=300 install --no-install-recommends python3 ca-certificates; }
id imdblista >/dev/null 2>&1 || useradd --system --home-dir $D --no-create-home --shell /usr/sbin/nologin imdblista
install -d -m 755 $O $O/web; install -d -m 755 -o imdblista -g imdblista $D
python3 -B -m unittest test_web test_programi test_korisnici 2>&1 | tail -1
install -m 644 osvjezi.py web.py programi.py korisnici.py zahtjevi.py kriticari.json $O/; install -m 644 web/* $O/web/
rm -f $O/web/filmovi.json
install -m 644 imdb-lista*.service imdb-lista*.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable -q imdb-lista imdb-lista-osvjezi.timer
systemctl restart imdb-lista imdb-lista-osvjezi.timer
systemctl start imdb-lista-osvjezi.service
