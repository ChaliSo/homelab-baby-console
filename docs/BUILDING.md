# Building and verification

## Supported baseline

The repository pins its project version, Baby Buddy upstream revision, container
base versions, Python dependencies, and Node dependencies. The authoritative
inputs are:

- `VERSION`
- `build/versions.env`
- `babybuddy-custom/package-lock.json`
- `babybuddy-custom/requirements.txt`
- `wechat-ha-baby-bridge/uv.lock`

Run the local acceptance suite with:

```sh
make verify
make test
```

`make test` covers the Baby Buddy customization and the Python bridge. The Swift
package is intentionally separate:

```sh
make test-swift
```

The currently installed macOS SDK was built with Swift 6.3.2 while the selected
compiler reports Swift 6.3.3. Select a matching Xcode/SDK before treating the
Swift result as a product failure.

The bridge test target uses its existing `.venv` directly. Recreate that
environment from the lock with `uv sync --frozen` when dependencies change.
The locally installed uv 0.9.28 currently panics while reading macOS system
configuration in this environment; this is a uv/macOS tooling fault, not a
project test failure. The Linux container build uses the same pinned uv release
without that macOS code path.

## Reproducible source archive

After committing the intended tree:

```sh
make source-archive
```

This uses `git archive` and `gzip -n`, derives the timestamp from the commit, and
writes a SHA-256 checksum into `dist/`.

## Container images

Build all three local images with:

```sh
make images
```

The build script injects the version, Git revision, and source epoch and disables
BuildKit provenance/SBOM attestations so the local image inputs remain stable.
Every base image is pinned in `build/versions.env` in the form
`image:tag@sha256:...`. The tag keeps manifests readable while the digest
protects builds against registry-side tag movement. Refresh a digest only as an
intentional dependency update and rerun both `make verify` and `make images`.

The build writes `dist/build-manifest.txt` and its checksum. A release is
accepted only when the manifest names the expected Git revision, upstream Baby
Buddy commit, project version, source epoch, base images, and produced image IDs.

## Release acceptance

A release candidate is acceptable when:

1. The working tree contains no unintended files or secrets.
2. `make verify` passes from the release commit.
3. `make test` passes.
4. A matching Swift toolchain makes `make test-swift` pass.
5. Container bases use immutable digests and `make images` completes.
6. Two builds from the same commit have matching source archive checksums and
   image IDs on the same builder platform.
7. `THIRD_PARTY_NOTICES.md` still identifies the incorporated Baby Buddy commit
   and license.
