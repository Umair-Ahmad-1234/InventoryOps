#!/usr/bin/env bash
set -euo pipefail

# Pull-based Continuous Deployment agent for InventoryOps on K3s.
# Checks Docker Hub image digests for backend & frontend `:latest` tags and
# triggers a verified Kubernetes rolling update ONLY when a digest changes.

NAMESPACE="${NAMESPACE:-inventoryops}"
DOCKERHUB_USER="${DOCKERHUB_USER:-umairahmad1248}"
STATE_DIR="${STATE_DIR:-/var/lib/inventoryops-deploy}"
LOCK_FILE="${LOCK_FILE:-/var/lock/inventoryops-deploy.lock}"
KUBECONFIG="${KUBECONFIG:-/etc/rancher/k3s/k3s.yaml}"
export KUBECONFIG

mkdir -p "${STATE_DIR}"

# Prevent concurrent executions
exec 9>"${LOCK_FILE}"
if ! flock -n 9; then
  echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') [INFO] Another deployment check is already running; skipping."
  exit 0
fi

log() {
  echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') [$1] $2"
}

get_remote_digest() {
  local repo="$1"
  local tag="${2:-latest}"
  local token
  token="$(curl -fsSL "https://auth.docker.io/token?service=registry.docker.io&scope=repository:${repo}:pull" | jq -r '.token // empty')"
  if [[ -z "${token}" ]]; then
    return 1
  fi

  local headers
  headers="$(curl -fsSIL \
    -H "Authorization: Bearer ${token}" \
    -H "Accept: application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.docker.distribution.manifest.v2+json, application/vnd.oci.image.manifest.v1+json" \
    "https://registry-1.docker.io/v2/${repo}/manifests/${tag}")"

  local digest
  digest="$(printf '%s\n' "${headers}" | awk -F': ' 'tolower($1)=="docker-content-digest" {gsub(/\r/, "", $2); print $2}' | tail -n 1)"
  if [[ -z "${digest}" ]]; then
    return 1
  fi
  printf '%s' "${digest}"
}

check_and_deploy() {
  local service_key="$1"
  local repo="$2"
  local deployment="$3"

  local state_file="${STATE_DIR}/${service_key}.digest"
  local prev_file="${STATE_DIR}/${service_key}.prev_digest"
  local history_file="${STATE_DIR}/history.log"

  local remote_digest
  if ! remote_digest="$(get_remote_digest "${repo}" "latest")"; then
    log "ERROR" "Failed to fetch Docker Hub digest for ${repo}:latest"
    return 1
  fi

  local current_digest=""
  if [[ -f "${state_file}" ]]; then
    current_digest="$(cat "${state_file}")"
  fi

  if [[ "${remote_digest}" == "${current_digest}" ]]; then
    log "INFO" "${deployment}: up to date (${remote_digest:0:19}...)"
    return 0
  fi

  log "INFO" "${deployment}: new image digest detected (old=${current_digest:-none} -> new=${remote_digest})"

  if [[ -n "${current_digest}" ]]; then
    printf '%s' "${current_digest}" > "${prev_file}"
  fi

  local ts
  ts="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
  local patch_payload
  patch_payload="{\"spec\":{\"template\":{\"metadata\":{\"annotations\":{\"inventoryops.io/image-digest\":\"${remote_digest}\",\"inventoryops.io/deployed-at\":\"${ts}\"}}}}}"

  if ! kubectl patch deployment "${deployment}" -n "${NAMESPACE}" --type=merge -p "${patch_payload}" >/dev/null; then
    log "ERROR" "${deployment}: failed to patch deployment"
    return 1
  fi

  log "INFO" "${deployment}: waiting for rolling update to complete..."
  if kubectl rollout status "deployment/${deployment}" -n "${NAMESPACE}" --timeout=180s; then
    local ready_replicas
    ready_replicas="$(kubectl get deployment "${deployment}" -n "${NAMESPACE}" -o jsonpath='{.status.readyReplicas}')"
    local desired_replicas
    desired_replicas="$(kubectl get deployment "${deployment}" -n "${NAMESPACE}" -o jsonpath='{.spec.replicas}')"
    if [[ "${ready_replicas:-0}" -ge "${desired_replicas:-1}" ]]; then
      printf '%s' "${remote_digest}" > "${state_file}"
      echo "${ts} SUCCESS ${deployment} ${repo}:latest ${remote_digest}" >> "${history_file}"
      log "INFO" "${deployment}: rollout succeeded (${ready_replicas}/${desired_replicas} ready), recorded digest ${remote_digest}"
      return 0
    fi
  fi

  log "ERROR" "${deployment}: rollout failed! Inspecting pods and events (previous digest preserved in ${prev_file})."
  echo "${ts} FAILED ${deployment} ${repo}:latest ${remote_digest}" >> "${history_file}"
  kubectl get pods -n "${NAMESPACE}" -l "app=${deployment}" -o wide || true
  kubectl get events -n "${NAMESPACE}" --sort-by='.lastTimestamp' | tail -n 15 || true
  kubectl logs "deployment/${deployment}" -n "${NAMESPACE}" --tail=30 || true
  return 1
}

overall_rc=0
check_and_deploy "backend"  "${DOCKERHUB_USER}/inventoryops-backend"  "inventoryops-backend"  || overall_rc=1
check_and_deploy "frontend" "${DOCKERHUB_USER}/inventoryops-frontend" "inventoryops-frontend" || overall_rc=1

exit "${overall_rc}"
