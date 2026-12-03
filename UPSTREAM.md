# Upstream baseline and update policy

## Recorded baseline

The Baby Buddy snapshot was reviewed from:

```text
remote: https://github.com/babybuddy/babybuddy.git
tag:    v2.9.2
commit: a1f78d07bb0fd7089ddf527b565500d3f9d55314
date:   2026-05-25T12:56:20-07:00
```

The root repository intentionally tracks a flattened snapshot rather than a Git
submodule. A submodule would not be reproducible until the customized commit is
published to a durable fork.

The pre-flattening nested metadata is stored locally at
`babybuddy-custom/.git-upstream/` and ignored by the root repository. It is not
part of release artifacts.

## Root remotes

- `babybuddy-upstream` is read-only provenance for fetching future Baby Buddy
  tags.
- `origin` is intentionally unset until a private or public destination is
  chosen.

Never push the customized branch to `babybuddy-upstream`.

## Updating Baby Buddy

1. Fetch and verify the intended upstream tag.
2. Record the new tag, commit, and image version in `build/versions.env`.
3. Materialize the new upstream tree in a temporary directory.
4. Compare it with `babybuddy-custom/`, preserving local migrations and product
   behavior deliberately rather than bulk-overwriting the tree.
5. Run `make verify` and `make test`.
6. Perform database migration, mobile UX, unit/timezone, backup, and rollback
   acceptance.
7. Commit the upstream merge separately from product changes.

An upstream update is not complete merely because it compiles.
