#!/usr/bin/env python3
"""Apply the unmerged PR #107 HNAT PPPoE fixes, adapted to 25.12-dev-wifi7.

Upstream PR: https://github.com/chasey-dev/immortalwrt-mt798x-rebase/pull/107
("mediatek: hnat: validate PPPoE lower paths and handle ifupdate")

Adaptation notes for the 25.12-dev-wifi7 tree used by this builder:
  - hnat_nf_hook.c is patched in place (it is a raw files-6.12 file):
      * set DEV_PATH_ETHERNET before calling ndo_flow_offload_check() for PPP
        paths, so callbacks no longer reject the path
      * honour ndo_flow_offload_check() errors and refuse to bind partially
        resolved / unsupported PPPoE paths
      * keep the PPPoE session MAC addresses when fn == NULL
      * DSA-WAN PPPoE paths are refused (returns NULL) instead of adding the
        struct flow_offload_hw_path.dsa_dev field, so the shared header and
        net/dsa/user.c kernel patches stay untouched. BE12 Pro's WAN is eth2
        (plain GMAC, EN8811H), not a DSA user port.
  - hnat-detect hotplug + detect.uc: handle ifupdate when addresses/data change.

The script is idempotent and fails loudly if an expected anchor is missing.
"""
from pathlib import Path
import sys


def replace_once(text, old, new, label):
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"patch-be12pro-hnat: anchor '{label}' count={count}")
    return text.replace(old, new)


def apply_patch(root):
    root = Path(root)
    msgs = []

    # ---- mtk_hnat hnat_nf_hook.c ----
    hn_path = (
        root
        / "target/linux/mediatek/files-6.12/drivers/net/ethernet/mediatek/mtk_hnat/hnat_nf_hook.c"
    )
    if not hn_path.is_file():
        raise SystemExit(f"patch-be12pro-hnat: missing {hn_path}")
    hn = hn_path.read_text(encoding="utf-8")
    if "hnat_pppoe_path_dev" in hn:
        msgs.append("hnat_nf_hook.c: already patched")
    else:
        hn = replace_once(
            hn,
            "#include <linux/if_bridge.h>\n",
            "#include <linux/if_bridge.h>\n#include <linux/if_arp.h>\n",
            "include if_bridge",
        )
        helper = (
            "/* Resolve a PPPoE path for HNAT binding (adapted from PR #107).\n"
            " * Never bind partially resolved or unsupported PPPoE paths.\n"
            " * Non-DSA WAN (BE12 Pro eth2) resolves to the PPPoE lower device;\n"
            " * DSA-WAN PPPoE paths are refused.\n"
            " */\n"
            "static const struct net_device *\n"
            "hnat_pppoe_path_dev(const struct flow_offload_hw_path *path)\n"
            "{\n"
            "\tif (path->flags & BIT(DEV_PATH_DSA))\n"
            "\t\treturn NULL;\n"
            "\n"
            "\tif (IS_GMAC1_MODE && path->virt_dev &&\n"
            "\t    path->virt_dev->type != ARPHRD_PPP)\n"
            "\t\treturn path->virt_dev;\n"
            "\n"
            "\treturn path->dev;\n"
            "}\n"
            "\n"
        )
        hn = replace_once(
            hn,
            "static unsigned int mtk_hnat_nf_post_routing(",
            helper + "static unsigned int mtk_hnat_nf_post_routing(",
            "post_routing signature",
        )
        hn = replace_once(
            hn,
            "\tbool is_virt_dev = false;\n",
            "\tbool is_virt_dev = false;\n"
            "\tbool ppp_path = out->type == ARPHRD_PPP;\n"
            "\tint err;\n",
            "post_routing local vars",
        )
        old_block1 = (
            "\tif (out->netdev_ops->ndo_flow_offload_check) {\n"
            "\t\tout->netdev_ops->ndo_flow_offload_check(&hw_path);\n"
            "\n"
            "\t\tout = (IS_GMAC1_MODE) ? hw_path.virt_dev : hw_path.dev;\n"
        )
        new_block1 = (
            "\tif (out->netdev_ops->ndo_flow_offload_check) {\n"
            "\t\t/* PPPoE supplies the Ethernet addresses before walking its lower\n"
            "\t\t * device. DSA and bridge callbacks require the Ethernet flag.\n"
            "\t\t */\n"
            "\t\tif (ppp_path)\n"
            "\t\t\thw_path.flags |= BIT(DEV_PATH_ETHERNET);\n"
            "\n"
            "\t\terr = out->netdev_ops->ndo_flow_offload_check(&hw_path);\n"
            "\t\tif (ppp_path) {\n"
            "\t\t\t/* Never bind partially resolved or unsupported PPP paths. */\n"
            "\t\t\tif (err < 0 || !(hw_path.flags & BIT(DEV_PATH_PPPOE)))\n"
            "\t\t\t\treturn 0;\n"
            "\n"
            "\t\t\tout = hnat_pppoe_path_dev(&hw_path);\n"
            "\t\t\tif (!out)\n"
            "\t\t\t\treturn 0;\n"
            "\t\t} else {\n"
            "\t\t\tout = IS_GMAC1_MODE ? hw_path.virt_dev : hw_path.dev;\n"
            "\t\t}\n"
        )
        hn = replace_once(hn, old_block1, new_block1, "ndo_flow_offload_check block")
        old_block2 = (
            "\t\tif (!fn) {\n"
            "\t\t\tmemcpy(hw_path.eth_dest, eth_hdr(skb)->h_dest, ETH_ALEN);\n"
            "\t\t\tmemcpy(hw_path.eth_src, eth_hdr(skb)->h_source, ETH_ALEN);\n"
            "\t\t} else {\n"
        )
        new_block2 = (
            "\t\tif (!fn) {\n"
            "\t\t\tif (!(hw_path.flags & BIT(DEV_PATH_PPPOE))) {\n"
            "\t\t\t\tmemcpy(hw_path.eth_dest, eth_hdr(skb)->h_dest, ETH_ALEN);\n"
            "\t\t\t\tmemcpy(hw_path.eth_src, eth_hdr(skb)->h_source, ETH_ALEN);\n"
            "\t\t\t}\n"
            "\t\t} else {\n"
        )
        hn = replace_once(hn, old_block2, new_block2, "pppoe mac keep block")
        hn_path.write_text(hn, encoding="utf-8")
        msgs.append("hnat_nf_hook.c: patched (PR #107 PPPoE path validation)")

    # ---- hnat-detect hotplug ----
    hp_path = (
        root / "package/mtk/applications/hnat-detect/files/etc/hotplug.d/iface/99-hnat-detect"
    )
    hp = hp_path.read_text(encoding="utf-8")
    if "IFUPDATE_ADDRESSES" in hp:
        msgs.append("99-hnat-detect: already patched")
    else:
        expected = "#!/bin/sh\n\n/usr/bin/ucode /usr/share/ucode/hnat/detect.uc\n"
        if hp != expected:
            raise SystemExit("patch-be12pro-hnat: 99-hnat-detect content changed")
        hp_path.write_text(
            "#!/bin/sh\n"
            '[ "$ACTION" = "ifup" ] || [ "$ACTION" = "ifupdate" ] || exit 0\n'
            '[ "$ACTION" = "ifupdate" ] && [ -z "$IFUPDATE_ADDRESSES" ] && [ -z "$IFUPDATE_DATA" ] && exit 0\n'
            '[ -n "$INTERFACE" ] && [ "$INTERFACE" != "loopback" ] || exit 0\n'
            "\n"
            "/usr/bin/ucode /usr/share/ucode/hnat/detect.uc\n",
            encoding="utf-8",
        )
        msgs.append("99-hnat-detect: patched (ifupdate handling)")

    # ---- hnat-detect detect.uc ----
    du_path = (
        root
        / "package/mtk/applications/hnat-detect/files/usr/share/ucode/hnat/detect.uc"
    )
    du = du_path.read_text(encoding="utf-8")
    if "IFUPDATE_ADDRESSES" in du:
        msgs.append("detect.uc: already patched")
    else:
        anchor = "if (ACTION != 'reload' && (!INTERFACE || INTERFACE == 'loopback'))\n\texit(0);\n"
        extra = (
            anchor
            + "\n"
            + "if (ACTION == 'ifupdate' && !getenv('IFUPDATE_ADDRESSES') && !getenv('IFUPDATE_DATA'))\n"
            + "\texit(0);\n"
        )
        du = replace_once(du, anchor, extra, "detect.uc ifupdate")
        du_path.write_text(du, encoding="utf-8")
        msgs.append("detect.uc: patched (ifupdate handling)")

    return msgs


def main():
    if len(sys.argv) != 2:
        raise SystemExit("usage: patch-be12pro-hnat.py <openwrt-source-root>")
    for msg in apply_patch(Path(sys.argv[1])):
        print("patch-be12pro-hnat: " + msg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
