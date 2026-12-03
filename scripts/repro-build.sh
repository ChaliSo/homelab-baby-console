#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${repo_root}"

# shellcheck disable=SC1091
source build/versions.env

git_revision="$(git rev-parse --verify HEAD)"
source_date_epoch="${SOURCE_DATE_EPOCH:-$(git show -s --format=%ct HEAD)}"
image_namespace="${IMAGE_NAMESPACE:-local/homelab-baby-console}"

mkdir -p dist

common_args=(
  --load
  --platform "${TARGET_PLATFORM}"
  --provenance=false
  --sbom=false
  --build-arg "SOURCE_DATE_EPOCH=${source_date_epoch}"
  --label "org.opencontainers.image.version=${PROJECT_VERSION}"
  --label "org.opencontainers.image.revision=${git_revision}"
  --label "org.opencontainers.image.created=${source_date_epoch}"
  --label "org.opencontainers.image.source=git+local://${git_revision}"
)

docker buildx build \
  "${common_args[@]}" \
  --build-arg "BABYBUDDY_BASE_IMAGE=${BABYBUDDY_BASE_IMAGE}" \
  --build-arg "NODE_BASE_IMAGE=${NODE_BASE_IMAGE}" \
  --tag "${image_namespace}/babybuddy:${PROJECT_VERSION}" \
  --file babybuddy-custom/Dockerfile \
  babybuddy-custom

for service in bridge agent-runner; do
  dockerfile="wechat-ha-baby-bridge/deploy/docker/Dockerfile.${service}"
  [[ -f "${dockerfile}" ]] || dockerfile="wechat-ha-baby-bridge/deploy/docker/Dockerfile.agent-runner"
  docker buildx build \
    "${common_args[@]}" \
    --build-arg "UV_BASE_IMAGE=${UV_BASE_IMAGE}" \
    --tag "${image_namespace}/${service}:${PROJECT_VERSION}" \
    --file "${dockerfile}" \
    wechat-ha-baby-bridge
done

manifest="dist/build-manifest.txt"
{
  printf 'project_version=%s\n' "${PROJECT_VERSION}"
  printf 'git_revision=%s\n' "${git_revision}"
  printf 'source_date_epoch=%s\n' "${source_date_epoch}"
  printf 'target_platform=%s\n' "${TARGET_PLATFORM}"
  printf 'babybuddy_upstream_tag=%s\n' "${BABYBUDDY_UPSTREAM_TAG}"
  printf 'babybuddy_upstream_commit=%s\n' "${BABYBUDDY_UPSTREAM_COMMIT}"
  printf 'babybuddy_base=%s\n' "${BABYBUDDY_BASE_IMAGE}"
  printf 'node_base=%s\n' "${NODE_BASE_IMAGE}"
  printf 'uv_base=%s\n' "${UV_BASE_IMAGE}"
  for image in babybuddy bridge agent-runner; do
    ref="${image_namespace}/${image}:${PROJECT_VERSION}"
    printf '%s_id=%s\n' "${image}" "$(docker image inspect "${ref}" --format '{{.Id}}')"
    printf '%s_digests=%s\n' "${image}" "$(docker image inspect "${ref}" --format '{{json .RepoDigests}}')"
  done
} >"${manifest}"

(
  cd "$(dirname "${manifest}")"
  shasum -a 256 "$(basename "${manifest}")" >"$(basename "${manifest}").sha256"
)
printf 'wrote %s\n' "${manifest}"
