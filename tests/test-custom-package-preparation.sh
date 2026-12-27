#!/usr/bin/env bash
#
# Regression tests for sh/scripts-part2.sh (Tenda BE12 Pro only).
#
# Runs every production stage/function inside a freshly created temporary
# OpenWrt-like buildroot. It never mutates the caller's CWD, the real worktree,
# or any external evidence directory.
#
set -u

FAILED=0
fail() {
    echo "FAILED: $*" >&2
    FAILED=1
}

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT="${PROJECT:-$(cd "$SCRIPT_DIR/.." && pwd)}"
PART2="$PROJECT/sh/scripts-part2.sh"
[ -f "$PART2" ] || { echo "script missing: $PART2" >&2; exit 2; }
tmp_dirs=()
cleanup() {
    local d
    for d in "${tmp_dirs[@]}"; do
        [ -d "$d" ] && rm -rf -- "$d"
    done
}
trap cleanup EXIT

snapshot_hash() {
    local root="$1"
    find "$root" -path "$root/.git" -prune -o -type f -print 2>/dev/null | sort | xargs -r sha256sum 2>/dev/null | sha256sum | awk '{print $1}'
}

PROJECT_BEFORE="$(snapshot_hash "$PROJECT")"

fixture_buildroot() {
    local build
    build="$(mktemp -d -t custom-pkg-build.XXXXXX)"
    tmp_dirs+=("$build")
    mkdir -p "$build/feeds/packages/lang/rust" "$build/package" "$build/config"
    : > "$build/feeds/packages/lang/rust/Makefile"
    cd "$build" || exit 2
}

fixture() {
    local next
    next="$(mktemp -d -t custom-pkg-custom.XXXXXX)"
    tmp_dirs+=("$next")
    TARGET_DIR="$next/custom"
    mkdir -p "$TARGET_DIR" "$next/feeds/packages/lang/rust"
    : > "$next/feeds/packages/lang/rust/Makefile"
    cd "$next" || exit 2
}

sha256_file() {
    sha256sum "$1" | awk '{print $1}'
}

fixture_buildroot
source "$PART2"

# 0) Only the four BE12 Pro repositories may be cloned.
for repo in \
    "https://github.com/chenmozhijin/turboacc" \
    "https://github.com/sbwml/v2ray-geodata" \
    "https://github.com/anothaDev/luci-theme-vantage" \
    "https://github.com/daeuniverse/openwrt-packages"; do
    [[ -n "${REPOS[$repo]+present}" ]] || fail "required repository must be cloned: $repo"
done
[[ "${#REPOS[@]}" -eq 4 ]] || fail "REPOS must contain exactly the 4 BE12 Pro repositories (found ${#REPOS[@]})"
[[ " ${CONFLICTING_MAKEFILE_KEYWORDS[*]} " == *" v2ray-geodata "* ]] || fail "v2ray-geodata must be a conflicting Makefile keyword"

# 1) Honk repository is optional in fixtures that do not clone it.
fixture
if ! prepare_honk_packages; then
    fail "missing Honk source repository should be a no-op"
fi

# 2) A valid upstream checkout is flattened to the four supported packages.
fixture
honk_src="$TARGET_DIR/openwrt-packages"
mkdir -p "$honk_src/honk/files" "$honk_src/luci-app-honk" \
    "$honk_src/luci-lib-daeuniverse" "$honk_src/vmlinux-btf-builtin" \
    "$honk_src/dae" "$honk_src/luci-app-dae" "$honk_src/vmlinux-btf" \
    "$TARGET_DIR/honk"
for f in honk/files/honk.init honk/files/honk.config \
    honk/files/honk.uci-defaults honk/files/config.dae \
    luci-app-honk/Makefile luci-lib-daeuniverse/Makefile \
    vmlinux-btf-builtin/Makefile; do
    : > "$honk_src/$f"
done
: > "$honk_src/honk/Makefile"
: > "$honk_src/honk/build.sh"
: > "$TARGET_DIR/honk/stale"
if ! prepare_honk_packages; then
    fail "valid Honk source repository should be prepared"
fi
for package in honk luci-app-honk luci-lib-daeuniverse vmlinux-btf-builtin; do
    [ -d "$TARGET_DIR/$package" ] || fail "Honk package should be flattened: $package"
done
cmp -s "$SCRIPT_DIR/../sh/honk-prebuilt.Makefile" "$TARGET_DIR/honk/Makefile" || fail "prebuilt Honk Makefile should replace upstream Makefile"
[ ! -e "$TARGET_DIR/honk/build.sh" ] || fail "upstream Honk build.sh should be removed"
[ ! -e "$TARGET_DIR/honk/stale" ] || fail "stale Honk destination should be replaced"
for dropped in dae luci-app-dae vmlinux-btf openwrt-packages; do
    [ ! -e "$TARGET_DIR/$dropped" ] || fail "unsupported Honk source should be dropped: $dropped"
done

# 3) An incomplete upstream checkout fails before moving any package.
fixture
honk_src="$TARGET_DIR/openwrt-packages"
mkdir -p "$honk_src/honk/files"
if prepare_honk_packages; then
    fail "incomplete Honk source repository should fail"
fi
[ -d "$honk_src" ] || fail "invalid Honk source should remain available for diagnosis"
[ ! -e "$TARGET_DIR/luci-app-honk" ] || fail "invalid Honk source must not partially move packages"

# 4) flatten_vantage_repo flattens theme, dashboard, aps, and sibling add-ons
# while dropping non-package repo directories.
fixture
vantage_src="$TARGET_DIR/luci-theme-vantage"
mkdir -p "$vantage_src/luci-theme-vantage" \
    "$vantage_src/luci-app-vantage" \
    "$vantage_src/luci-app-vantage-aps" \
    "$vantage_src/luci-app-vantage-traffic" \
    "$vantage_src/dev" \
    "$TARGET_DIR/luci-app-vantage-aps"
for pkg in luci-theme-vantage luci-app-vantage luci-app-vantage-aps luci-app-vantage-traffic; do
    : > "$vantage_src/$pkg/Makefile"
done
: > "$TARGET_DIR/luci-app-vantage-aps/stale"
if ! flatten_vantage_repo; then
    fail "flatten_vantage_repo should flatten multi-package Vantage repository"
fi
for pkg in luci-theme-vantage luci-app-vantage luci-app-vantage-aps luci-app-vantage-traffic; do
    [ -f "$TARGET_DIR/$pkg/Makefile" ] || fail "Vantage package should be flattened: $pkg"
done
[ ! -e "$TARGET_DIR/luci-app-vantage-aps/stale" ] || fail "stale Vantage add-on directory should be replaced"
[ ! -e "$TARGET_DIR/luci-theme-vantage/dev" ] || fail "non-package Vantage repo files should be removed"

# 5) verify_turboacc_makefile requires a luci-app* package with a Makefile.
fixture
if verify_turboacc_makefile; then
    fail "missing turboacc directory must fail"
fi
mkdir -p "$TARGET_DIR/turboacc/luci-app-turboacc-mtk"
: > "$TARGET_DIR/turboacc/luci-app-turboacc-mtk/Makefile"
if ! verify_turboacc_makefile; then
    fail "turboacc luci-app Makefile should be accepted"
fi

# 6) remove_conflicting_makefiles deletes feeds copies of v2ray-geodata only.
fixture
mkdir -p "$TARGET_DIR/v2ray-geodata" feeds/packages/v2ray-geodata
: > "$TARGET_DIR/v2ray-geodata/Makefile"
: > "feeds/packages/v2ray-geodata/Makefile"
mkdir -p feeds/packages/other-package
: > "feeds/packages/other-package/Makefile"
if ! remove_conflicting_makefiles; then
    fail "remove_conflicting_makefiles should succeed"
fi
[ -e "$TARGET_DIR/v2ray-geodata/Makefile" ] || fail "custom v2ray-geodata Makefile must be kept"
[ ! -e "feeds/packages/v2ray-geodata/Makefile" ] || fail "feed v2ray-geodata Makefile must be removed"
[ -e "feeds/packages/other-package/Makefile" ] || fail "unrelated feed Makefile must be kept"

# 7) reset_custom_package_dir rejects dangerous target paths.
fixture_buildroot
TARGET_DIR=""
if reset_custom_package_dir; then
    fail "empty TARGET_DIR must be rejected"
fi
TARGET_DIR="/"
if reset_custom_package_dir; then
    fail "TARGET_DIR=/ must be rejected"
fi

# 8) patch_luci_upnp_nft_counter: missing file is a no-op, legacy upstream
# regex is patched idempotently (matching openwrt/luci#9269), and an upstream
# rewrite without the legacy regex is left untouched.
fixture_buildroot
if ! patch_luci_upnp_nft_counter; then
    fail "missing luci.upnp should be a no-op"
fi

upnp_dir="feeds/luci/applications/luci-app-upnp/root/usr/share/rpcd/ucode"
upnp_file="$upnp_dir/luci.upnp"
mkdir -p "$upnp_dir"
cat > "$upnp_file" <<'UPNP_EOF'
			if (nft) {
				for (let line = nft.read('line'), num = 1; length(line); line = nft.read('line')) {
					let m = match(line, /^\t\tiif ".+" @nh,72,8 (0x6|0x11) th dport ([0-9]+) dnat ip to ([0-9.]+):([0-9]+)/);
				}
			}
UPNP_EOF

if ! patch_luci_upnp_nft_counter; then
    fail "patch_luci_upnp_nft_counter should patch legacy luci.upnp"
fi
expected_upnp_line=$'\t\t\t\t\tlet m = match(line, /^\\t\\tiif ".+" @nh,72,8 (0x6|0x11) th dport ([0-9]+) .*dnat ip to ([0-9.]+):([0-9]+)/);'
if ! grep -Fqx "$expected_upnp_line" "$upnp_file"; then
    fail "patched luci.upnp did not match expected openwrt/luci#9269 regex"
fi
patched_hash="$(sha256_file "$upnp_file")"
if ! patch_luci_upnp_nft_counter; then
    fail "patch_luci_upnp_nft_counter should be idempotent on already-patched luci.upnp"
fi
[ "$(sha256_file "$upnp_file")" = "$patched_hash" ] || fail "second patch_luci_upnp_nft_counter run must not modify file"

# 9) main error propagation: a failing clone stops later stages and leaves the
# project files untouched.
build="$(mktemp -d -t custom-pkg-main.XXXXXX)"
tmp_dirs+=("$build")
mkdir -p "$build/feeds/packages/lang/rust" "$build/package/custom"
: > "$build/feeds/packages/lang/rust/Makefile"
out="$(mktemp /tmp/main-clone-failure.XXXXXX)"
tmp_dirs+=("$out")
if ! PART2="$PART2" BUILD="$build" bash -c '
    set -u
    cd "$BUILD" || exit 2
    source "$PART2"
    clone_custom_repos() { echo mock-clone-fail >&2; return 1; }
    flatten_vantage_repo() { echo LATER >&2; return 0; }
    prepare_honk_packages() { echo LATER >&2; return 0; }
    verify_turboacc_makefile() { echo LATER >&2; return 0; }
    set +e
    main
    rc=$?
    echo "rc=$rc"
' > "$out" 2>&1; then
    fail "main-clone-failure subprocess failed"
    cat "$out" >&2
fi
if ! grep -q '^rc=1$' "$out"; then
    fail "main should return rc=1 when clone_custom_repos fails"
    cat "$out" >&2
fi
if grep -q 'LATER' "$out"; then
    fail "stages after clone failure must not run"
fi
[ "$(snapshot_hash "$PROJECT")" = "$PROJECT_BEFORE" ] || fail "tests must not mutate project files"

if [ "$FAILED" != "0" ]; then
    echo "test-custom-package-preparation: FAILURE" >&2
    exit 1
fi
echo "test-custom-package-preparation: OK"
exit 0
