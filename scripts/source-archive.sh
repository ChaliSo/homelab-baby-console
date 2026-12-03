#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${repo_root}"

version="$(tr -d '\n' < VERSION)"
revision="$(git rev-parse --verify HEAD)"
short_revision="$(git rev-parse --short=12 HEAD)"
output_dir="${repo_root}/dist"
archive="${output_dir}/homelab-baby-console-${version}-${short_revision}.tar.gz"

mkdir -p "${output_dir}"
git archive \
  --format=tar \
  --prefix="homelab-baby-console-${version}/" \
  "${revision}" |
  gzip -n -9 >"${archive}"

(
  cd "${output_dir}"
  shasum -a 256 "$(basename "${archive}")" >"$(basename "${archive}").sha256"
)
printf 'wrote %s\n' "${archive}"
