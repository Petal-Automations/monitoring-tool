#!/bin/sh
# Installs a version, or changes to it: scripts/deploy.sh <namespace> <version> <values file> [helm options]
# Works in the cluster of KUBECONFIG. If the new version does not start, the one before comes back.
set -eu
namespace="${1:?namespace}" version="${2:?version}" values="${3:?values file}"
shift 3
chart="$(dirname "$0")/../infrastructure/helm/workpulse"

# The number of the version that runs now, or nothing.
before="$(helm -n "$namespace" history workpulse --max 50 -o json 2>/dev/null |
  tr '{' '\n' | grep '"status":"deployed"' | tail -n 1 | sed 's/.*"revision":\([0-9]*\).*/\1/' || true)"

if helm upgrade --install workpulse "$chart" -n "$namespace" -f "$values" --set-string "image.tag=$version" \
  --wait --timeout "${DEPLOY_TIMEOUT:-15m}" "$@"; then
  echo "$version runs."
  exit 0
fi
if [ -n "${GITHUB_ACTIONS:-}" ]; then
  # Everybody can read that log, and messages of the database name its address.
  echo "Look at it with: kubectl -n $namespace logs job/workpulse-migrate" >&2
else
  kubectl -n "$namespace" get pods >&2 || true
  kubectl -n "$namespace" logs job/workpulse-migrate --tail 30 >&2 || true
fi
if [ -n "$before" ]; then
  helm -n "$namespace" rollback workpulse "$before" --wait --timeout "${DEPLOY_TIMEOUT:-15m}" >&2
  echo "$version failed. Revision $before is running again." >&2
else
  echo "$version failed, and there is no earlier version." >&2
fi
exit 1
