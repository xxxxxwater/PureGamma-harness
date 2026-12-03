import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import oci


class DesktopPackageTests(unittest.TestCase):
    tag = "puregamma-harness-v0.2.1-rc.2-purge.2"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.package = Path(tmp.name, "package")
        suffixes = ("windows-x64.exe", "macos-x64.zip", "macos-arm64.zip")
        self.names = [f"{self.tag}-{suffix}" for suffix in suffixes]
        self.assets = [
            {"name": name, "size": len(name), "digest": "sha256:" + hashlib.sha256(name.encode()).hexdigest()}
            for name in self.names
        ]

    @staticmethod
    def fake_download(argv, *, check):
        name = argv[argv.index("--pattern") + 1]
        Path(argv[-1], name).write_text(name)

    def stage(self, assets):
        with patch.object(oci.subprocess, "run", side_effect=self.fake_download):
            oci.download(self.tag, assets, self.package)
        layers = [
            {
                "annotations": {"org.opencontainers.image.title": p.name},
                "mediaType": {
                    ".exe": "application/vnd.microsoft.portable-executable",
                    ".zip": "application/zip",
                    "": "text/plain",
                }[p.suffix],
                "size": p.stat().st_size,
                "digest": "sha256:" + oci.sha256(p),
            }
            for p in self.package.iterdir()
        ]
        self.write_manifest(layers)
        return layers

    def write_manifest(self, layers, artifact_type="application/vnd.puregamma.harness.desktop.v1"):
        (self.package / "manifest.json").write_text(json.dumps({"artifactType": artifact_type, "layers": layers}))

    def test_all_release_architectures_are_downloaded_and_verified(self):
        self.stage(self.assets + [{"name": "unrelated-source.zip", "size": 10}])
        oci.verify(self.tag, self.assets, self.package)
        checksum_lines = (self.package / "SHA256SUMS").read_text().splitlines()
        self.assertEqual([line.split("  ")[1] for line in checksum_lines], self.names)
        self.assertFalse((self.package / "unrelated-source.zip").exists())

    def test_legacy_two_platform_release_without_asset_digests(self):
        assets = [{k: v for k, v in asset.items() if k != "digest"} for asset in self.assets[:2]]
        self.stage(assets)
        oci.verify(self.tag, assets, self.package)

    def test_partial_release_and_empty_arm_archive_are_rejected(self):
        empty_arm = self.assets[:2] + [dict(self.assets[2], size=0)]
        for assets in (self.assets[1:], [self.assets[0], self.assets[2]], empty_arm):
            with self.subTest(assets=assets), self.assertRaises(ValueError):
                oci.release_files(self.tag, assets)

    def test_release_digest_is_checked_before_publishing(self):
        assets = self.assets[:2] + [dict(self.assets[2], digest="sha256:" + "0" * 64)]
        with self.assertRaisesRegex(ValueError, "Downloaded asset differs"):
            self.stage(assets)
        self.assertFalse((self.package / "SHA256SUMS").exists())

    def test_mislabeled_manifest_and_layer_media_types_are_rejected(self):
        layers = self.stage(self.assets)
        self.write_manifest(layers, artifact_type="application/example")
        with self.assertRaisesRegex(ValueError, "artifact type"):
            oci.verify(self.tag, self.assets, self.package)
        for index, layer in enumerate(layers):
            name = layer["annotations"]["org.opencontainers.image.title"]
            with self.subTest(layer=name):
                wrong_type = dict(layer, mediaType="application/octet-stream")
                self.write_manifest([*layers[:index], wrong_type, *layers[index + 1:]])
                with self.assertRaisesRegex(ValueError, "media type"):
                    oci.verify(self.tag, self.assets, self.package)

    def test_swapped_layer_names_missing_layer_and_wrong_size_are_rejected(self):
        layers = self.stage(self.assets)
        by_title = {layer["annotations"]["org.opencontainers.image.title"]: layer for layer in layers}
        arm, intel = by_title[self.names[2]], by_title[self.names[1]]
        others = [layer for layer in layers if layer not in (arm, intel)]
        invalid = (
            [*others, intel],
            [*others, intel, intel],
            [*others, arm, dict(intel, size=intel["size"] + 1)],
            [*others, dict(arm, annotations=intel["annotations"]), dict(intel, annotations=arm["annotations"])],
        )
        for case in invalid:
            self.write_manifest(case)
            with self.assertRaises(ValueError):
                oci.verify(self.tag, self.assets, self.package)
