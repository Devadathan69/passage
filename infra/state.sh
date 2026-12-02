#!/usr/bin/env bash
# Back up one quiesced stack or restore into a fresh Compose project.
set -euo pipefail
umask 077

fail() {
  printf '%s\n' "$*" >&2
  exit 1
}

[[ $# -ge 2 ]] || fail "Usage: $0 backup DEST.age | restore NEW_COMPOSE_PROJECT BACKUP.age"
operation=$1
repo_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
compose=(docker compose --project-directory "$repo_root" -f "$repo_root/compose.yaml")
case ${PASSAGE_STACK_MODE:-production} in
  production)
    compose+=(-f "$repo_root/compose.prod.yaml" --env-file "${PASSAGE_ENV_FILE:-$repo_root/.env.production}")
    ;;
  local)
    compose+=(--env-file "${PASSAGE_ENV_FILE:-$repo_root/.env.example}")
    ;;
  *) fail "PASSAGE_STACK_MODE must be production or local" ;;
esac

command -v age >/dev/null || fail "Install age on the host before running this command"
scratch=$(mktemp -d)
partial=
writers=()
cleanup() {
  local status=$?
  trap - EXIT
  if (( ${#writers[@]} > 0 )); then
    "${compose[@]}" start "${writers[@]}" >&2 || status=1
  fi
  if [[ -n $partial ]]; then
    rm -f -- "$partial"
  fi
  rm -rf -- "$scratch"
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

archive_volume() {
  local action=$1
  shift
  "$@" run --rm --no-deps -T \
    --volume "$repo_root/infra/artifact_archive.py:/tmp/passage-artifact-archive.py:ro" \
    api python /tmp/passage-artifact-archive.py "$action" /var/lib/passage/artifacts
}

case $operation in
  backup)
    [[ $# == 2 ]] || fail "Usage: $0 backup DEST.age"
    [[ -n ${PASSAGE_BACKUP_RECIPIENT:-} ]] || fail "Set PASSAGE_BACKUP_RECIPIENT to the age public key"
    [[ ! -e $2 && ! -L $2 ]] || fail "Backup destination already exists"
    running=$("${compose[@]}" ps --status running --services)
    for service in api worker mcp; do
      if [[ $'\n'$running$'\n' == *$'\n'"$service"$'\n'* ]]; then
        writers+=("$service")
      fi
    done
    if (( ${#writers[@]} > 0 )); then
      "${compose[@]}" stop "${writers[@]}" >&2
    fi
    "${compose[@]}" exec -T db sh -c 'exec pg_dump --format=custom --no-owner --no-privileges -U "$POSTGRES_USER" "$POSTGRES_DB"' \
      > "$scratch/postgres.dump"
    archive_volume backup "${compose[@]}" > "$scratch/artifacts.tar"
    partial=$(mktemp -- "$2.partial.XXXXXXXX")
    tar -C "$scratch" -cf - postgres.dump artifacts.tar |
      age --encrypt --recipient "$PASSAGE_BACKUP_RECIPIENT" > "$partial"
    ln -- "$partial" "$2"
    printf 'Saved encrypted backup to %s\n' "$2"
    ;;
  restore)
    [[ $# == 3 ]] || fail "Usage: $0 restore NEW_COMPOSE_PROJECT BACKUP.age"
    [[ $2 =~ ^[a-z0-9][a-z0-9_-]*$ ]] || fail "Use a valid new Compose project name"
    [[ -n ${PASSAGE_BACKUP_IDENTITY:-} && -r ${PASSAGE_BACKUP_IDENTITY:-} ]] ||
      fail "Set PASSAGE_BACKUP_IDENTITY to a readable age private-key file"
    active_project=$("${compose[@]}" config --format json |
      python3 -c 'import json, sys; print(json.load(sys.stdin)["name"])')
    [[ $2 != "$active_project" ]] || fail "Restore requires a different Compose project"
    for volume in "$2"_postgres "$2"_artifacts; do
      if docker volume inspect "$volume" >/dev/null 2>&1; then
        fail "Restore refuses existing volume $volume"
      fi
    done
    age --decrypt --identity "$PASSAGE_BACKUP_IDENTITY" "$3" > "$scratch/bundle.tar"
    tar -xOf "$scratch/bundle.tar" postgres.dump > "$scratch/postgres.dump"
    tar -xOf "$scratch/bundle.tar" artifacts.tar > "$scratch/artifacts.tar"
    restore_compose=("${compose[@]}" --project-name "$2")
    "${restore_compose[@]}" up -d --wait --wait-timeout 60 db >&2
    "${restore_compose[@]}" exec -T db sh -c 'exec pg_restore --no-owner --no-privileges --exit-on-error --single-transaction -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
      < "$scratch/postgres.dump"
    archive_volume restore "${restore_compose[@]}" < "$scratch/artifacts.tar"
    printf 'Restored %s into Compose project %s\n' "$3" "$2"
    ;;
  *) fail "Usage: $0 backup DEST.age | restore NEW_COMPOSE_PROJECT BACKUP.age" ;;
esac
