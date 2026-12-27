#!/bin/bash
#
# Copyright (c) 2019-2020 P3TERX <https://p3terx.com>
#
# This is free software, licensed under the MIT License.
# See /LICENSE for more information.
#
# https://github.com/P3TERX/Actions-OpenWrt
# File name: diy-part2.sh
# Description: OpenWrt DIY script part 2 (After Update feeds)
#
# Tenda BE12 Pro 专用：只注入该机型用到的自定义包
#   - chenmozhijin/turboacc        luci-app-turboacc-mtk
#   - anothaDev/luci-theme-vantage luci-theme-vantage / luci-app-vantage / luci-app-vantage-aps
#   - sbwml/v2ray-geodata          v2ray-geoip / v2ray-geosite（honk 的 geodata 依赖）
#   - daeuniverse/openwrt-packages honk + luci-app-honk + luci-lib-daeuniverse + vmlinux-btf-builtin
#

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET_DIR="${PWD}/package/custom"

declare -A REPOS=(
    ["https://github.com/chenmozhijin/turboacc"]=""
    ["https://github.com/sbwml/v2ray-geodata"]=""
    ["https://github.com/anothaDev/luci-theme-vantage"]=""
    ["https://github.com/daeuniverse/openwrt-packages"]=""
)

CONFLICTING_MAKEFILE_KEYWORDS=(
    "v2ray-geodata"
)

patch_rust_makefile() {
    if [ -e "feeds/packages/lang/rust/Makefile" ]; then
        sed -i 's/--set=llvm\.download-ci-llvm=true/--set=llvm.download-ci-llvm=false/' feeds/packages/lang/rust/Makefile || return 1
    fi
}

patch_luci_upnp_nft_counter() {
    # miniupnpd-nftables 2.3.11 在 upnp_prerouting 规则中新增 counter packets/bytes，
    # 上游 openwrt/luci#9214 / #9269 尚未合并，这里按 #9269 幂等修补匹配正则。
    local upnp_ucode="feeds/luci/applications/luci-app-upnp/root/usr/share/rpcd/ucode/luci.upnp"
    local old_pattern='th dport ([0-9]+) dnat ip to ([0-9.]+):([0-9]+)/);'
    local new_pattern='th dport ([0-9]+) .*dnat ip to ([0-9.]+):([0-9]+)/);'

    [ -f "$upnp_ucode" ] || return 0
    if ! grep -Fq "$old_pattern" "$upnp_ucode"; then
        return 0
    fi

    sed -i 's|th dport (\[0-9\]+) dnat ip to (\[0-9\.\]+):(\[0-9\]+)/);|th dport ([0-9]+) .*dnat ip to ([0-9.]+):([0-9]+)/);|g' "$upnp_ucode" || return 1
    if grep -Fq "$old_pattern" "$upnp_ucode" || ! grep -Fq "$new_pattern" "$upnp_ucode"; then
        echo "错误: 修补 luci-app-upnp nft counter 正则失败: $upnp_ucode" >&2
        return 1
    fi
    echo "已修补 luci-app-upnp nftables counter 解析正则 (openwrt/luci#9269)"
}

reset_custom_package_dir() {
    if [ -z "$TARGET_DIR" ] || [ "$TARGET_DIR" = "/" ]; then
        echo "错误: TARGET_DIR 异常，拒绝删除: '$TARGET_DIR'"
        return 1
    fi

    rm -rf "$TARGET_DIR" || { echo "错误: 删除 package/custom 失败: $TARGET_DIR" >&2; return 1; }
    mkdir -p "$TARGET_DIR" || { echo "错误: 创建 package/custom 失败: $TARGET_DIR" >&2; return 1; }
}

remove_conflicting_makefiles() {
    local keyword
    local file
    local file_lower
    local failed=0
    local find_list

    echo "开始清理 feeds 中会被 package/custom 覆盖的 Makefile"
    find_list="$(mktemp /tmp/custom-pkg-find.XXXXXX)" || { echo "错误: 无法创建临时文件" >&2; return 1; }
    if ! find "$PWD" -type f -name "Makefile" ! -path "$TARGET_DIR/*" -print0 > "$find_list"; then
        echo "错误: 扫描冲突 Makefile 失败" >&2
        rm -f "$find_list"
        return 1
    fi
    while IFS= read -r -d $'\0' file; do
        file_lower="${file,,}"
        for keyword in "${CONFLICTING_MAKEFILE_KEYWORDS[@]}"; do
            if [[ "$file_lower" == *"$keyword"* ]]; then
                echo "删除冲突 Makefile: $file"
                rm -f "$file" || { echo "错误: 删除冲突 Makefile 失败: $file" >&2; failed=1; }
                break
            fi
        done
    done < "$find_list"
    rm -f "$find_list"
    if [ "$failed" -ne 0 ]; then
        echo "错误: 冲突 Makefile 清理未完整完成" >&2
        return 1
    fi
    echo "冲突 Makefile 清理完成"
}

clone_repo() {
    local repo_url="$1"
    local repo_branch="${REPOS[$repo_url]}"
    local repo_name
    local repo_dir

    repo_name="$(basename -s .git "$repo_url")"
    repo_dir="$TARGET_DIR/$repo_name"

    if [ -d "$repo_dir" ]; then
        echo "目录已存在，跳过克隆: $repo_name"
        return 0
    fi

    echo "克隆仓库: $repo_name, URL: $repo_url, 分支: ${repo_branch:-默认分支}"
    if [ -z "$repo_branch" ]; then
        git clone --single-branch --depth 1 "$repo_url" "$repo_dir"
    else
        git clone --single-branch --depth 1 -b "$repo_branch" "$repo_url" "$repo_dir"
    fi
}

clone_custom_repos() {
    local repo
    local failed=0

    echo "开始克隆自定义仓库"
    for repo in "${!REPOS[@]}"; do
        if clone_repo "$repo"; then
            echo "仓库克隆完成: $(basename -s .git "$repo")"
        else
            echo "仓库克隆失败: $repo"
            failed=$((failed + 1))
        fi
    done

    if [ "$failed" -ne 0 ]; then
        echo "错误: $failed 个自定义仓库克隆失败" >&2
        return 1
    fi
    echo "所有自定义仓库克隆完成"
}

verify_turboacc_makefile() {
    local turboacc_luci_dir

    turboacc_luci_dir="$(find "$TARGET_DIR/turboacc" -maxdepth 1 -type d -name 'luci-app*' | head -n 1)"
    if [ -z "$turboacc_luci_dir" ] || [ ! -f "$turboacc_luci_dir/Makefile" ]; then
        echo "错误: 未找到 turboacc 的 luci-app Makefile" >&2
        return 1
    fi

    echo "找到 turboacc Makefile，继续执行"
}

flatten_vantage_repo() {
    # 将 Vantage 多包仓库展开为可被 OpenWrt 发现的独立包目录（含 theme / app / aps 等扩展）。
    local src="$TARGET_DIR/luci-theme-vantage"
    local theme_tmp="$TARGET_DIR/.luci-theme-vantage.pkg"
    local pkg_dir
    local pkg_name
    local flattened=()

    if [ ! -d "$src/luci-theme-vantage" ]; then
        return 0
    fi

    echo "展开 Vantage 多包仓库: luci-theme-vantage"
    rm -rf "$theme_tmp" || return 1
    mv "$src/luci-theme-vantage" "$theme_tmp" || return 1
    flattened+=("luci-theme-vantage")
    for pkg_dir in "$src"/luci-app-vantage*; do
        [ -d "$pkg_dir" ] && [ -f "$pkg_dir/Makefile" ] || continue
        pkg_name="$(basename "$pkg_dir")"
        rm -rf "$TARGET_DIR/$pkg_name" || return 1
        mv "$pkg_dir" "$TARGET_DIR/$pkg_name" || return 1
        flattened+=("$pkg_name")
    done
    rm -rf "$src" || return 1
    mv "$theme_tmp" "$TARGET_DIR/luci-theme-vantage" || return 1
    echo "已展开 Vantage 包: ${flattened[*]}"
}

prepare_honk_packages() {
    # daeuniverse/openwrt-packages 是 feed 布局；只取 honk 需要的四个包，
    # 其中 honk 用 sh/honk-prebuilt.Makefile（aarch64 musl 预编译 honk-core）
    # 覆盖上游源码编译 Makefile，其余（dae / luci-app-dae / vmlinux-btf / honk-geodata）丢弃。
    local src="$TARGET_DIR/openwrt-packages"
    local required
    local package

    if [ ! -d "$src" ]; then
        return 0
    fi

    for required in \
        honk/files/honk.init \
        honk/files/honk.config \
        honk/files/honk.uci-defaults \
        honk/files/config.dae \
        luci-app-honk/Makefile \
        luci-lib-daeuniverse/Makefile \
        vmlinux-btf-builtin/Makefile; do
        if [ ! -f "$src/$required" ]; then
            echo "错误: Honk 仓库缺少必需文件: $src/$required" >&2
            return 1
        fi
    done
    if [ ! -f "$SCRIPT_DIR/honk-prebuilt.Makefile" ]; then
        echo "错误: 缺少 Honk 预编译包 Makefile: $SCRIPT_DIR/honk-prebuilt.Makefile" >&2
        return 1
    fi

    cp "$SCRIPT_DIR/honk-prebuilt.Makefile" "$src/honk/Makefile" || return 1
    rm -f "$src/honk/build.sh" || return 1

    for package in honk luci-app-honk luci-lib-daeuniverse vmlinux-btf-builtin; do
        rm -rf "$TARGET_DIR/$package" || return 1
        mv "$src/$package" "$TARGET_DIR/$package" || return 1
    done

    rm -rf "$src" || { echo "错误: 删除已展开的 openwrt-packages 目录失败" >&2; return 1; }
    echo "已展开 Honk 包: honk + luci-app-honk + luci-lib-daeuniverse + vmlinux-btf-builtin"
}

main() {
    patch_rust_makefile || { echo "错误: patch_rust_makefile 失败" >&2; return 1; }
    patch_luci_upnp_nft_counter || { echo "错误: patch_luci_upnp_nft_counter 失败" >&2; return 1; }
    reset_custom_package_dir || { echo "错误: 重置 package/custom 失败" >&2; return 1; }
    remove_conflicting_makefiles || { echo "错误: 冲突 Makefile 清理失败" >&2; return 1; }
    clone_custom_repos || { echo "错误: 自定义仓库克隆失败" >&2; return 1; }
    flatten_vantage_repo || { echo "错误: Vantage 布局展开失败" >&2; return 1; }
    prepare_honk_packages || { echo "错误: Honk 包准备失败" >&2; return 1; }
    verify_turboacc_makefile || { echo "错误: turboacc Makefile 校验失败" >&2; return 1; }
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
    main "$@"
    exit $?
fi
