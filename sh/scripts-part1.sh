#!/bin/bash
#
# Tenda BE12 Pro：feeds 更新前对源码做的修改。
#  1) 合入 chasey-dev 仓库未合并的 PR #107（HNAT PPPoE/DSA 路径校验 + ifupdate）
#     适配版：sh/patch-be12pro-hnat.py，修复 WAN 改 PPPoE 后插网线整机失联。
#  2) 设备定义（mt7987a-tenda-be12-pro）已在上游源码 filogic-ext.mk 里，无需改动。
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
python3 "$SCRIPT_DIR/patch-be12pro-hnat.py" "$PWD"
