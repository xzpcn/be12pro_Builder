# OpenWrt Builder — Tenda BE12 Pro 专用

基于 GitHub Actions 的 OpenWrt/ImmortalWrt 固件构建仓库，**只编译 Tenda BE12 Pro（BE7200 Ultra，MT7987A + MT7992）**。
由 [m0eak/Openwrt_Builder](https://github.com/m0eak/Openwrt_Builder) 裁剪而来，机型列表、配置、workflow 与校验脚本都只保留 BE12 Pro。

## 支持设备

- Tenda BE12 Pro（`tenda_be12-pro`）— 闭源 Wi-Fi 7 驱动（`mt_wifi7` / `mt7992` / `warp` WED）；有线 HNAT 默认开启（已合入未合并的 PR #107 适配修复）

## 内置特性

- **无线**：联发科闭源 Wi-Fi 7 驱动栈（MT7992，BE7200，2.4G + 5G），WARP 3.1 WED 硬件卸载
- **转发 / CPU**：`kmod-mediatek_hnat`、`luci-app-turboacc-mtk`（默认 `fastpath=mediatek_hnat`，PPPoE 下同样开启）、`luci-app-eqos-mtk`
- **翻墙**：预装 **honk**（[daeuniverse/honk](https://github.com/daeuniverse/honk) `v0.1.0-beta.8`，aarch64 musl 预编译 `honk-core`）+ `luci-app-honk` 管理页，内核级 BTF 已开（`CONFIG_KERNEL_DEBUG_INFO_BTF=y`，配 `vmlinux-btf-builtin`），带 `kmod-veth` / `kmod-sched-bpf` / `kmod-nft-queue` / `kmod-nfnetlink-queue` / `kmod-nft-core` / `kmod-nf-conntrack` / `v2ray-geoip` / `v2ray-geosite`
- **其它**：Vantage 主题、Argon 主题、UPnP；可选 docker（dispatch 时把 `docker` 设 `true`，追加 `config/docker.config`）

## 已合入的未合并修复：PR #107（HNAT PPPoE 路径校验）

- `sh/scripts-part1.sh` 调用 `sh/patch-be12pro-hnat.py`，在克隆源码后合入 chasey-dev 仓库未合并的 **PR #107**（`mediatek: hnat: validate PPPoE lower paths and handle ifupdate`，PR #105 是其旧版）的 **25.12-dev-wifi7 适配版**：
  - `mtk_hnat/hnat_nf_hook.c`：PPPoE 路径调用 `ndo_flow_offload_check()` 前先置 `DEV_PATH_ETHERNET`；检查返回值，路径未解析或不受支持时不再绑定 PPE；`fn == NULL` 时保留 PPPoE 会话 MAC。
  - `hnat-detect`：hotplug + `detect.uc` 处理 `ifupdate`（地址/数据变化）。
  - 与上游 PR 的差异：没有引入 `struct flow_offload_hw_path.dsa_dev` 字段，DSA-WAN 的 PPPoE 路径直接拒绝绑定（BE12 Pro 的 WAN 是 `eth2` 普通 GMAC EN8811H，不是 DSA 口）；因此不需要改 `nf_flow_table.h` / `net/dsa/user.c` 的公共补丁，也不会与 `25.12-dev-wifi7` 结构体差异冲突。
- 默认行为：`fastpath=mediatek_hnat` 保持开启，**PPPoE / DHCP / 静态 IP 都开启 HNAT**（闭源 Wi-Fi 7 驱动 + WED + 有线 HNAT 全速）。
- 风险与回退：PR #107 未合并（作者在 MT7981 上验证约 30 小时、~100 次重拨，BE12 Pro 未实机验证）。若刷后 PPPoE 下仍出现插 WAN 网线整机失联：LuCI →「Turbo ACC 网络加速」→ FastPath 引擎选 Disabled（或先拔 WAN 网线，SSH `uci set turboacc.config.fastpath='disabled'; uci commit turboacc; /etc/init.d/turboacc restart`）退回软件转发。

## 目录结构

- `.github/workflows/`：`Build filogic.yml` 是唯一构建入口（producer 编交叉工具链 → image 编 BE12 Pro → publish_release 发布）；`_openwrt-build-device.yml` 是共享的可复用构建流程。
- `.github/actions/openwrt-publish-release/`：发布阶段使用的本地 composite action。
- `config/`：`be12pro.config`（BE12 Pro 的主 `.config`）、`docker.config`（可选 docker 片段）。
- `sh/scripts-part1.sh`：feeds 更新前执行的源码修改（调用 `sh/patch-be12pro-hnat.py` 合入 PR #107 适配补丁）。
- `sh/patch-be12pro-hnat.py`：PR #107 适配脚本（hnat_nf_hook.c + hnat-detect，幂等、锚点缺失即报错）。
- `sh/scripts-part2.sh`：feeds 安装后注入自定义包并展开 honk / Vantage 包布局。
- `sh/honk-prebuilt.Makefile`：honk 的预编译包 Makefile（覆盖 `daeuniverse/openwrt-packages` 里的源码编译版）。
- `sh/filogic-build.py`：MT7987 工具链复用 + BE12 Pro 产物校验（含 honk 包必检）。
- `default-settings-m0eak/`：自定义默认设置包。
- `files/`：OpenWrt rootfs overlay，会被复制到构建树的 `openwrt/files`。
- `tests/`：`test-filogic-build.py`、`test-be12pro-hnat-patch.py`（Python unittest）与 `test-custom-package-preparation.sh`（bash）。

## 构建流程

1. GitHub Actions 触发 `Build filogic`（每周日 20:17 UTC 定时，或手动 `workflow_dispatch`）。
2. `producer`：克隆 `m0eak/immortalwrt-mt798x-rebase`（默认分支 `fix/mtwifi-sta-dfs-scan`，= chasey-dev `25.12-dev-wifi7` + 4 个 Wi-Fi 7 STA/DFS 修复），执行 `sh/scripts-part1.sh`（打 PR #107 适配补丁），套 `config/be12pro.config`，编译并上传 MT7987 宿主工具与交叉工具链 artifact。
3. `image`：同一源码与 commit，同样打 PR #107 适配补丁，套 `config/be12pro.config`，执行 `sh/scripts-part2.sh` 注入 turboacc、Vantage、v2ray-geodata、daeuniverse/openwrt-packages（honk），恢复工具链后编译固件。
4. `filogic-build.py` 校验：工具链复用、`profiles.json` / `sha256sums` / sysupgrade APK 数据库，且 manifest 必须包含 `honk`、`luci-app-honk`、`luci-lib-daeuniverse`、`vmlinux-btf-builtin` 等。
5. `publish_release`：合并 `firmware-Tenda-BE12PRO` 产物并发布 Release（`validation_only=true` 时只上传 artifact 不发布）。

### 手动触发输入

- `docker`：`true` 时追加 `config/docker.config`（默认 `false`）
- `validation_only`：`true` 时只编译上传 artifact，不发布 Release（默认 `false`）
- `repo_url` / `repo_branch`：可覆盖源码仓库与分支（默认 `m0eak/immortalwrt-mt798x-rebase` @ `fix/mtwifi-sta-dfs-scan`）

## 产物

- `immortalwrt-mediatek-filogic-tenda_be12-pro-squashfs-sysupgrade.bin`
- `immortalwrt-mediatek-filogic-tenda_be12-pro-initramfs-kernel.bin`
- `immortalwrt-mediatek-filogic-tenda_be12-pro.manifest`、`profiles.json`、`config.buildinfo`、`feeds.buildinfo`、`version.buildinfo`、`sha256sums`

## 本地检查

```bash
bash -n sh/scripts-part1.sh
bash -n sh/scripts-part2.sh
python3 -m unittest tests/test-filogic-build.py
python3 -m unittest tests/test-be12pro-hnat-patch.py
bash tests/test-custom-package-preparation.sh
```

完整固件构建建议在 GitHub Actions 中验证。

## 致谢

- [P3TERX/Actions-OpenWrt](https://github.com/P3TERX/Actions-OpenWrt)
- [m0eak/Openwrt_Builder](https://github.com/m0eak/Openwrt_Builder)
- [chasey-dev/immortalwrt-mt798x-rebase](https://github.com/chasey-dev/immortalwrt-mt798x-rebase)
- [daeuniverse/honk](https://github.com/daeuniverse/honk) / [daeuniverse/openwrt-packages](https://github.com/daeuniverse/openwrt-packages)
- [OpenWrt](https://github.com/openwrt/openwrt)
- [ImmortalWrt](https://github.com/immortalwrt/immortalwrt)

## License

[MIT](LICENSE)
