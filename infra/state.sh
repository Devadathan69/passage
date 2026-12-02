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


manifest() {
  "$@" exec -T db sh -c 'exec psql -X -qAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" "$POSTGRES_DB"' <<'SQL'
SELECT COALESCE(jsonb_agg(DISTINCT jsonb_build_object(
  'digest', payload->>'sha256', 'size', (payload->>'size_bytes')::bigint
)), '[]'::jsonb)
FROM artifacts;
SQL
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
    manifest "${compose[@]}" > "$scratch/manifest.json"
    archive_volume backup "${compose[@]}" < "$scratch/manifest.json" > "$scratch/artifacts.tar"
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
    volumes=$(docker volume ls --format '{{.Name}}')
    for volume in "$2"_postgres "$2"_artifacts; do
      if [[ $'\n'$volumes$'\n' == *$'\n'"$volume"$'\n'* ]]; then
        fail "Restore refuses existing volume $volume"
      fi
    done
    existing=$(docker container ls -aq --filter "label=com.docker.compose.project=$2")
    [[ -z $existing ]] || fail "Restore requires a fresh Compose project"
    age --decrypt --identity "$PASSAGE_BACKUP_IDENTITY" "$3" > "$scratch/bundle.tar"
    tar -xOf "$scratch/bundle.tar" postgres.dump > "$scratch/postgres.dump"
    tar -xOf "$scratch/bundle.tar" artifacts.tar > "$scratch/artifacts.tar"
    restore_compose=("${compose[@]}" --project-name "$2")
    "${restore_compose[@]}" up -d --wait --wait-timeout 60 db >&2
    "${restore_compose[@]}" exec -T db sh -c 'exec pg_restore --no-owner --no-privileges --exit-on-error --single-transaction -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
      < "$scratch/postgres.dump"
    archive_volume restore "${restore_compose[@]}" < "$scratch/artifacts.tar"
    manifest "${restore_compose[@]}" > "$scratch/manifest.json"
    archive_volume verify "${restore_compose[@]}" < "$scratch/manifest.json"
    printf 'Restored %s into Compose project %s\n' "$3" "$2"
    ;;
  *) fail "Usage: $0 backup DEST.age | restore NEW_COMPOSE_PROJECT BACKUP.age" ;;
esac
