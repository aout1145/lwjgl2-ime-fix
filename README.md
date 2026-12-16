# lwjgl2-ime-fix

LWJGL 2.9.x 的输入法修复分支，让 Minecraft 老版本在 Windows / Linux 上能输入中文，
并在游玩中不被输入法吃掉按键。

| 版本线 | 覆盖的 Minecraft | 官方 lwjgl jar sha1 |
|---|---|---|
| `2.9.4-nightly-20150209` | 1.8.2-pre7 – 1.12.2（Windows / Linux） | `697517568c68e78ae0b4544145af031c81082dfe` |
| `2.9.3` | 1.8.2-pre5 – 1.8.2-pre6（Windows / Linux） | `3df168ac74e4a8c96562cdff24ad352e255bf89c` |
| `2.9.1` | 14w02a – 1.8.2-pre4（Windows / Linux） | `f58c5aabcef0e41718a564be9f8e412fff8db847` |
| `2.9.1-nightly-20131120` | 13w47a – 1.7.4（Windows / Linux） | `8e4b196ac3cbd364d8bdb245a055db81426a3304` |
| `2.9.0` | 1.7.2 及更早（Windows / Linux） | `5654d06e61a1bba7ae1e7f5233e1106be64c91cd` |

仅覆盖 Windows / Linux；macOS 与 1.13+ 不在本分支范围内，见「待做」与「不解决」。

## 改了什么

### Windows

- **输入法字符被丢弃**：输入法提交的 `WM_CHAR` 改为按按下事件入队（`keyCode` 保持 0）；
  `WM_CHAR` 落在 keyup 之后时，先刷出抬起事件再单独入队。
- **游玩中按键被输入法吃掉**：抓取鼠标且不在文字输入时关闭窗口 IME，释放鼠标或销毁
  窗口前恢复。抓取期间只有 repeat events 从关到开才视为 mod 主动打开文字输入并保留
  输入法。由 natives-windows jar 里的辅助 DLL 实现，加载失败时退回 IME 常开。

### Linux

- **输入法无法使用**：生成的 `liblwjgl*.so` 抹掉 `@im=none`，Java 侧正常接收 XIM 事件。
- **输入法提交字符异常**：被 `XFilterEvent` 命中的普通按键丢弃；XIM 提交产生的合成字符
  按按下事件入队，不参与 repeat 判定，也不写入按键按下状态。
- **游玩中按键被输入法吃掉**：游玩中按键不交给输入法，同时通过 natives-linux jar 里的
  辅助库切换 XIC 焦点；辅助库加载或调用失败时退回只跳过 `XFilterEvent`。

Windows 与 Linux 都用「抓取沿 + repeat 变化」判断文字输入：抓取中不打开
`Keyboard.enableRepeatEvents(true)` 的 mod 拿不到中文输入。

## 产物

Release 只发布 `out/lwjgl2-ime-fix-installer-<版本>.jar`，`<版本>` 取自仓库根目录的
`VERSION` 文件。jar 内嵌五条版本线的类补丁、辅助库、`install_profile.json` 和
`versions/<lwjgl版本>/version.json`。

installer 代码兼容 Java 8，不引入第三方依赖，不做 GUI、不联网、不写 `versions/`，
也不改父版本 JSON 或 `launcher_profiles.json`。生成到 `libraries/` 的补丁库是确定性
输出：安装器直接写固定时间、无 extra field 的 STORED zip 条目，不依赖 JDK 的
`ZipOutputStream` 行为，Java 8u51 与 17+ 的产物字节一致；`sha1` / `size` 固定写在内嵌
`version.json` 中。installer 的输出与错误信息统一为英文 ASCII，不受平台默认编码影响。

## 接入启动器

启动器读取 installer jar 根目录的 `install_profile.json`，按 `--lwjgl-version` 选择
`targets.<lwjgl版本>`。每条线的 `libraries` 用标准 Mojang library 结构列出需要预先
下载到 `<root>/libraries/` 并校验 `sha1` / `size` 的官方库。`2.9.3` 与
`2.9.4-nightly-20150209` 另有 22 字节的 `lwjgl-platform` 空主 jar；其余版本线的
`lwjgl-platform` 只有 Linux/Windows 两个 classifiers。

调用 installer：

```bash
java -jar lwjgl2-ime-fix-installer-0.1.2.jar \
    --minecraft-dir <root> \
    --lwjgl-version <2.9.0|2.9.1-nightly-20131120|2.9.1|2.9.3|2.9.4-nightly-20150209>
```

- 支持 `--help`；失败时非 0 退出并在 stderr 打印原因。
- 按清单定位并校验输入文件，缺失或不符直接报错；目标文件已存在且校验通过时跳过生成。
- 在 `<root>/libraries/` 的补丁坐标下生成补丁库，版本串为
  `<上游版本>-<补丁版本>-ime-fix`：`lwjgl-*.jar`、仅 `2.9.3` 与
  `2.9.4-nightly-20150209` 才有的 `lwjgl-platform-*.jar`，以及打过补丁并附带辅助库的
  Linux/Windows natives jar。
- 生成后按内嵌 `version.json` 核对 `sha1` / `size`，不一致报错。

jar 内 `versions/<lwjgl版本>/version.json` 是固定模板，只含 `id`、`releaseTime`、
`libraries` 三个字段。启动器自行填入 `inheritsFrom`（或与父版本 libraries 合并）并写入
`versions/<id>/<id>.json`，installer 本身不写这个文件：

- `id` 为 `lwjgl2-ime-fix-<lwjgl版本>-<补丁版本>`。
- 两条库的 `rules` 仅允许 Linux/Windows（`allow` + `disallow osx`），macOS 继续继承
  父版本的原 LWJGL；`natives` 为 `linux` / `windows`，`extract.exclude` 为 `META-INF/`。
- 没有官方 `lwjgl-platform` 主 jar 的版本线只有 `classifiers`，没有 `artifact`。
- 补丁库的 `url` 为空，启动器按 `path` 读取本地文件并校验 `sha1` / `size`。

## 构建与测试

需要 JDK（`javac --release 8` 可用）、Python 3、gcc；编译 Windows 辅助 DLL 还需要
mingw-w64（`i686-w64-mingw32-gcc` / `x86_64-w64-mingw32-gcc`）。

```bash
tools/build.py --check          # 校验上游源码与补丁差异，产出类补丁 jar
tools/installer.py              # 编译辅助库、打包并验证统一的 installer jar
```

共享补丁位于 `patches/2.9.x/`，四个类各一份，构建时应用到 `cache/src/` 的上游源码后
再编译。`--check` 对五条版本线先用未改动的上游源码重编译，要求指令流与官方 class
一致；再比较补丁后的 class，只允许预期的方法变化。`tools/installer.py` 先编译 `native/` 下的
Linux/Windows 辅助库（没有 mingw-w64 时可用 `--linux-only` 复用 `out/` 里已有的 DLL），
再编译并打包 installer，在临时目录生成所有版本线的补丁库并校验内嵌的 `sha1` / `size`。

`cache/` 放上游源码与官方 jar；缺失时自动从 GitHub / BMCLAPI 拉取，之后可离线构建。

冒烟测试（Linux 需要 X 显示，Wayland 下走 XWayland）：在含官方 LWJGL 库的测试
`.minecraft` 上执行一次 installer，再解压生成的 natives jar 并用补丁库运行探针：

```bash
java -jar out/lwjgl2-ime-fix-installer-0.1.2.jar \
    --minecraft-dir <root> --lwjgl-version 2.9.4-nightly-20150209
javac -cp cache/lwjgl-2.9.4-nightly-20150209.jar -d /tmp/probe tools/probe/ImeProbe.java
ROOT=<root>
PATCH=2.9.4-nightly-20150209-0.1.2-ime-fix
unzip -q "$ROOT/libraries/org/lwjgl/lwjgl/lwjgl-platform/$PATCH/lwjgl-platform-$PATCH-natives-linux.jar" -d /tmp/natives
java -cp "/tmp/probe:$ROOT/libraries/org/lwjgl/lwjgl/lwjgl/$PATCH/lwjgl-$PATCH.jar" \
    -Djava.library.path=/tmp/natives ImeProbe 10
```

旧版本线同理。探针逐条打印键盘事件：中文输入法连续提交两段中文，
应看到汉字事件 `state=true`、`repeat=false`、`key0Down=false`，不出现拼音字母和空格；
加 `grab` 参数（`ImeProbe 10 grab`）抓取鼠标后，中文输入法下直接敲字母应得到普通按键事件。

Windows 上把对应 `natives-windows` jar 解压到 natives 目录，`-cp` 改用 `;` 分隔并让
`-Djava.library.path` 指向该目录，运行同样命令，需要手动验证。

## 不解决

- **候选框位置**：LWJGL2 没有告诉输入法光标坐标的 API，候选框由输入法自行定位。
- **界面内的按键冲突**：只在游玩中（鼠标被抓）关闭输入法；背包、设置等界面释放鼠标后，
  非文本框快捷键仍可能被输入法吃掉，库看不到「焦点在不在文本框」。
- **Wayland 原生窗口**：LWJGL2 只走 X11（Wayland 下是 XWayland），XWayland 的 XIM
  是否可用取决于发行版与输入法配置。
- **1.13+**：LWJGL3 是另一套机制（GLFW/SDL），不在本分支内。

## 待做

- **macOS**：`1.8-pre3` 起的 `2.9.2-nightly-20140822`、`14w02a – 1.8-pre2` 的
  `2.9.1` osx jar，以及 `13w47a` 及更早旧版本线的 osx jar 走 Cocoa，`insertText:` 是
  另一条 native 回调，需要单独的类改动、实机验证和同样的按键冲突门槛。
