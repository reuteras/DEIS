# Pinned dependencies

## v2ray-core

`install-release.sh` downloads the v2ray release archive fresh from GitHub at image build
time (it is a real binary, not something practical to vendor into git), but pins the version
and checks the download against a hash recorded here, rather than the original script's
behaviour: fetching a `.dgst` checksum file from the very same release it was verifying the
archive against, which is no real protection against a compromised/MITM'd download - and,
worse, a `verification_v2ray()` function that computed that (weak) check but was never
actually called from `main()`, so the download was installed with no integrity check of any
kind at all. Both fixed together.

Only `linux-64` (x86_64) and `linux-arm64-v8a` (aarch64) are pinned - the only architectures
this project's own Docker builds actually target. `install-release.sh` still detects other
architectures (unchanged, informational), but refuses to install on one with no pinned hash
rather than proceeding unverified.

- Source: <https://github.com/v2fly/v2ray-core>
- Version: `v5.57.2` (prereleases are tracked, see below; bumped by `.github/workflows/v2ray-upgrade.yml`)
- Pinned on: 2026-12-01
- sha256:
  - `v2ray-linux-64.zip`: `b53cf6eb5d8f8876a66e5ffd3d42f156ff75ccd896dcf9d8040194e425dccbe6`
  - `v2ray-linux-arm64-v8a.zip`: `4f92a8ad120a6154301d38fed11a20cff514c7cc8703d3d44d295d6806ce27d7`
- Cross-checked against the published `.dgst` files' own `SHA2-256` lines for the same
  release (independently downloaded, not trusted blindly - both matched the sha256 computed
  directly from the downloaded archive bytes).

Prereleases are tracked deliberately: v2fly publishes fixes as prereleases and often leaves
them that way for weeks, and the bundled Go toolchain/libraries are what OSV flags. So
`just check-vendored` / `just upgrade-vendored v2ray-core` compare against the newest
non-draft release, prerelease or not, rather than GitHub's "latest" (which skips them).

Upgrades are automated: `.github/workflows/v2ray-upgrade.yml` runs daily (and on demand),
runs `bin/check_vendored.py upgrade v2ray-core` and opens or updates a PR on the
`automation/v2ray-core` branch. That upgrade refuses to pin unless each archive's computed
sha256 matches its release `.dgst`, and updates the version/date/hash lines above along
with `install-release.sh`. Read the linked release notes before merging. The `.dgst` check
catches corrupted or swapped downloads, not a compromised release (which controls both
files), so the review is the real gate.

To upgrade by hand instead (`just upgrade-vendored v2ray-core` does the same as the workflow): read the release notes at
<https://github.com/v2fly/v2ray-core/releases>, download both
`v2ray-linux-64.zip` and `v2ray-linux-arm64-v8a.zip` for the new version, compute their
sha256 yourself (`sha256sum`), and update `VERSION` and `SHA256_BY_MACHINE` in
`install-release.sh` together with the values here in the same change.
