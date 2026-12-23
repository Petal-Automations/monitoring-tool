#!/bin/bash
# Puts WorkPulse on a new Ubuntu or Debian server, for a trial. docs/ONLINE_SERVER.md explains it.
#
#   curl -fsSL https://raw.githubusercontent.com/Petal-Automations/monitoring-tool/main/scripts/install-server.sh | sudo bash
#   ... | sudo bash -s -- workpulse.example.com      with a domain name of your own
#
# Run it again to get the newest version. The address, the passwords and all data stay.
set -euo pipefail

SOURCE="${WORKPULSE_SOURCE:-https://github.com/Petal-Automations/monitoring-tool.git}"
BRANCH="${WORKPULSE_BRANCH:-main}"
FOLDER=/opt/workpulse
IMAGES=ghcr.io/petal-automations/monitoring-tool

say() { printf '\n%s\n' "$*"; }
stop() { printf '\nStopped: %s\n' "$*" >&2; exit 1; }

value() { sed -n "s/^$1=//p" .env | tail -n 1; }

remember() {
  local rest
  rest="$(grep -v "^$1=" .env || true)"
  # Named here, because the default rights of a folder can overrule umask.
  install -m 600 /dev/null .env.new
  printf '%s\n%s=%s\n' "$rest" "$1" "$2" > .env.new
  mv .env.new .env
}

is_published() {
  local name
  for name in backend web; do
    docker image inspect "$IMAGES/$name:$1" > /dev/null 2>&1 ||
      docker manifest inspect "$IMAGES/$name:$1" > /dev/null 2>&1 || return 1
  done
}

# The newest commit whose checks passed, because only those have images.
newest_version() {
  local commit
  for commit in $(git rev-list --first-parent -n 30 "origin/$BRANCH"); do
    git cat-file -e "$commit:compose.server.yaml" 2> /dev/null || break
    if is_published "$commit"; then echo "$commit"; return; fi
  done
}

# Without a domain name: sslip.io answers for every name that contains an address of the internet.
address_without_domain() {
  local ip
  ip="$(curl -4fsS --max-time 10 https://api.ipify.org || curl -4fsS --max-time 10 https://ifconfig.me/ip)" ||
    stop "The public address of this server could not be found. Run this again with a domain name."
  [[ "$ip" =~ ^[0-9]+(\.[0-9]+){3}$ ]] || stop "This server has no public IPv4 address. Run this again with a domain name."
  echo "${ip//./-}.sslip.io"
}

install_tools() {
  if ! command -v git > /dev/null || ! command -v curl > /dev/null || ! command -v openssl > /dev/null || ! command -v ss > /dev/null; then
    apt-get update -qq
    DEBIAN_FRONTEND=noninteractive apt-get install -y -qq git curl openssl iproute2 ca-certificates > /dev/null
  fi
}

# A server that already does something else keeps doing it: this stops before it starts anything.
refuse_busy_ports() {
  local port user
  if command -v docker > /dev/null && [ -n "$(docker ps -q --filter name=^workpulse-entrance-1$ 2> /dev/null)" ]; then return; fi
  for port in 80 443 8025; do
    user="$(ss -Hltnp "sport = :$port" | sed -n 's/.*users:(("\([^"]*\)".*/\1/p' | head -n 1)"
    [ -z "$user" ] || stop "Port $port of this server is already used by '$user', perhaps for another website.
WorkPulse was not installed. It needs the ports 80, 443 and 8025 for itself, so use another server."
  done
}

install_docker() {
  if ! command -v docker > /dev/null; then
    say "Installing Docker on this server ..."
    # Keeps the logs of the programs from filling the disk.
    mkdir -p /etc/docker
    [ -e /etc/docker/daemon.json ] || echo '{ "log-driver": "local" }' > /etc/docker/daemon.json
    curl -fsSL https://get.docker.com | sh > /dev/null
  fi
  docker compose version > /dev/null 2>&1 || stop "This Docker has no Compose. Use a new server, or install the Compose plugin."
}

# WorkPulse sends email only over an encrypted connection, also to the mail catcher next to it.
make_mail_certificate() {
  mkdir -p server
  if [ ! -e server/mail.crt ]; then
    (umask 077 && openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 3650 \
      -subj /CN=mailpit -addext subjectAltName=DNS:mailpit \
      -keyout server/mail.key -out server/mail.crt 2> /dev/null)
  fi
  cat /etc/ssl/certs/ca-certificates.crt server/mail.crt > server/ca.crt
  chmod 644 server/ca.crt
}

wait_for_address() {
  local more=()
  # Nobody can certify this name. Only the tests use it.
  [ "$1" != localhost ] || more=(--insecure)
  for _ in $(seq 36); do
    if curl -fsS "${more[@]}" --max-time 10 -o /dev/null "https://$1/login" 2> /dev/null; then return; fi
    sleep 5
  done
  return 1
}

main() {
  [ "$(id -u)" = 0 ] || stop "Run this as the administrator, with sudo."
  command -v apt-get > /dev/null || stop "This needs a server with Ubuntu or Debian."
  [ "$(awk '/^MemTotal/ { print $2 }' /proc/meminfo)" -gt 3400000 ] || stop "This server has less than 4 GB of memory."
  local wanted="${1:-}" address version password
  [[ -z "$wanted" || "$wanted" = localhost || "$wanted" =~ ^[a-z0-9-]+(\.[a-z0-9-]+)+$ ]] ||
    stop "'$wanted' is not a domain name. Write it like workpulse.example.com, without https://"

  install_tools
  refuse_busy_ports
  install_docker

  if [ ! -d "$FOLDER/.git" ]; then git clone -q "$SOURCE" "$FOLDER"; fi
  # Only the administrator looks into this folder. It holds every password and key.
  chmod 700 "$FOLDER"
  cd "$FOLDER"
  git fetch -q origin "$BRANCH:refs/remotes/origin/$BRANCH"
  version="$(newest_version)"
  [ -n "$version" ] || stop "No finished version was found. After a change, it takes about 40 minutes. Try again later."
  git checkout -q --detach "$version"

  ./scripts/setup-env.sh > /dev/null
  address="${wanted:-$(value WP_ADDRESS)}"
  address="${address:-$(address_without_domain)}"
  password="$(value WP_MAIL_PASSWORD)"
  password="${password:-$(openssl rand -hex 12)}"
  remember WP_ADDRESS "$address"
  remember WP_MAIL_PASSWORD "$password"
  remember WP_VERSION "$version"
  # So that every docker compose command in this folder means this system.
  remember COMPOSE_FILE compose.yaml:compose.server.yaml
  make_mail_certificate

  say "Starting WorkPulse. The first time, this takes a few minutes ..."
  docker compose pull -q --policy missing
  docker compose up -d --wait --remove-orphans --quiet-pull ||
    stop "A program did not start. To see why: cd $FOLDER && docker compose logs --tail 50"

  say "Waiting for the secure address ..."
  wait_for_address "$address" || stop "WorkPulse runs, but https://$address does not answer yet.
- The name must point to this server. It points to: $(getent ahostsv4 "$address" | awk 'NR == 1 { print $1 }')
- The firewall of your provider must let in the ports 80, 443 and 8025.
- To see what is wrong: cd $FOLDER && docker compose logs --tail 30 entrance
Then run the same command again."

  cat << END

WorkPulse is ready.

  Dashboard:  https://$address

  Emails:     https://$address:8025
  User name:  mail
  Password:   $password

1. Open the dashboard and create your organization.
2. Open Emails, sign in with the name and password above, and click the link in the message.
3. Sign in on the dashboard.

Use test data only. Keep the password to yourself: whoever has it can read every email of this server.
END
}

# At the very end, so that half a download does nothing.
main "$@"
