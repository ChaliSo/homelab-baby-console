# Third-party notices

## Baby Buddy

`babybuddy-custom/` is derived from Baby Buddy:

- Project: <https://github.com/babybuddy/babybuddy>
- Reviewed tag: `v2.9.2`
- Reviewed commit: `a1f78d07bb0fd7089ddf527b565500d3f9d55314`
- License: BSD 2-Clause

The original copyright and license are preserved in
`babybuddy-custom/LICENSE`. Local changes include the care control tower,
Chinese household workflows, quick records, Home Assistant endpoints, food and
supplement data, themes, permissions, and router-control-plane preparation.

## Container bases

The build uses versioned LinuxServer Baby Buddy, Astral `uv`, and official Node
container images. Those images and their bundled operating-system packages
remain subject to their respective licenses. Exact reviewed inputs are listed in
`build/versions.env`, including immutable registry digests.

## Language dependencies and bundled assets

Python and JavaScript dependency identities and integrity hashes are recorded in:

- `babybuddy-custom/requirements.txt`
- `babybuddy-custom/package-lock.json`
- `wechat-ha-baby-bridge/uv.lock`

Baby Buddy also retains upstream notices and licenses for bundled fonts,
JavaScript libraries, Django admin assets, and other static dependencies.
