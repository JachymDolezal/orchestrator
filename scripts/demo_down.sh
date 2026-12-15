#!/usr/bin/env bash
# Stops the demo and removes what `docker compose up --build` created: the
# containers, the network, the images it built, and the volumes (the database
# and the identity signing key). It touches only the compose project
# "orchestrator-demo" (the `name:` in docker-compose.yml), lists what it will
# remove, and asks first.
#   --keep-data  keep the volumes, so the next `up` starts with the same data
#   -y           do not ask
# The database volume is also the one an orchestrator run on the host uses.
set -euo pipefail
cd "$(dirname "$0")/.."

PROJECT=orchestrator-demo
keep_data=false
assume_yes=false
for arg in "$@"; do
  case "$arg" in
    --keep-data) keep_data=true ;;
    -y)          assume_yes=true ;;
    *)           echo "usage: $0 [--keep-data] [-y]" >&2; exit 2 ;;
  esac
done

label="label=com.docker.compose.project=$PROJECT"
containers=$(docker ps -a --filter "$label" --format '{{.Names}}')
images=$(docker images --format '{{.Repository}}:{{.Tag}}' | grep "^$PROJECT-" || true)
volumes=""
$keep_data || volumes=$(docker volume ls --filter "$label" --format '{{.Name}}')

if [ -z "$containers$images$volumes" ]; then
  echo "Nothing to remove for project $PROJECT."
  exit 0
fi

echo "Project $PROJECT:"
[ -n "$containers" ] && printf '  container  %s\n' $containers
[ -n "$images" ]     && printf '  image      %s\n' $images
[ -n "$volumes" ]    && printf '  volume     %s  (data is lost)\n' $volumes
$keep_data && echo "  volumes are kept (--keep-data)"

if ! $assume_yes; then
  if [ ! -t 0 ]; then
    echo "Not a terminal: run again with -y to remove these." >&2
    exit 1
  fi
  read -r -p "Remove these? [y/N] " answer
  case "$answer" in y|Y|yes|YES) ;; *) echo "Nothing removed."; exit 0 ;; esac
fi

if $keep_data; then
  docker compose -p "$PROJECT" down --rmi local --remove-orphans
else
  docker compose -p "$PROJECT" down --volumes --rmi local --remove-orphans
fi
