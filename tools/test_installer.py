#!/usr/bin/env python3
"""installer jar 的集成测试。

运行前先执行 tools/build.py、tools/installer.py，产出
out/lwjgl2-ime-fix-installer-<VERSION>.jar。

用法：
    python3 tools/test_installer.py
"""

from __future__ import annotations

import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from build import (
    OUT,
    ROOT,
    TARGETS,
    official_jar,
    official_natives_linux,
    official_natives_windows,
    official_platform,
    sha1,
)

VERSION = (ROOT / "VERSION").read_text().strip()
INSTALLER = OUT / f"lwjgl2-ime-fix-installer-{VERSION}.jar"
TEMP_DIR = "/tmp/opencode" if pathlib.Path("/tmp/opencode").is_dir() else None


def temp_dir():
    return tempfile.TemporaryDirectory(dir=TEMP_DIR)


def official_files(target: str) -> list[tuple[pathlib.Path, str]]:
    info = TARGETS[target]
    files = [
        (official_jar(target), info["jar"]["path"]),
        (official_natives_linux(target), info["natives_linux"]["path"]),
        (official_natives_windows(target), info["natives_windows"]["path"]),
    ]
    if "platform" in info:
        files.append((official_platform(target), info["platform"]["path"]))
    return files


def stage_root(directory: pathlib.Path) -> pathlib.Path:
    root = directory / "mc"
    libraries = root / "libraries"
    libraries.mkdir(parents=True)
    for target in TARGETS:
        for source, relative in official_files(target):
            destination = libraries / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)
    return root


def run_installer(root: pathlib.Path, target: str, **env_overrides: str):
    env = os.environ.copy()
    env.update(env_overrides)
    return subprocess.run(
        [
            "java",
            "-jar",
            str(INSTALLER),
            "--minecraft-dir",
            str(root),
            "--lwjgl-version",
            target,
        ],
        capture_output=True,
        text=True,
        env=env,
    )


def output_entries(template: dict) -> list[dict]:
    entries = []
    for library in template["libraries"]:
        downloads = library["downloads"]
        if "artifact" in downloads:
            entries.append(downloads["artifact"])
        entries.extend(downloads.get("classifiers", {}).values())
    return entries


class InstallerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not INSTALLER.is_file():
            raise SystemExit(f"找不到 {INSTALLER}，先运行 tools/installer.py")
        with zipfile.ZipFile(INSTALLER) as archive:
            cls.profile = json.loads(archive.read("install_profile.json"))
            cls.templates = {
                target: json.loads(archive.read(f"versions/{target}/version.json"))
                for target in TARGETS
            }
            cls.patch_data = {
                target: archive.read(f"data/lwjgl-ime-fix-{target}.jar")
                for target in TARGETS
            }

    def test_embedded_contract(self) -> None:
        self.assertEqual(self.profile["spec"], 1)
        self.assertEqual(self.profile["profile"], "lwjgl2-ime-fix")
        self.assertEqual(self.profile["version"], VERSION)
        self.assertIn("releaseTime", self.profile)
        for template in self.templates.values():
            self.assertEqual(template["releaseTime"], self.profile["releaseTime"])
        self.assertEqual(set(self.profile["targets"]), set(TARGETS))
        for target, target_profile in self.profile["targets"].items():
            self.assertEqual(
                target_profile["versionJson"], f"/versions/{target}/version.json"
            )
            by_name = {
                library["name"]: library["downloads"]
                for library in target_profile["libraries"]
            }
            self.assertEqual(
                set(by_name),
                {
                    f"org.lwjgl.lwjgl:lwjgl:{target}",
                    f"org.lwjgl.lwjgl:lwjgl-platform:{target}",
                },
            )
            lwjgl = by_name[f"org.lwjgl.lwjgl:lwjgl:{target}"]["artifact"]
            self.assertEqual(lwjgl["path"], TARGETS[target]["jar"]["path"])
            self.assertEqual(lwjgl["sha1"], TARGETS[target]["jar"]["sha1"])
            self.assertEqual(lwjgl["size"], TARGETS[target]["jar"]["size"])
            platform = by_name[f"org.lwjgl.lwjgl:lwjgl-platform:{target}"]
            self.assertIn("natives-linux", platform["classifiers"])
            self.assertIn("natives-windows", platform["classifiers"])
            self.assertNotIn("natives-osx", platform["classifiers"])
            if "platform" in TARGETS[target]:
                self.assertEqual(
                    platform["artifact"]["path"], TARGETS[target]["platform"]["path"]
                )
                self.assertEqual(
                    platform["artifact"]["sha1"], TARGETS[target]["platform"]["sha1"]
                )
            else:
                self.assertNotIn("artifact", platform)

        fixed_rules = [
            {"action": "allow"},
            {"action": "disallow", "os": {"name": "osx"}},
        ]
        for target, template in self.templates.items():
            self.assertEqual(set(template), {"id", "releaseTime", "libraries"})
            self.assertEqual(template["id"], f"lwjgl2-ime-fix-{target}-{VERSION}")
            libraries = template["libraries"]
            self.assertEqual(len(libraries), 2)
            self.assertEqual(libraries[0]["rules"], fixed_rules)
            self.assertEqual(libraries[1]["rules"], fixed_rules)
            self.assertEqual(
                libraries[1]["natives"],
                {"linux": "natives-linux", "windows": "natives-windows"},
            )
            self.assertEqual(libraries[1]["extract"], {"exclude": ["META-INF/"]})
            patched = f"{target}-{VERSION}-ime-fix"
            self.assertEqual(libraries[0]["name"], f"org.lwjgl.lwjgl:lwjgl:{patched}")
            self.assertEqual(
                libraries[1]["name"], f"org.lwjgl.lwjgl:lwjgl-platform:{patched}"
            )
            platform = libraries[1]["downloads"]
            if "platform" in TARGETS[target]:
                self.assertIn("artifact", platform)
                self.assertEqual(
                    platform["artifact"]["sha1"], TARGETS[target]["platform"]["sha1"]
                )
            else:
                self.assertNotIn("artifact", platform)
            entries = output_entries(template)
            self.assertEqual(len(entries), 4 if "platform" in TARGETS[target] else 3)
            for entry in entries:
                self.assertEqual(entry["url"], "")
                self.assertIn(patched, entry["path"])
                self.assertTrue(entry["path"].endswith(".jar"))
                self.assertEqual(len(entry["sha1"]), 40)
                self.assertGreater(entry["size"], 0)

    def test_install_success_and_idempotent(self) -> None:
        with temp_dir() as text:
            temporary = pathlib.Path(text)
            root = stage_root(temporary)
            libraries = root / "libraries"
            for target, template in self.templates.items():
                result = run_installer(root, target)
                self.assertEqual(result.returncode, 0, result.stderr)
                first_hashes = {}
                for entry in output_entries(template):
                    path = libraries / entry["path"]
                    self.assertTrue(path.is_file(), path)
                    self.assertEqual(sha1(path), entry["sha1"])
                    self.assertEqual(path.stat().st_size, entry["size"])
                    first_hashes[entry["path"]] = sha1(path)

                mtimes = {}
                for entry in output_entries(template):
                    path = libraries / entry["path"]
                    os.utime(path, (1, 1))
                    mtimes[entry["path"]] = path.stat().st_mtime_ns

                result = run_installer(root, target, TZ="America/Los_Angeles")
                self.assertEqual(result.returncode, 0, result.stderr)
                for entry in output_entries(template):
                    path = libraries / entry["path"]
                    self.assertEqual(sha1(path), first_hashes[entry["path"]])
                    self.assertEqual(path.stat().st_mtime_ns, mtimes[entry["path"]])

                # 校验生成内容：类覆盖、Linux marker 清零、辅助库追加
                lwjgl_output = (
                    libraries
                    / template["libraries"][0]["downloads"]["artifact"]["path"]
                )
                patch = zipfile.ZipFile(io.BytesIO(self.patch_data[target]))
                with zipfile.ZipFile(lwjgl_output) as generated:
                    for name in patch.namelist():
                        if not name.startswith("META-INF/"):
                            self.assertEqual(generated.read(name), patch.read(name))
                platform_downloads = template["libraries"][1]["downloads"]
                if "artifact" in platform_downloads:
                    self.assertEqual(
                        (
                            libraries / platform_downloads["artifact"]["path"]
                        ).read_bytes(),
                        official_platform(target).read_bytes(),
                    )
                linux_path = (
                    libraries
                    / platform_downloads["classifiers"]["natives-linux"]["path"]
                )
                with zipfile.ZipFile(linux_path) as generated:
                    self.assertNotIn(b"@im=none\x00", generated.read("liblwjgl.so"))
                    self.assertNotIn(b"@im=none\x00", generated.read("liblwjgl64.so"))
                    self.assertIn("liblwjgl2_ime_fix.so", generated.namelist())
                    self.assertIn("liblwjgl2_ime_fix64.so", generated.namelist())
                    for info in generated.infolist():
                        self.assertEqual(info.extra, b"")
                        self.assertEqual(info.date_time, (1980, 1, 1, 0, 0, 0))
                windows_path = (
                    libraries
                    / platform_downloads["classifiers"]["natives-windows"]["path"]
                )
                with zipfile.ZipFile(windows_path) as generated:
                    self.assertIn("lwjgl2_ime_fix.dll", generated.namelist())
                    self.assertIn("lwjgl2_ime_fix64.dll", generated.namelist())

    def test_corrupt_output_regenerated(self) -> None:
        with temp_dir() as text:
            root = stage_root(pathlib.Path(text))
            libraries = root / "libraries"
            target = "2.9.4-nightly-20150209"
            result = run_installer(root, target)
            self.assertEqual(result.returncode, 0, result.stderr)
            entry = output_entries(self.templates[target])[0]
            path = libraries / entry["path"]
            path.write_bytes(b"broken")
            result = run_installer(root, target)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(sha1(path), entry["sha1"])
            self.assertEqual(path.stat().st_size, entry["size"])

    def test_missing_input_fails_even_with_existing_outputs(self) -> None:
        with temp_dir() as text:
            root = stage_root(pathlib.Path(text))
            target = "2.9.1"
            result = run_installer(root, target)
            self.assertEqual(result.returncode, 0, result.stderr)
            output = (
                root / "libraries" / output_entries(self.templates[target])[0]["path"]
            )
            before = output.read_bytes()
            (root / "libraries" / TARGETS[target]["jar"]["path"]).unlink()
            result = run_installer(root, target)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Missing", result.stderr)
            self.assertEqual(output.read_bytes(), before)

    def test_missing_input_fails(self) -> None:
        with temp_dir() as text:
            root = stage_root(pathlib.Path(text))
            target = "2.9.4-nightly-20150209"
            (root / "libraries" / TARGETS[target]["jar"]["path"]).unlink()
            result = run_installer(root, target)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Missing", result.stderr)
            for entry in output_entries(self.templates[target]):
                self.assertFalse((root / "libraries" / entry["path"]).exists())

    def test_corrupt_input_fails(self) -> None:
        with temp_dir() as text:
            root = stage_root(pathlib.Path(text))
            target = "2.9.1"
            path = root / "libraries" / TARGETS[target]["natives_linux"]["path"]
            data = bytearray(path.read_bytes())
            data[-1] ^= 0xFF
            path.write_bytes(data)
            result = run_installer(root, target)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("sha1 mismatch", result.stderr)
            for entry in output_entries(self.templates[target]):
                self.assertFalse((root / "libraries" / entry["path"]).exists())

    def test_help_lists_all_targets(self) -> None:
        result = subprocess.run(
            ["java", "-jar", str(INSTALLER), "--help"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Usage:", result.stdout)
        for target in TARGETS:
            self.assertIn(target, result.stdout)

    def test_invalid_arguments_fail(self) -> None:
        with temp_dir() as text:
            root = stage_root(pathlib.Path(text))
            result = run_installer(root, "3.0.0")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Unsupported lwjgl version", result.stderr)
            result = subprocess.run(
                ["java", "-jar", str(INSTALLER)], capture_output=True, text=True
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Missing --minecraft-dir", result.stderr)
            missing = root / "missing"
            result = subprocess.run(
                [
                    "java",
                    "-jar",
                    str(INSTALLER),
                    "--minecraft-dir",
                    str(missing),
                    "--lwjgl-version",
                    "2.9.1",
                ],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Minecraft directory does not exist", result.stderr)


if __name__ == "__main__":
    unittest.main()
