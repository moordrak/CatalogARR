#!/usr/bin/env bash
# CatalogARR: creates an LXC container on Proxmox VE and installs the page in it, in the style of the community scripts.
# bash -c "$(curl -fsSL https://raw.githubusercontent.com/moordrak/CatalogARR/main/proxmox/catalogarr.sh)"
# Without the menu: mode=default var_ctid=120 var_vlan=10 ... bash -c "..."
set -Eeuo pipefail
export LC_ALL=C.UTF-8

APP="CatalogARR"
REPO="${var_repo:-moordrak/CatalogARR}" BRANCH="${var_branch:-main}"
CTID="${var_ctid:-}" HN="${var_hostname:-catalogarr}" CPU="${var_cpu:-1}" RAM="${var_ram:-512}" DISK="${var_disk:-4}"
BRG="${var_brg:-}" VLAN="${var_vlan:-}" NET="${var_net:-dhcp}" GATE="${var_gateway:-}" NS="${var_ns:-}" ONBOOT="${var_onboot:-1}"
STORE="${var_container_storage:-}" TSTORE="${var_template_storage:-}"
MODE="${mode:-}" PASS="" CREATED="" SPIN=""
LOG=$(mktemp /tmp/catalogarr-install.XXXXXX.log)

YW=$'\033[33m' BL=$'\033[36m' RD=$'\033[31m' GN=$'\033[1;92m' DM=$'\033[2m' CL=$'\033[m' BFR=$'\r\033[K'

header() {
  [[ -t 1 ]] && clear
  printf '%s' "$BL"
  cat <<'LOGO'
   ______      __        __            ___    ____  ____
  / ____/___ _/ /_____ _/ /___  ____ _/   |  / __ \/ __ \
 / /   / __ `/ __/ __ `/ / __ \/ __ `/ /| | / /_/ / /_/ /
/ /___/ /_/ / /_/ /_/ / / /_/ / /_/ / ___ |/ _, _/ _, _/
\____/\__,_/\__/\__,_/_/\____/\__, /_/  |_/_/ |_/_/ |_|
                             /____/
LOGO
  printf '%s\n' "$CL"
}
stop_spin() { if [[ -n $SPIN ]]; then kill "$SPIN" 2>/dev/null || true; wait "$SPIN" 2>/dev/null || true; SPIN=""; printf '%s\033[?25h' "$BFR"; fi; }
msg_info() {
  stop_spin
  if [[ -t 1 ]]; then
    (trap - ERR EXIT; while :; do for c in ⠋ ⠙ ⠹ ⠸ ⠼ ⠴ ⠦ ⠧ ⠇ ⠏; do printf '%s\033[?25l  %s%s %s%s' "$BFR" "$YW" "$c" "$1" "$CL"; sleep 0.1; done; done) &
    SPIN=$!
  else echo "  ... $1"; fi
}
msg_ok() { stop_spin; echo "  ${GN}✔${CL} $1"; }
msg_error() { stop_spin; echo "  ${RD}✖ $1${CL}" >&2; }
die() { trap - ERR; msg_error "$1"; remove_failed; exit 1; }
box() { whiptail --backtitle "$APP for Proxmox VE" "$@" 3>&1 1>&2 2>&3; }
cancelled() { stop_spin; echo "  Cancelled. Nothing was created."; exit 0; }

# removes only the container created by this run, and only after a yes
remove_failed() {
  echo "  ${DM}Details: $LOG${CL}" >&2
  [[ -n $CREATED ]] || return 0
  if [[ -t 0 ]] && box --title "Installation failed" --yesno "Remove the unfinished container $CREATED?" 9 58; then
    pct stop "$CREATED" >>"$LOG" 2>&1 || true
    if pct destroy "$CREATED" --purge >>"$LOG" 2>&1; then echo "  Container $CREATED has been removed." >&2; else echo "  Container $CREATED could not be removed." >&2; fi
  else echo "  Container $CREATED was left as it is." >&2; fi
}
on_error() { local c=$? l=$1; trap - ERR; msg_error "Something went wrong (line $l, code $c)."; tail -n 5 "$LOG" >&2 || true; remove_failed; exit "$c"; }
trap 'on_error $LINENO' ERR
trap stop_spin EXIT
trap 'trap - ERR; stop_spin; echo; remove_failed; exit 130' INT TERM

free_id() { [[ $1 =~ ^[1-9][0-9]{2,8}$ ]] && pvesh get /cluster/nextid --vmid "$1" >/dev/null 2>&1; }
valid_ip() { local o; [[ $1 =~ ^([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})$ ]] || return 1; for o in "${BASH_REMATCH[@]:1}"; do ((10#$o <= 255)) || return 1; done; }
valid_cidr() { [[ $1 =~ ^(.+)/([0-9]{1,2})$ ]] && ((10#${BASH_REMATCH[2]} >= 1 && 10#${BASH_REMATCH[2]} <= 32)) && valid_ip "${BASH_REMATCH[1]}"; }
valid_vlan() { [[ -z $1 ]] || { [[ $1 =~ ^[0-9]{1,4}$ ]] && ((10#$1 >= 1 && 10#$1 <= 4094)); }; }
valid_host() { [[ $1 =~ ^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$ ]]; }
number() { [[ $1 =~ ^[0-9]{1,7}$ ]] && ((10#$1 >= $2)); }
bridges() { local b; for b in /sys/class/net/*/bridge; do [[ -e $b ]] && basename "$(dirname "$b")"; done | grep -E '^vmbr' || true; }

# asks until the answer is valid: variable, title, question, error message, check...
ask() {
  local -n out=$1; local title=$2 text=$3 bad=$4 v; shift 4
  v=$out
  while :; do
    v=$(box --title "$title" --inputbox "$text" 10 62 "$v") || cancelled
    if "$@" "$v"; then out=$v; return 0; fi
    box --title "$title" --msgbox "$bad" 9 62 || true
  done
}
# picks a storage; does not ask when there is only one
pick_storage() {
  local -n chosen=$1; local kind=$2 title=$3 name type free items=()
  while read -r name type free; do items+=("$name" "$(printf '%-8s %6s GB free' "$type" "$((free / 1048576))")"); done < <(pvesm status --content "$kind" 2>>"$LOG" | awk 'NR > 1 && $3 == "active" {print $1, $2, $6}')
  ((${#items[@]})) || die "There is no active storage for: $title."
  if [[ -n $chosen ]]; then
    local i; for ((i = 0; i < ${#items[@]}; i += 2)); do [[ ${items[i]} == "$chosen" ]] && return 0; done
    die "Storage $chosen cannot be used for: $title."
  fi
  if ((${#items[@]} == 2)) || [[ ! -t 0 ]]; then chosen=${items[0]}; return 0; fi
  chosen=$(box --title "$title" --menu "Choose the storage" 17 62 8 "${items[@]}") || cancelled
}

check_host() {
  [[ $EUID -eq 0 ]] || die "Run this as root in the Proxmox shell."
  command -v pveversion >/dev/null && command -v pct >/dev/null || die "This script runs on a Proxmox VE host."
  local v; v=$(pveversion | sed -E 's#^pve-manager/([0-9]+).*#\1#')
  [[ $v =~ ^[0-9]+$ ]] && ((v >= 8)) || die "Proxmox VE 8 or newer is needed."
}
advanced() {
  local l b items=()
  ask CTID "Container ID" "ID of the new container" "This ID is not valid or is already in use." free_id
  ask HN "Hostname" "Name of the container" "Use only letters, digits and hyphens." valid_host
  ask CPU "CPU" "Number of cores" "Enter a number, at least 1." at_least_1
  ask RAM "Memory" "Memory in MB (at least 512)" "Enter a number, at least 512." at_least_512
  ask DISK "Disk" "Disk size in GB (at least 2)" "Enter a number, at least 2." at_least_2
  for b in $(bridges); do items+=("$b" " "); done
  if ((${#items[@]} > 2)); then BRG=$(box --title "Network bridge" --default-item "$BRG" --menu "Choose the bridge" 16 50 7 "${items[@]}") || cancelled; fi
  ask VLAN "VLAN" "VLAN tag (leave empty for none)" "Enter a number from 1 to 4094, or leave it empty." valid_vlan
  l=$(box --title "IP address" --menu "How does the container get its address?" 12 58 2 dhcp "Automatic (DHCP)" static "Enter it myself") || cancelled
  if [[ $l == static ]]; then
    [[ $NET == dhcp ]] && NET=""
    ask NET "IP address" "Address with the prefix, for example 192.0.2.50/24" "This address is not valid. Example: 192.0.2.50/24" valid_cidr
    ask GATE "Gateway" "Address of the router" "This address is not valid." valid_ip
  else NET=dhcp GATE=""; fi
  ask NS "DNS server" "DNS server (leave empty to use the one from the host)" "This address is not valid." valid_ip_or_empty
  while :; do
    PASS=$(box --title "Root password" --passwordbox "Root password of the container.\nLeave it empty to enter only with: pct enter" 11 62) || cancelled
    [[ -z $PASS ]] && break
    if ((${#PASS} < 5)); then box --title "Root password" --msgbox "The password must have at least 5 characters." 8 58 || true; continue; fi
    l=$(box --title "Root password" --passwordbox "Repeat the password" 9 62) || cancelled
    [[ $l == "$PASS" ]] && break
    box --title "Root password" --msgbox "The passwords are not the same." 8 58 || true
  done
  if box --title "Start at boot" --yesno "Start the container together with the host?" 8 58; then ONBOOT=1; else ONBOOT=0; fi
}
at_least_1() { number "$1" 1; }
at_least_2() { number "$1" 2; }
at_least_512() { number "$1" 512; }
valid_ip_or_empty() { [[ -z $1 ]] || valid_ip "$1"; }

settings() {
  local b
  [[ -n $CTID ]] || CTID=$(pvesh get /cluster/nextid)
  if [[ -z $BRG ]]; then b=$(bridges); [[ -n $b ]] || die "There is no network bridge (vmbr) on this host."; BRG=${b%%$'\n'*}; fi
  if [[ -z $MODE ]]; then
    [[ -t 0 ]] || die "Run this in a terminal, or set mode=default."
    MODE=$(box --title "$APP LXC" --menu "This creates a new container with $APP.\n\nDefault: $CPU core, $RAM MB memory, $DISK GB disk, DHCP on $BRG" 16 66 3 default "Default install" advanced "Advanced install, choose everything" exit "Exit") || cancelled
  fi
  case $MODE in default) ;; advanced) advanced ;; exit) cancelled ;; *) die "Unknown mode: $MODE." ;; esac
  # values can also come from var_*, so they are checked here too
  free_id "$CTID" || die "Container ID $CTID is not valid or is already in use."
  valid_host "$HN" || die "The hostname is not valid."
  at_least_1 "$CPU" && at_least_512 "$RAM" && at_least_2 "$DISK" || die "CPU, memory or disk is not valid."
  grep -qxF "$BRG" <<<"$(bridges)" || die "There is no bridge $BRG."
  valid_vlan "$VLAN" || die "The VLAN is not valid."
  if [[ $NET != dhcp ]]; then valid_cidr "$NET" && valid_ip "$GATE" || die "The IP address or gateway is not valid."; fi
  valid_ip_or_empty "$NS" || die "The DNS server is not valid."
  pick_storage STORE rootdir "Container storage"
  pick_storage TSTORE vztmpl "Template storage"
}
summary() {
  local s boot=no
  if [[ $ONBOOT == 1 ]]; then boot=yes; fi
  s="  Container ID   $CTID\n  Hostname       $HN\n  CPU, memory    $CPU, $RAM MB\n  Disk           $DISK GB on $STORE\n  Network        $BRG${VLAN:+, VLAN $VLAN}\n  IP address     $NET${GATE:+, gateway $GATE}\n  Start at boot  $boot"
  if [[ -t 0 && -z ${mode:-} ]]; then box --title "Ready to create" --yes-button "Create" --no-button "Cancel" --yesno "$s" 15 62 || cancelled; fi
  echo -e "$s\n"
}

create() {
  local t file arch; arch=$(dpkg --print-architecture)
  msg_info "Looking for the Debian 13 template"
  pveam update >>"$LOG" 2>&1 || true
  t=$(pveam available --section system 2>>"$LOG" | awk -v a="_$arch.tar" '$2 ~ /^debian-13-standard_/ && index($2, a) {print $2}' | sort -V | tail -n 1)
  file=$(pveam list "$TSTORE" 2>>"$LOG" | awk -v a="_$arch.tar" '$1 ~ /debian-13-standard_/ && index($1, a) {print $1}' | sort -V | tail -n 1)
  if [[ -n $t && $file != *"/$t" ]]; then
    msg_info "Downloading $t"
    pveam download "$TSTORE" "$t" >>"$LOG" 2>&1 || die "The Debian template could not be downloaded."
    file="$TSTORE:vztmpl/$t"
  fi
  [[ -n $file ]] || die "The Debian 13 template was not found."
  msg_ok "Template: ${file##*/}"

  local net="name=eth0,bridge=$BRG,ip=$NET" args=()
  [[ -n $GATE ]] && net+=",gw=$GATE"
  [[ -n $VLAN ]] && net+=",tag=$VLAN"
  [[ -n $NS ]] && args+=(--nameserver "$NS")
  msg_info "Creating container $CTID"
  pct create "$CTID" "$file" --hostname "$HN" --cores "$CPU" --memory "$RAM" --swap 256 --rootfs "$STORE:$DISK" --net0 "$net" \
    --arch "$arch" --unprivileged 1 --features nesting=1 --onboot "$ONBOOT" --ostype debian --timezone host --tags catalogarr \
    --description "CatalogARR: https://github.com/$REPO" "${args[@]}" >>"$LOG" 2>&1 || die "The container could not be created: $(tail -n 1 "$LOG")"
  CREATED=$CTID
  msg_ok "Container $CTID created"
  msg_info "Starting the container"
  pct start "$CTID" >>"$LOG" 2>&1
  if [[ -n $PASS ]]; then printf 'root:%s\n' "$PASS" | pct exec "$CTID" -- chpasswd >>"$LOG" 2>&1; fi
  local i
  for ((i = 0; i < 40; i++)); do pct exec "$CTID" -- getent ahostsv4 github.com >/dev/null 2>&1 && break; sleep 1; done
  ((i < 40)) || die "The container has no internet connection. Check the bridge, VLAN, IP address and DNS."
  msg_ok "Container has started and is online"
}
install_app() {
  msg_info "Installing Python"
  pct exec "$CTID" -- bash -c 'export DEBIAN_FRONTEND=noninteractive; apt-get update -qq && apt-get install -y -qq --no-install-recommends python3 ca-certificates curl' >>"$LOG" 2>&1
  msg_ok "Python installed"
  msg_info "Installing $APP"
  curl -fsSL --retry 3 "https://raw.githubusercontent.com/$REPO/$BRANCH/proxmox/update.sh" 2>>"$LOG" | pct exec "$CTID" -- bash -c 'cat > /root/update.sh' >>"$LOG" 2>&1
  pct exec "$CTID" -- env CATALOGARR_REPO="$REPO" CATALOGARR_BRANCH="$BRANCH" bash /root/update.sh >>"$LOG" 2>&1
  pct exec "$CTID" -- rm /root/update.sh
  pct exec "$CTID" -- systemctl is-active --quiet catalogarr || die "$APP did not start."
  msg_ok "$APP installed"
  msg_info "Downloading the first lists (about a minute)"
  local i
  for ((i = 0; i < 180; i++)); do pct exec "$CTID" -- test -s /var/lib/catalogarr/titles.json && break; sleep 1; done
  if ((i < 180)); then msg_ok "First lists downloaded, the rest arrives in the background"; else stop_spin; fi
}
finish() {
  local ip lists
  ip=$(pct exec "$CTID" -- hostname -I | awk '{print $1}')
  lists=$(pct exec "$CTID" -- test -s /var/lib/catalogarr/titles.json && echo yes || true)
  CREATED=""
  [[ -n $lists ]] || echo "  ${YW}The lists are not here yet. See why with: pct exec $CTID -- journalctl -u catalogarr-refresh${CL}"
  echo
  echo "  ${GN}$APP is ready:${CL} ${BL}http://$ip${CL}"
  echo "  ${YW}Open it now and create the first account. Whoever creates it becomes the administrator.${CL}"
  echo "  ${DM}To upgrade later: pct exec $CTID -- update${CL}"
  rm -f "$LOG"
}

header
check_host
settings
summary
create
install_app
finish
