#!/usr/bin/env python3
"""把输入法补丁编译成「类覆盖 jar」，并验证上游源码与产物。

共享补丁在 patches/2.9.x/，构建时应用到 cache/src/ 的上游源码再编译。
产物只有几十 KB：只含我们改写的四个类，安装时覆盖进官方 lwjgl.jar 的副本
（步骤见 README）。

用法：
    tools/build.py                 # 构建全部目标
    tools/build.py 2.9.1           # 只构建一个目标
    tools/build.py --check         # 额外做上游等价性与增量校验

官方 jar 默认从 cache/ 读取；缺失时按 --jar 指定，或允许联网下载。
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
CACHE = ROOT / "cache"
OUT = ROOT / "out"
BUILD = ROOT / "build"
PATCHES = ROOT / "patches" / "2.9.x"

TARGETS = {
    "2.9.4-nightly-20150209": {
        "ref": "e4b098c5e20b9f4465e3a5efc34cc40684df259d",
        "jar": {
            "path": "org/lwjgl/lwjgl/lwjgl/2.9.4-nightly-20150209/lwjgl-2.9.4-nightly-20150209.jar",
            "sha1": "697517568c68e78ae0b4544145af031c81082dfe",
            "size": 1047168,
        },
        "platform": {
            "path": "org/lwjgl/lwjgl/lwjgl-platform/2.9.4-nightly-20150209/lwjgl-platform-2.9.4-nightly-20150209.jar",
            "sha1": "b04f3ee8f5e43fa3b162981b50bb72fe1acabb33",
            "size": 22,
        },
        "natives_linux": {
            "path": "org/lwjgl/lwjgl/lwjgl-platform/2.9.4-nightly-20150209/lwjgl-platform-2.9.4-nightly-20150209-natives-linux.jar",
            "sha1": "931074f46c795d2f7b30ed6395df5715cfd7675b",
            "size": 578680,
        },
        "natives_windows": {
            "path": "org/lwjgl/lwjgl/lwjgl-platform/2.9.4-nightly-20150209/lwjgl-platform-2.9.4-nightly-20150209-natives-windows.jar",
            "sha1": "b84d5102b9dbfabfeb5e43c7e2828d98a7fc80e0",
            "size": 613748,
        },
    },
    "2.9.3": {
        "ref": "lwjgl2.9.3",
        "jar": {
            "path": "org/lwjgl/lwjgl/lwjgl/2.9.3/lwjgl-2.9.3.jar",
            "sha1": "3df168ac74e4a8c96562cdff24ad352e255bf89c",
            "size": 1053471,
        },
        "platform": {
            "path": "org/lwjgl/lwjgl/lwjgl-platform/2.9.3/lwjgl-platform-2.9.3.jar",
            "sha1": "b04f3ee8f5e43fa3b162981b50bb72fe1acabb33",
            "size": 22,
        },
        "natives_linux": {
            "path": "org/lwjgl/lwjgl/lwjgl-platform/2.9.3/lwjgl-platform-2.9.3-natives-linux.jar",
            "sha1": "b1eafe80093381c56415731e1d64279e6140bcd0",
            "size": 578675,
        },
        "natives_windows": {
            "path": "org/lwjgl/lwjgl/lwjgl-platform/2.9.3/lwjgl-platform-2.9.3-natives-windows.jar",
            "sha1": "fbc2afb3e288578e9942578decb6291a490549a0",
            "size": 613744,
        },
    },
    "2.9.1": {
        "ref": "lwjgl2.9.1",
        "jar": {
            "path": "org/lwjgl/lwjgl/lwjgl/2.9.1/lwjgl-2.9.1.jar",
            "sha1": "f58c5aabcef0e41718a564be9f8e412fff8db847",
            "size": 1014790,
        },
        "natives_linux": {
            "path": "org/lwjgl/lwjgl/lwjgl-platform/2.9.1/lwjgl-platform-2.9.1-natives-linux.jar",
            "sha1": "aa9aae879af8eb378e22cfc64db56ec2ca9a44d1",
            "size": 571424,
        },
        "natives_windows": {
            "path": "org/lwjgl/lwjgl/lwjgl-platform/2.9.1/lwjgl-platform-2.9.1-natives-windows.jar",
            "sha1": "4c517eca808522457dd95ee8fc1fbcdbb602efbe",
            "size": 611334,
        },
    },
    "2.9.1-nightly-20131120": {
        "ref": "5c288b8d75e912441b1a41a6cd8ac82ede564711",
        "jar": {
            "path": "org/lwjgl/lwjgl/lwjgl/2.9.1-nightly-20131120/lwjgl-2.9.1-nightly-20131120.jar",
            "sha1": "8e4b196ac3cbd364d8bdb245a055db81426a3304",
            "size": 1014767,
        },
        "natives_linux": {
            "path": "org/lwjgl/lwjgl/lwjgl-platform/2.9.1-nightly-20131120/lwjgl-platform-2.9.1-nightly-20131120-natives-linux.jar",
            "sha1": "94860428a5a2c5b5bbd28f0f7a7328cb09e19e61",
            "size": 571429,
        },
        "natives_windows": {
            "path": "org/lwjgl/lwjgl/lwjgl-platform/2.9.1-nightly-20131120/lwjgl-platform-2.9.1-nightly-20131120-natives-windows.jar",
            "sha1": "d2330e003d621521b11dc729a8f8d5aa21875ca7",
            "size": 611339,
        },
    },
    "2.9.0": {
        "ref": "8deac76a5b374ce2f1011c772f989c3368c935d6",
        "jar": {
            "path": "org/lwjgl/lwjgl/lwjgl/2.9.0/lwjgl-2.9.0.jar",
            "sha1": "5654d06e61a1bba7ae1e7f5233e1106be64c91cd",
            "size": 994633,
        },
        "natives_linux": {
            "path": "org/lwjgl/lwjgl/lwjgl-platform/2.9.0/lwjgl-platform-2.9.0-natives-linux.jar",
            "sha1": "2ba5dcb11048147f1a74eff2deb192c001321f77",
            "size": 569061,
        },
        "natives_windows": {
            "path": "org/lwjgl/lwjgl/lwjgl-platform/2.9.0/lwjgl-platform-2.9.0-natives-windows.jar",
            "sha1": "3f11873dc8e84c854ec7c5a8fd2e869f8aaef764",
            "size": 609967,
        },
    },
}

CLASSES = ["WindowsKeyboard", "WindowsDisplay", "LinuxKeyboard", "LinuxDisplay"]


def sha1(path: pathlib.Path) -> str:
    digest = hashlib.sha1()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(*args: str) -> None:
    result = subprocess.run(args, capture_output=True, text=True)
    if result.returncode != 0:
        sys.stderr.write(result.stdout + result.stderr)
        raise SystemExit(f"失败: {' '.join(args)}")


def fetch_cached(
    path: pathlib.Path, extra: str | None, url: str, expected: str
) -> pathlib.Path:
    """cache 命中就直接用；否则从 --jar 复制或联网下载，再用官方 sha1 校验。"""
    if not path.exists():
        if extra:
            source = pathlib.Path(extra)
            if not source.exists():
                raise SystemExit(f"找不到 {source}")
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, path)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            print(f"下载 {url}")
            with urllib.request.urlopen(url, timeout=120) as response:
                path.write_bytes(response.read())
    actual = sha1(path)
    if actual != expected:
        raise SystemExit(f"{path} sha1 不符：{actual} != {expected}")
    return path


def official_jar(target: str, extra: str | None = None) -> pathlib.Path:
    path = CACHE / f"lwjgl-{target}.jar"
    url = f"https://libraries.minecraft.net/{TARGETS[target]['jar']['path']}"
    return fetch_cached(path, extra, url, TARGETS[target]["jar"]["sha1"])


def official_platform(target: str, extra: str | None = None) -> pathlib.Path:
    info = TARGETS[target].get("platform")
    if info is None:
        raise SystemExit(f"{target}: 没有官方 lwjgl-platform 主 jar")
    path = CACHE / f"lwjgl-platform-{target}.jar"
    url = f"https://libraries.minecraft.net/{info['path']}"
    return fetch_cached(path, extra, url, info["sha1"])


def official_natives_linux(target: str, extra: str | None = None) -> pathlib.Path:
    path = CACHE / f"lwjgl-platform-{target}-natives-linux.jar"
    url = f"https://libraries.minecraft.net/{TARGETS[target]['natives_linux']['path']}"
    return fetch_cached(path, extra, url, TARGETS[target]["natives_linux"]["sha1"])


def official_natives_windows(target: str, extra: str | None = None) -> pathlib.Path:
    path = CACHE / f"lwjgl-platform-{target}-natives-windows.jar"
    url = (
        f"https://libraries.minecraft.net/{TARGETS[target]['natives_windows']['path']}"
    )
    return fetch_cached(path, extra, url, TARGETS[target]["natives_windows"]["sha1"])


def fetch_source(target: str, name: str) -> pathlib.Path:
    path = CACHE / "src" / target / f"{name}.java"
    if not path.exists():
        ref = TARGETS[target]["ref"]
        url = f"https://raw.githubusercontent.com/LWJGL/lwjgl/{ref}/src/java/org/lwjgl/opengl/{name}.java"
        path.parent.mkdir(parents=True, exist_ok=True)
        print(f"下载 {url}")
        with urllib.request.urlopen(url, timeout=60) as response:
            path.write_bytes(response.read())
    return path


def stubs() -> pathlib.Path:
    classes = BUILD / "stubs"
    if classes.exists():
        return classes
    classes.mkdir(parents=True)
    sources = sorted((ROOT / "tools" / "stubs").rglob("*.java"))
    run("javac", "--release", "8", "-nowarn", "-d", str(classes), *map(str, sources))
    return classes


def apply_patch(source: str, patch: str, label: str) -> str:
    """应用共享 unified diff；忽略行号，要求每段原文在当前文件中唯一匹配。"""
    lines = source.splitlines()
    suffix = source[len("\n".join(lines)) :]
    hunks: list[tuple[list[str], list[str]]] = []
    old_lines: list[str] | None = None
    new_lines: list[str] = []
    for raw in patch.splitlines():
        if raw.startswith(("--- ", "+++ ")):
            continue
        if raw.startswith("@@"):
            if old_lines is not None:
                hunks.append((old_lines, new_lines))
            old_lines, new_lines = [], []
            continue
        if old_lines is None:
            raise SystemExit(f"{label}: 补丁缺少 @@ 区段")
        tag, body = (raw[:1], raw[1:]) if raw else (" ", "")
        if tag == " ":
            old_lines.append(body)
            new_lines.append(body)
        elif tag == "-":
            old_lines.append(body)
        elif tag == "+":
            new_lines.append(body)
        elif tag == "\\":
            continue
        else:
            raise SystemExit(f"{label}: 无法解析补丁行: {raw!r}")
    if old_lines is not None:
        hunks.append((old_lines, new_lines))
    if not hunks:
        raise SystemExit(f"{label}: 补丁为空")
    for index, (old, new) in enumerate(hunks, 1):
        matches = [
            position
            for position in range(len(lines) - len(old) + 1)
            if lines[position : position + len(old)] == old
        ]
        if len(matches) != 1:
            raise SystemExit(
                f"{label}: 共享补丁第 {index} 段匹配到 {len(matches)} 处，"
                "请检查上游源码或补丁上下文"
            )
        position = matches[0]
        lines[position : position + len(old)] = new
    return "\n".join(lines) + suffix


def javap(class_file: pathlib.Path) -> str:
    result = subprocess.run(
        ["javap", "-p", "-c", str(class_file)],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout


def normalize(text: str) -> str:
    """抹掉常量池编号、指令偏移、分支目标与异常表位置，只比较指令流。"""
    lines = []
    in_switch = False
    in_table = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        # 异常表在不同 javac 之间有无「自覆盖」行，作为编码差异整体跳过
        if in_table:
            if re.match(r"^from\s+to\s+target\s+type$", line) or re.match(
                r"^\d+\s+\d+\s+\d+\s+(Class .*|any)$", line
            ):
                continue
            in_table = False
        if line == "Exception table:":
            in_table = True
            continue
        if in_switch:
            if line == "}":
                in_switch = False
                lines.append("}")
            else:
                lines.append("#T")
            continue
        if line.startswith("lookupswitch") or line.startswith("tableswitch"):
            in_switch = True
            lines.append(line)
            continue
        if re.match(r"^\d+\s+\d+\s+\d+\s+(Class .*|any)$", line):
            lines.append("#T #T #T " + line.split(" ", 3)[3])
            continue
        if re.match(r"^\d+\s+\d+\s+\d+\s+\w+$", line):  # 栈映射帧
            continue
        line = re.sub(r"#\d+", "#N", line)
        # ldc 与 ldc_w 只是常量池索引宽度不同，语义一致
        line = line.replace("ldc_w ", "ldc ")
        line = re.sub(r"// (int|long|float|double) .*$", r"// \1", line)
        if re.match(r"^-?\d+: -?\d+$", line):
            lines.append("#T")
            continue
        line = re.sub(r"^-?\d+:\s*", "", line)
        line = re.sub(r"\s+", " ", line).strip()
        line = re.sub(r"^(if\w+|goto|jsr|goto_w|jsr_w) -?\d+$", r"\1 #T", line)
        if line.startswith("default: "):
            line = "default: #T"
        lines.append(line)
    return "\n".join(lines)


def instruction_diff(
    upstream_class: pathlib.Path, patched_class: pathlib.Path
) -> list[str]:
    """只比较指令流，返回 + / - 行。"""
    old = normalize(javap(upstream_class)).splitlines()
    new = normalize(javap(patched_class)).splitlines()
    return [
        line
        for line in difflib.unified_diff(old, new, lineterm="")
        if line[:1] in "+-" and not line.startswith(("+++", "---"))
    ]


METHOD_LINE = re.compile(r"^  .+?([\w$<>]+)\([^;]*\);$")


def method_bodies(class_file: pathlib.Path) -> dict[str, str]:
    """按 javap 的方法签名把指令流切开，返回 {方法名: 方法体}。"""
    bodies: dict[str, str] = {}
    name: str | None = None
    lines: list[str] = []
    for line in javap(class_file).splitlines():
        match = METHOD_LINE.match(line)
        if match or line == "  static {};":
            if name is not None:
                bodies[name] = "\n".join(lines)
            name, lines = (match.group(1) if match else "<clinit>"), []
        elif name is not None:
            lines.append(line)
    if name is not None:
        bodies[name] = "\n".join(lines)
    return bodies


def changed_methods(
    upstream_class: pathlib.Path, patched_class: pathlib.Path
) -> set[str]:
    """补丁改变了上游 class 的哪些方法；新增和删除的方法也算。"""
    old = method_bodies(upstream_class)
    new = method_bodies(patched_class)
    changed = old.keys() ^ new.keys()
    return changed | {
        name
        for name in old.keys() & new.keys()
        if normalize(old[name]) != normalize(new[name])
    }


def check_patch(upstream: pathlib.Path, patched: pathlib.Path) -> None:
    """补丁只允许改这些方法；具体改法由源码 review 与冒烟测试确认。"""
    relative = pathlib.Path("org/lwjgl/opengl")
    expected = {
        "WindowsKeyboard": {"handleChar"},
        "WindowsDisplay": {
            "update",
            "destroyWindow",
            "updateIme",
            "nSetImeEnabled",
            "grabMouse",
        },
        "LinuxKeyboard": {
            "translateEvent",
            "handleKeyEvent",
            "setICFocus",
            "nSetICFocus",
        },
        "LinuxDisplay": {"destroyWindow", "processEvents", "grabMouse", "updateIme"},
    }
    for name, want in expected.items():
        upstream_class = upstream / relative / f"{name}.class"
        patched_class = patched / relative / f"{name}.class"
        changed = changed_methods(upstream_class, patched_class)
        if changed != want:
            sys.stderr.write(
                "\n".join(instruction_diff(upstream_class, patched_class)) + "\n"
            )
            raise SystemExit(
                f"{name}: 补丁应只改 {', '.join(sorted(want))}，"
                f"实际改了 {', '.join(sorted(changed)) or '无'}"
            )
        print(f"  增量校验通过: {name}.{', '.join(sorted(changed))}")


def compare_with_official(
    target: str, jar: pathlib.Path, work: pathlib.Path
) -> pathlib.Path:
    """用上游源码重编译，逐条比较指令流，证明源码版本对得上、桩类没有副作用。"""
    upstream_classes = work / "upstream"
    upstream_classes.mkdir(parents=True)
    sources = [fetch_source(target, name) for name in CLASSES]
    run(
        "javac",
        "--release",
        "8",
        "-nowarn",
        "-cp",
        f"{stubs()}{os.pathsep}{jar}",
        "-d",
        str(upstream_classes),
        *map(str, sources),
    )
    reference = work / "official"
    reference.mkdir()
    with zipfile.ZipFile(jar) as archive:
        for name in CLASSES:
            member = f"org/lwjgl/opengl/{name}.class"
            archive.extract(member, reference)
    for name in CLASSES:
        built = upstream_classes / "org/lwjgl/opengl" / f"{name}.class"
        official = reference / "org/lwjgl/opengl" / f"{name}.class"
        if normalize(javap(built)) != normalize(javap(official)):
            raise SystemExit(f"{target} {name}: 上游源码重编译结果与官方 class 不一致")
        print(f"  等价性校验通过: {name}")
    return upstream_classes


def build(target: str, jar_override: str | None, check: bool) -> dict:
    jar = official_jar(target, jar_override)
    work = BUILD / target
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)

    upstream = None
    if check:
        print(f"{target}: 校验上游源码")
        upstream = compare_with_official(target, jar, work / "check")

    classes = work / "classes"
    classes.mkdir()
    sources_dir = work / "sources"
    sources_dir.mkdir()
    sources = []
    for name in CLASSES:
        upstream_source = fetch_source(target, name)
        patched_source = apply_patch(
            upstream_source.read_text(),
            (PATCHES / f"{name}.patch").read_text(),
            f"{target}/{name}",
        )
        output = sources_dir / f"{name}.java"
        output.write_text(patched_source)
        sources.append(output)
    run(
        "javac",
        "--release",
        "8",
        "-nowarn",
        "-cp",
        f"{stubs()}{os.pathsep}{jar}",
        "-d",
        str(classes),
        *map(str, sources),
    )

    if check:
        print(f"{target}: 校验补丁")
        check_patch(upstream, classes)

    OUT.mkdir(exist_ok=True)
    output = OUT / f"lwjgl-ime-fix-{target}.jar"
    members = sorted(
        path
        for path in classes.rglob("*.class")
        if path.name.split("$")[0].removesuffix(".class") in CLASSES
    )
    # 固定时间戳，保证同一输入两次构建得到相同的 sha1
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in members:
            info = zipfile.ZipInfo(
                path.relative_to(classes).as_posix(), (1980, 1, 1, 0, 0, 0)
            )
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, path.read_bytes())

    entry = {
        "artifact": output.name,
        "size": output.stat().st_size,
        "sha1": sha1(output),
        "classes": [path.name for path in members],
    }
    return {"target": target, **entry}


def main(argv: list[str]) -> int:
    targets = [arg for arg in argv if not arg.startswith("--") and arg in TARGETS]
    jar_override = None
    if "--jar" in argv:
        position = argv.index("--jar")
        if position + 1 == len(argv):
            raise SystemExit("--jar 后面缺少路径")
        jar_override = argv[position + 1]
    if not targets:
        targets = list(TARGETS)
    check = "--check" in argv

    report = []
    for target in targets:
        print(f"== {target}")
        report.append(build(target, jar_override, check))

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
