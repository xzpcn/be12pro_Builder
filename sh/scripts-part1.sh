#!/bin/bash
#
# Tenda BE12 Pro 专用：源码级不需要额外修改。
# 闭源 Wi-Fi 7 设备定义（mt7987a-tenda-be12-pro）已在
# chasey-dev/immortalwrt-mt798x-rebase 25.12-dev-wifi7 分支的
# target/linux/mediatek/image/filogic-ext.mk 中，feeds 更新前无需打补丁。
#
# 文件名保持 scripts-part1.sh，供 .github/workflows/_openwrt-build-device.yml
# 的 diy_p1_sh 输入默认值调用。

set -e

echo "Tenda BE12 Pro: scripts-part1 无设备特定源码修改"
exit 0
