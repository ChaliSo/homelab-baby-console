#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${repo_root}"

# shellcheck disable=SC1091
source build/versions.env

fail() {
  printf 'baseline verification failed: %s\n' "$*" >&2
  exit 1
}

[[ -f LICENSE ]] || fail "root LICENSE is missing"
[[ -f babybuddy-custom/LICENSE ]] || fail "Baby Buddy upstream LICENSE is missing"
[[ -f THIRD_PARTY_NOTICES.md ]] || fail "third-party notices are missing"
[[ -f babybuddy-custom/package-lock.json ]] || fail "Baby Buddy npm lock is missing"
[[ -f babybuddy-custom/requirements.txt ]] || fail "Baby Buddy Python lock is missing"
[[ -f wechat-ha-baby-bridge/uv.lock ]] || fail "Bridge uv lock is missing"
[[ "$(tr -d '\n' < VERSION)" == "${PROJECT_VERSION}" ]] || fail "VERSION and build lock disagree"
[[ "${TARGET_PLATFORM}" == "linux/amd64" ]] || fail "release platform must be linux/amd64"
[[ "${BABYBUDDY_UPSTREAM_TAG}" == "v2.9.2" ]] || fail "unexpected Baby Buddy upstream tag"
[[ "${BABYBUDDY_UPSTREAM_COMMIT}" == "a1f78d07bb0fd7089ddf527b565500d3f9d55314" ]] ||
  fail "unexpected Baby Buddy upstream commit"

if [[ -d babybuddy-custom/.git ]]; then
  fail "nested Baby Buddy Git metadata would create a non-reproducible gitlink"
fi

if grep -R --line-number --include='Dockerfile*' -E 'FROM[[:space:]]+[^#[:space:]]+:latest([[:space:]]|$)' \
  babybuddy-custom wechat-ha-baby-bridge; then
  fail "Dockerfiles may not use latest"
fi

for image in "${BABYBUDDY_BASE_IMAGE}" "${NODE_BASE_IMAGE}" "${UV_BASE_IMAGE}"; do
  [[ "${image}" != *":latest" ]] || fail "mutable image tag: ${image}"
  [[ "${image}" =~ ^[^[:space:]@]+(:[^[:space:]@]+)?@sha256:[0-9a-f]{64}$ ]] ||
    fail "base image is not pinned by an immutable sha256 digest: ${image}"
done

node <<'NODE'
const fs = require("fs");
const pkg = JSON.parse(fs.readFileSync("babybuddy-custom/package.json", "utf8"));
const lock = JSON.parse(fs.readFileSync("babybuddy-custom/package-lock.json", "utf8"));
const root = lock.packages?.[""] ?? {};
for (const field of ["dependencies", "devDependencies"]) {
  if (JSON.stringify(pkg[field] ?? {}) !== JSON.stringify(root[field] ?? {})) {
    throw new Error(`${field} differs between package.json and package-lock.json`);
  }
}
NODE

if ! awk '
  /^[[:space:]]*($|#|-[[:alpha:]][[:space:]]|--)/ { next }
  $0 !~ /==/ { print FNR ":" $0; bad=1 }
  END { exit bad }
' babybuddy-custom/requirements.txt; then
  fail "Baby Buddy requirements.txt contains a dependency without an exact pin"
fi

python3 <<'PY'
import pathlib
import tomllib

root = pathlib.Path("wechat-ha-baby-bridge")
project = tomllib.loads((root / "pyproject.toml").read_text())
lock = tomllib.loads((root / "uv.lock").read_text())
package = next(
    item for item in lock["package"] if item["name"] == project["project"]["name"]
)

def locked_requirement(item: dict[str, object]) -> str:
    extras = item.get("extras", [])
    suffix = f"[{','.join(extras)}]" if extras else ""
    return f"{item['name']}{suffix}{item.get('specifier', '')}"

locked_runtime = {
    locked_requirement(item) for item in package["metadata"]["requires-dist"]
}
declared_runtime = set(project["project"]["dependencies"])
if locked_runtime != declared_runtime:
    raise SystemExit("runtime dependencies differ between pyproject.toml and uv.lock")

locked_dev = {
    locked_requirement(item)
    for item in package["metadata"]["requires-dev"]["dev"]
}
declared_dev = set(project["dependency-groups"]["dev"])
if locked_dev != declared_dev:
    raise SystemExit("dev dependencies differ between pyproject.toml and uv.lock")
PY

git rev-parse --verify HEAD >/dev/null 2>&1 || fail "repository has no baseline commit"

printf 'baseline verification passed\n'
printf 'project_version=%s\n' "${PROJECT_VERSION}"
printf 'babybuddy_upstream=%s@%s\n' "${BABYBUDDY_UPSTREAM_TAG}" "${BABYBUDDY_UPSTREAM_COMMIT}"
printf 'registry_digests=verified\n'
