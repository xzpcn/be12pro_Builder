import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def load_helper():
    path = ROOT / "sh/patch-be12pro-hnat.py"
    spec = importlib.util.spec_from_file_location("patch_be12pro_hnat", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


HN_HEAD = "#include <linux/if_bridge.h>\n\n"
HN_BODY = (
    "static unsigned int mtk_hnat_nf_post_routing(\n"
    "\tstruct sk_buff *skb)\n"
    "{\n"
    "\tbool is_virt_dev = false;\n"
    "\n"
    "\tif (out->netdev_ops->ndo_flow_offload_check) {\n"
    "\t\tout->netdev_ops->ndo_flow_offload_check(&hw_path);\n"
    "\n"
    "\t\tout = (IS_GMAC1_MODE) ? hw_path.virt_dev : hw_path.dev;\n"
    "\t}\n"
    "\n"
    "\t\tif (!fn) {\n"
    "\t\t\tmemcpy(hw_path.eth_dest, eth_hdr(skb)->h_dest, ETH_ALEN);\n"
    "\t\t\tmemcpy(hw_path.eth_src, eth_hdr(skb)->h_source, ETH_ALEN);\n"
    "\t\t} else {\n"
)
HOTPLUG = "#!/bin/sh\n\n/usr/bin/ucode /usr/share/ucode/hnat/detect.uc\n"
DETECT = (
    "if (index([ 'ifup', 'ifupdate' ], ACTION) < 0)\n"
    "\texit(0);\n"
    "\n"
    "if (ACTION != 'reload' && (!INTERFACE || INTERFACE == 'loopback'))\n"
    "\texit(0);\n"
)


def make_tree(base, *, hn_body=HN_BODY, hotplug=HOTPLUG, detect=DETECT):
    hn = base / "target/linux/mediatek/files-6.12/drivers/net/ethernet/mediatek/mtk_hnat/hnat_nf_hook.c"
    hp = base / "package/mtk/applications/hnat-detect/files/etc/hotplug.d/iface/99-hnat-detect"
    du = base / "package/mtk/applications/hnat-detect/files/usr/share/ucode/hnat/detect.uc"
    for path in (hn, hp, du):
        path.parent.mkdir(parents=True, exist_ok=True)
    hn.write_text(HN_HEAD + hn_body, encoding="utf-8")
    hp.write_text(hotplug, encoding="utf-8")
    du.write_text(detect, encoding="utf-8")
    return hn, hp, du


class HnatPatchTests(unittest.TestCase):
    def test_applies_pr107_adaptation_and_is_idempotent(self):
        helper = load_helper()
        with tempfile.TemporaryDirectory() as tmp:
            hn, hp, du = make_tree(Path(tmp))
            msgs = helper.apply_patch(Path(tmp))
            self.assertEqual(len(msgs), 3)
            text = hn.read_text(encoding="utf-8")
            self.assertIn("#include <linux/if_arp.h>", text)
            self.assertIn("hnat_pppoe_path_dev", text)
            self.assertIn("bool ppp_path = out->type == ARPHRD_PPP;", text)
            self.assertIn("hw_path.flags |= BIT(DEV_PATH_ETHERNET);", text)
            self.assertIn("if (err < 0 || !(hw_path.flags & BIT(DEV_PATH_PPPOE)))", text)
            self.assertIn("if (!(hw_path.flags & BIT(DEV_PATH_PPPOE))) {", text)
            hp_text = hp.read_text(encoding="utf-8")
            self.assertIn('"ifupdate"', hp_text)
            self.assertIn("IFUPDATE_ADDRESSES", hp_text)
            self.assertIn("IFUPDATE_ADDRESSES", du.read_text(encoding="utf-8"))
            before = (text, hp_text, du.read_text(encoding="utf-8"))
            msgs2 = helper.apply_patch(Path(tmp))
            self.assertTrue(all("already patched" in m for m in msgs2), msgs2)
            self.assertEqual(before, (hn.read_text(encoding="utf-8"), hp.read_text(encoding="utf-8"), du.read_text(encoding="utf-8")))

    def test_missing_anchor_fails_loudly(self):
        helper = load_helper()
        with tempfile.TemporaryDirectory() as tmp:
            hn, hp, du = make_tree(Path(tmp), hn_body=HN_BODY.replace("if (!fn) {", "if (fn) {"))
            with self.assertRaises(SystemExit) as ctx:
                helper.apply_patch(Path(tmp))
            self.assertIn("anchor", str(ctx.exception))

    def test_unknown_hotplug_content_fails(self):
        helper = load_helper()
        with tempfile.TemporaryDirectory() as tmp:
            hn, hp, du = make_tree(Path(tmp), hotplug="#!/bin/sh\nexit 0\n")
            hn_body_ok = True
            with self.assertRaises(SystemExit) as ctx:
                helper.apply_patch(Path(tmp))
            self.assertIn("99-hnat-detect", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
