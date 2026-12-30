import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

try:
    import yaml
except ImportError:
    yaml = None


ROOT = Path(__file__).resolve().parents[1]
PROFILE = "tenda_be12-pro"


def load_helper():
    path = ROOT / "sh/filogic-build.py"
    spec = importlib.util.spec_from_file_location("filogic_build", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipIf(yaml is None, "PyYAML not available")
class WorkflowContractTests(unittest.TestCase):
    def test_only_tenda_be12_pro_is_built(self):
        workflows = ROOT / ".github/workflows"
        workflow = yaml.safe_load((workflows / "Build filogic.yml").read_text())
        reusable = yaml.safe_load((workflows / "_openwrt-build-device.yml").read_text())
        self.assertEqual(workflow["permissions"], {"contents": "write", "actions": "write"})
        triggers = workflow[True]
        self.assertEqual(set(triggers), {"schedule", "workflow_dispatch"})
        self.assertEqual(
            triggers["workflow_dispatch"]["inputs"]["validation_only"]["default"], False
        )
        jobs = workflow["jobs"]
        self.assertEqual(set(jobs), {"producer", "image", "publish_release"})
        producer, image = jobs["producer"], jobs["image"]
        self.assertEqual(image["needs"], "producer")
        self.assertTrue(producer["with"]["filogic_toolchain_producer"])
        self.assertEqual(producer["with"]["filogic_profile"], PROFILE)
        self.assertEqual(producer["with"]["config_file"], "./config/be12pro.config")
        self.assertEqual(producer["with"]["diy_p2_sh"], "")
        self.assertEqual(image["with"]["config_file"], "./config/be12pro.config")
        self.assertEqual(image["with"]["diy_p2_sh"], "./sh/scripts-part2.sh")
        self.assertEqual(image["with"]["filogic_profile"], PROFILE)
        self.assertEqual(image["with"]["device"], "Tenda-BE12PRO")
        for output in ("source_commit", "filogic_toolchain_key"):
            self.assertIn(output, reusable[True]["workflow_call"]["outputs"])
            self.assertEqual(image["with"][output], "${{ needs.producer.outputs." + output + " }}")
        for option in ("repo_url", "repo_branch"):
            self.assertEqual(image["with"][option], producer["with"][option])
        for removed in (
            "shared_build", "shared_docker", "producer_validation", "sonic_fullcone",
            "cache_toolchain",
        ):
            self.assertNotIn(removed, reusable[True]["workflow_call"]["inputs"])
        publish = jobs["publish_release"]
        self.assertEqual(publish["if"], "${{ success() && !inputs.validation_only }}")
        self.assertEqual(set(publish["needs"]), {"image"})
        publish_step = publish["steps"][-1]
        self.assertEqual(publish_step["uses"], "./.github/actions/openwrt-publish-release")
        self.assertEqual(publish_step["with"]["artifact-pattern"], "firmware-*")
        release_files = publish_step["with"]["release-files"]
        self.assertIn("all-artifacts/firmware-Tenda-BE12PRO/*", release_files)
        self.assertNotIn("GL-MT5000", release_files)
        self.assertNotIn("GL-MT3600BE", release_files)

    def test_reusable_workflow_is_filogic_only(self):
        workflow = yaml.safe_load(
            (ROOT / ".github/workflows/_openwrt-build-device.yml").read_text()
        )
        steps = {step["name"]: step for step in workflow["jobs"]["build"]["steps"]}
        for removed in (
            "Apply Sonic Fullcone patch",
            "Audit shared normalized package intent",
            "Fingerprint shared cache inputs",
            "Cache toolchain",
            "Stage and validate IPQ ImageBuilder producer",
            "Upload IPQ ImageBuilder producer artifact",
            "Extract per-device package lists (shared)",
            "Extract LuCI package list from final build config",
            "Upload AXT package list artifact (shared)",
            "Upload JDC package list artifact (shared)",
            "Upload AXT firmware artifact (shared)",
            "Upload JDC firmware artifact (shared)",
        ):
            self.assertNotIn(removed, steps)
        package_upload = steps["Upload package list artifact"]["with"]
        self.assertEqual(package_upload["name"], "package-list-${{ inputs.device }}")
        self.assertIn("filogic-package-list", package_upload["path"])
        upload = steps["Upload MT7987 toolchain artifact"]["with"]
        download = steps["Download MT7987 toolchain artifact"]["with"]
        self.assertEqual(upload["path"].rstrip("/"), download["path"])
        self.assertEqual(
            upload["name"].replace("steps.filogic-contract.outputs.key", "inputs.filogic_toolchain_key"),
            download["name"],
        )
        self.assertIn("build-tools", steps["Build and archive MT7987 host tools and toolchain"]["run"])
        self.assertIn("stage-images", steps["Verify MT7987 toolchain reuse and firmware"]["run"])
        contract_run = steps["Check MT7987 source and toolchain configuration"]["run"]
        self.assertNotIn("check-dts", contract_run)
        self.assertNotIn("--require-cooling-levels", contract_run)
        self.assertIn(
            "firmware-${{ inputs.device }}",
            steps["Upload firmware artifact"]["with"]["name"],
        )

    def test_repository_only_contains_be12_pro_device_inputs(self):
        configs = sorted(path.name for path in (ROOT / "config").glob("*.config"))
        self.assertEqual(configs, ["be12pro.config", "docker.config"])
        workflow_names = sorted(
            path.name for path in (ROOT / ".github/workflows").glob("*.yml")
        )
        self.assertEqual(
            workflow_names, ["Build filogic.yml", "_openwrt-build-device.yml"]
        )
        for stale in (
            "sh/ipq-imagebuilder-consumer.py",
            "sh/ipq-imagebuilder-producer.py",
            "sh/ipq-shared-build.py",
            "sh/ipq-image-contract.json",
            "tests/test-mt3600be-part1.sh",
            ".github/actions/openwrt-release-firmware/action.yml",
        ):
            self.assertFalse((ROOT / stale).exists(), stale)

    def test_honk_is_enabled_in_be12_pro_config_and_parts(self):
        config = (ROOT / "config/be12pro.config").read_text()
        for symbol in (
            "CONFIG_PACKAGE_honk=y",
            "CONFIG_PACKAGE_luci-app-honk=y",
            "CONFIG_PACKAGE_luci-i18n-daeuniverse-zh-cn=y",
            "CONFIG_PACKAGE_vmlinux-btf-builtin=y",
            "CONFIG_PACKAGE_v2ray-geoip=y",
            "CONFIG_PACKAGE_v2ray-geosite=y",
            "CONFIG_PACKAGE_kmod-veth=y",
            "CONFIG_PACKAGE_kmod-sched-core=y",
            "CONFIG_PACKAGE_kmod-sched-bpf=y",
            "CONFIG_PACKAGE_kmod-nft-core=y",
            "CONFIG_PACKAGE_kmod-nft-queue=y",
            "CONFIG_PACKAGE_kmod-nfnetlink-queue=y",
            "CONFIG_PACKAGE_kmod-nf-conntrack=y",
            "CONFIG_KERNEL_DEBUG_INFO_BTF=y",
            "CONFIG_PACKAGE_luci=y",
        ):
            self.assertIn(symbol, config)
        makefile = (ROOT / "sh/honk-prebuilt.Makefile").read_text()
        self.assertIn("PKG_VERSION:=0.1.0_beta8", makefile)
        self.assertIn("HONK_GIT_TAG:=v0.1.0-beta.8", makefile)
        self.assertIn(
            "PKG_HASH:=909c6fd94bc4b6456638671cc824fe78c40536e3e9a31d7544ecb327abd4b2b8",
            makefile,
        )
        self.assertIn("+libstdcpp", makefile)
        self.assertIn("+vmlinux-btf-builtin", makefile)
        part2_text = (ROOT / "sh/scripts-part2.sh").read_text()
        self.assertIn('["https://github.com/daeuniverse/openwrt-packages"]=""', part2_text)
        self.assertIn("prepare_honk_packages", part2_text)
        part1_text2 = (ROOT / "sh/scripts-part1.sh").read_text()
        self.assertIn("patch-be12pro-hnat.py", part1_text2)
        self.assertTrue((ROOT / "sh/patch-be12pro-hnat.py").is_file())
        self.assertNotIn("be12pro_pppoe_hnat_guard", part2_text)
        readme = (ROOT / "README.md").read_text()
        self.assertIn("HNAT", readme)
        self.assertIn("PPPoE", readme)
        self.assertNotIn("OpenClash", part2_text)
        self.assertNotIn("luci-app-easytier", part2_text)
        part1_text = (ROOT / "sh/scripts-part1.sh").read_text()
        self.assertNotIn("MT3600BE", part1_text)
        self.assertNotIn("AXT-1800", part1_text)
        readme = (ROOT / "README.md").read_text()
        self.assertIn("PR #107", readme)
        self.assertIn("patch-be12pro-hnat", readme)


class ConfigurationTests(unittest.TestCase):
    def tenda_config(self):
        return {
            "TARGET_BOARD": '"mediatek"',
            "TARGET_SUBTARGET": '"filogic"',
            "TARGET_ARCH_PACKAGES": '"aarch64_cortex-a53"',
            "TARGET_mediatek_filogic_DEVICE_tenda_be12-pro": "y",
            "TARGET_ROOTFS_INITRAMFS": "y",
            "TARGET_ROOTFS_SQUASHFS": "y",
            "JSON_OVERVIEW_IMAGE_INFO": "y",
            "USE_APK": "y",
            "MTK_WIFI7_CHIP_MT7992": "y",
            "MTK_WIFI7_SKU_TYPE": '"BE7200"',
            "first_card_name": '"MT7992"',
            "PACKAGE_kmod-mt7992": "y",
        } | {"PACKAGE_" + name: "y" for name in ("luci", "luci-app-mtwifi-cfg")}

    def test_accepts_tenda_be12_pro(self):
        helper = load_helper()
        helper.audit_config(self.tenda_config(), PROFILE)

    def test_rejects_wrong_radio_build_all_and_wrong_device(self):
        helper = load_helper()
        config = self.tenda_config()
        for option, value in (
            ("first_card_name", '"MT7993"'),
            ("PACKAGE_kmod-mt7993", "y"),
            ("MTK_WIFI7_CHIP_MT7993", "y"),
            ("USE_APK", "n"),
            ("ALL_KMODS", "y"),
            ("PACKAGE_luci-app-mtwifi-cfg", "m"),
            ("MTK_WIFI7_SKU_TYPE", '"BE3600"'),
        ):
            with self.subTest(option=option), self.assertRaises(ValueError):
                helper.audit_config(config | {option: value}, PROFILE)
        wrong_device = {
            key: value for key, value in config.items()
            if key != "TARGET_mediatek_filogic_DEVICE_tenda_be12-pro"
        } | {"TARGET_mediatek_filogic_DEVICE_glinet_gl-mt3600be": "y"}
        with self.assertRaises(ValueError):
            helper.audit_config(wrong_device, PROFILE)


class ToolchainRestoreTests(unittest.TestCase):
    def test_reuse_allows_firmware_host_packages_but_checks_producer_stamps(self):
        helper = load_helper()
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)
            bundle = source / "bundle"
            bundle.mkdir()
            contract = {"make": {
                "TOOLCHAIN_DIR_NAME": "toolchain-aarch64_cortex-a53_gcc-14.3.0_musl",
                "tools_enabled": "y",
            }}
            contract_file = source / "contract.json"
            contract_file.write_text(json.dumps(contract))
            (tools, cross) = helper.toolchain_stamps(source, contract)
            host_stamp = tools.with_name(".zstd_installed")
            gcc_stamp = cross.with_name(".gcc_final_installed")
            for stamp in (tools, cross, host_stamp, gcc_stamp):
                stamp.parent.mkdir(parents=True, exist_ok=True)
                stamp.touch()
            (bundle / "installed.json").write_text(
                json.dumps(helper.stamp_snapshot([host_stamp, gcc_stamp]))
            )
            # APK is a firmware host package, installed after the restore.
            tools.with_name(".apk_installed").touch()
            helper.verify_reuse(source, contract_file, bundle)
            host_stamp.unlink()
            with self.assertRaisesRegex(ValueError, r"missing.*\.zstd_installed"):
                helper.verify_reuse(source, contract_file, bundle)
            host_stamp.touch()
            previous = gcc_stamp.stat().st_mtime_ns
            os.utime(gcc_stamp, ns=(previous, previous + 1_000_000_000))
            with self.assertRaisesRegex(ValueError, r"changed.*\.gcc_final_installed"):
                helper.verify_reuse(source, contract_file, bundle)

    def test_rejects_mismatched_contract_and_corrupt_archive_before_extraction(self):
        helper = load_helper()
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)
            bundle = source / "bundle"
            bundle.mkdir()
            contract = source / "contract.json"
            contract.write_text('{"source": "consumer"}')
            producer = bundle / "contract.json"
            producer.write_text('{"source": "producer"}')
            key = hashlib.sha256(producer.read_bytes()).hexdigest()
            with self.assertRaisesRegex(ValueError, "configuration differs"):
                helper.restore_tools(source, contract, bundle, key)
            contract.write_bytes(producer.read_bytes())
            (bundle / "staging.tar.zst").write_bytes(b"corrupt")
            (bundle / "sha256").write_text(hashlib.sha256(b"original archive").hexdigest())
            with self.assertRaisesRegex(ValueError, "archive checksum mismatch"):
                helper.restore_tools(source, contract, bundle, key)
            self.assertFalse((source / "staging_dir").exists())


class ImageTests(unittest.TestCase):
    MANIFEST = (
        "kmod-mt7992 - 1\n"
        "luci - 1\n"
        "luci-app-mtwifi-cfg - 1\n"
        "luci-app-turboacc-mtk - 1\n"
        "luci-app-vantage - 1\n"
        "luci-app-vantage-aps - 1\n"
        "luci-theme-vantage - 1\n"
        "honk - 1\n"
        "luci-app-honk - 1\n"
        "luci-lib-daeuniverse - 1\n"
        "vmlinux-btf-builtin - 1\n"
    )

    def make_output(self, directory, *, generic_manifest):
        target = "openwrt-mediatek-filogic"
        prefix = f"{target}-{PROFILE}"
        manifest = (target if generic_manifest else prefix) + ".manifest"
        records = {}

        def write(name, content):
            (directory / name).write_bytes(content)
            records[name] = hashlib.sha256(content).hexdigest()

        write(manifest, self.MANIFEST.encode())
        images = []
        for suffix, kind, filesystem, content in (
            ("initramfs-kernel.bin", "kernel", "initramfs", b"initramfs image"),
            ("squashfs-sysupgrade.bin", "sysupgrade", "squashfs", b"sysupgrade image"),
        ):
            name = f"{prefix}-{suffix}"
            write(name, content)
            images.append({"name": name, "sha256": records[name], "type": kind,
                           "filesystem": filesystem})
        profiles = {"target": "mediatek/filogic", "arch_packages": "aarch64_cortex-a53",
                    "profiles": {PROFILE: {"image_prefix": prefix, "images": images}}}
        write("profiles.json", json.dumps(profiles).encode())
        for name in ("config.buildinfo", "feeds.buildinfo", "version.buildinfo"):
            write(name, b"build metadata")
        write("mt7987-ram-comb-bl2.bin", b"common helper")
        (directory / "sha256sums").write_text(
            "".join(f"{digest} *{name}\n" for name, digest in records.items())
        )
        return prefix, manifest, images

    def test_single_device_manifests_validate_and_stage_with_unique_names(self):
        helper = load_helper()
        for generic in (True, False):
            with self.subTest(generic=generic), tempfile.TemporaryDirectory() as tmp:
                directory = Path(tmp) / "input"
                directory.mkdir()
                prefix, original, _ = self.make_output(directory, generic_manifest=generic)
                firmware, package_list = Path(tmp) / "firmware", Path(tmp) / "package-list"
                packageinfo = Path(tmp) / "packageinfo"
                packageinfo.write_text("Package: kmod-hwmon-pwmfan\n@@\n")
                manifest = dict(line.split(" - ", 1) for line in
                                (directory / original).read_text().splitlines())
                installed = manifest | {"kmod-hwmon-pwmfan": "1"}
                with mock.patch.object(helper, "sysupgrade_packages", return_value=installed):
                    helper.stage_images(directory, PROFILE, firmware, package_list,
                                        unsquashfs="unsquashfs4", packageinfo=packageinfo)
                self.assertTrue((directory / original).is_file())
                self.assertTrue((firmware / f"{prefix}.manifest").is_file())
                self.assertFalse((firmware / "mt7987-ram-comb-bl2.bin").exists())
                summed = {
                    line.split()[1].removeprefix("*")
                    for line in (firmware / "sha256sums").read_text().splitlines()
                }
                self.assertEqual(summed, {path.name for path in firmware.iterdir()} - {"sha256sums"})
                helper.verify_images(firmware, PROFILE)
                self.assertEqual((package_list / "packages.txt").read_text().splitlines(), [
                    "luci-app-honk", "luci-app-mtwifi-cfg", "luci-app-turboacc-mtk",
                    "luci-app-vantage", "luci-app-vantage-aps",
                ])
                self.assertEqual((package_list / "packages-full.txt").read_text().splitlines(),
                                 sorted(installed))
                self.assertIn("kmod-hwmon-pwmfan - 1", (firmware / f"{prefix}.manifest").read_text())
                for pkg in (
                    "honk", "luci-app-honk", "luci-lib-daeuniverse",
                    "vmlinux-btf-builtin", "luci-app-vantage", "luci-theme-vantage",
                ):
                    with self.subTest(missing_custom=pkg):
                        bad_dir = Path(tmp) / f"missing-{pkg}"
                        bad_dir.mkdir()
                        self.make_output(bad_dir, generic_manifest=False)
                        bad_manifest = bad_dir / f"{prefix}.manifest"
                        bad_manifest.write_text(
                            "".join(
                                line for line in bad_manifest.read_text().splitlines(keepends=True)
                                if line.split()[0] != pkg
                            )
                        )
                        bad_sha = hashlib.sha256(bad_manifest.read_bytes()).hexdigest()
                        bad_sums = bad_dir / "sha256sums"
                        bad_sums.write_text(
                            "".join(
                                f"{bad_sha} *{prefix}.manifest\n"
                                if line.endswith(f"*{prefix}.manifest")
                                else line + "\n"
                                for line in bad_sums.read_text().splitlines()
                            )
                        )
                        with self.assertRaisesRegex(ValueError, pkg):
                            helper.verify_images(bad_dir, PROFILE)
                with mock.patch.object(helper, "sysupgrade_packages",
                                       return_value=installed | {"honk": "wrong-version"}):
                    with self.assertRaisesRegex(ValueError, "sysupgrade APK versions.*honk"):
                        helper.stage_images(directory, PROFILE, firmware, package_list,
                                            unsquashfs="unsquashfs4", packageinfo=packageinfo)

    def test_manifest_with_foreign_wifi_driver_is_rejected(self):
        helper = load_helper()
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            prefix, original, _ = self.make_output(directory, generic_manifest=False)
            manifest = directory / original
            manifest.write_text(manifest.read_text() + "kmod-mt7993 - 1\n")
            digest = hashlib.sha256(manifest.read_bytes()).hexdigest()
            sums = directory / "sha256sums"
            sums.write_text(
                "".join(
                    f"{digest} *{original}\n"
                    if line.endswith(f"*{original}")
                    else line + "\n"
                    for line in sums.read_text().splitlines()
                )
            )
            with self.assertRaisesRegex(ValueError, "unsupported device"):
                helper.verify_images(directory, PROFILE)

    def test_selected_packages_use_apk_abi_names_and_reject_missing_apps(self):
        helper = load_helper()
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            config, pkginfo = directory / "config", directory / "packageinfo"
            config.write_text("CONFIG_PACKAGE_libnghttp2=y\nCONFIG_PACKAGE_luci-app-honk=y\n"
                              "CONFIG_PACKAGE_tt_feature=y\n")
            pkginfo.write_text("Package: libnghttp2\nABI-Version: 14\n@@\n"
                               "Package: luci-app-honk\n@@\n")
            helper.check_buildinfo(config, pkginfo, {"libnghttp2-14", "luci-app-honk"})
            with self.assertRaisesRegex(ValueError, "missing selected packages: luci-app-honk"):
                helper.check_buildinfo(config, pkginfo, {"libnghttp2-14"})

    def test_bad_checksum_or_missing_advertised_image_fails(self):
        helper = load_helper()
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            _, _, images = self.make_output(directory, generic_manifest=True)
            image = directory / images[0]["name"]
            image.write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "checksum"):
                helper.verify_images(directory, PROFILE)
            image.unlink()
            with self.assertRaisesRegex(ValueError, "missing"):
                helper.verify_images(directory, PROFILE)


if __name__ == "__main__":
    unittest.main()
