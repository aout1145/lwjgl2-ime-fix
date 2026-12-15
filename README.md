# lwjgl2-ime-fix

LWJGL 2.9.x 的输入法修复分支。目标是让 Minecraft 老版本（LWJGL2 时代）在
Windows / Linux 上能收到输入法提交的字符，而不是只能输入 ASCII。

支持两条版本线：

| 版本线 | 覆盖的 Minecraft | 官方 jar sha1 |
|---|---|---|
| `2.9.4-nightly-20150209` | 1.8.2 – 1.12.2（Windows/Linux） | `697517568c68e78ae0b4544145af031c81082dfe` |
| `2.9.1` | 1.7.5 – 1.8.1 | `f58c5aabcef0e41718a564be9f8e412fff8db847` |

1.8 / 1.8.1 用 `2.9.1`，1.8.2 起换成 `2.9.4-nightly-20150209`；macOS 从 1.8 起走
`2.9.2-nightly-20140822`。1.7.2 及以前用 `2.9.0`，1.7.3 / 1.7.4 用
`2.9.1-nightly-20131120`，见「待做」。1.13+（LWJGL3）不在本分支内。

## 修了什么

### Windows：字符以「未按下」入队，被游戏丢掉

`WindowsKeyboard.handleChar` 把 `WM_CHAR` 送来的字符按 `state = 0` 入队：

```java
putEvent(0, (byte)0, event_char, millis, repeat);
```

Minecraft 1.8 及更早的 `GuiScreen.handleKeyboardInput()` 是
`if (Keyboard.getEventKeyState()) { keyTyped(char, key) }`，`state = 0` 直接丢弃。
输入法提交的字符只以 `WM_CHAR` 到达（`WM_IME_CHAR` 由 `DefWindowProc` 转换），
没有配对的按键事件，于是永远进不了聊天栏。

修法：把 `state` 改为 `1`，1.9–1.12 也从「按下」分支进入 `keyTyped`。`keyCode` 保持 0，
避免触发 `keyTyped` 里 `keyCode == 1`（关界面）等分支。

### Linux：四处

1. **native 硬编码 `@im=none`**

   `org_lwjgl_opengl_LinuxKeyboard.c` 在 `XOpenIM` 之前调用
   `XSetLocaleModifiers("@im=none")`，X 输入法被彻底关掉，任何输入法都拿不到 IC。
   修法：把该字符串抹成空串（等价于 `XSetLocaleModifiers("")`）。

   该字符串在 `liblwjgl.so` / `liblwjgl64.so` 里各**恰好出现一次**，原地清零 9 字节即可，
   不需要重新编译 native。

2. **XIM 的事件被窗口判断挡掉**

   `LinuxDisplay.processEvents` 里 `event_window != getWindow()` 排在
   `event_buffer.filterEvent(...)` 之前，输入法协议消息（来自输入法自己的窗口）
   还没到 `XFilterEvent` 就被 `continue` 掉。修法：先过滤，再判断窗口。

3. **被输入法消费的按键不能再取一次字符**

   XIM 的提交串不是从「被 `XFilterEvent` 命中的按键」上取的：Xlib 收到提交后会把一个
   `keycode = 0` 的合成 `KeyPress` 放回事件队列，应用照常处理它，`Xutf8LookupString`
   才会返回提交串。若对被命中的原始按键再查一次，Xlib 退回普通 keysym 查找，返回的是
   该按键自己的字符（拼音字母、空格），于是「a + 空格 + 提交的汉字」一起上屏。
   修法：命中即丢弃，只保留 `translateEvent` 这一条正常路径。

   另外，`translateEvent` 里一次查出多个字符时，第 2..n 个字符原本也是 `state = 0`，
   同样改成 `1`。

4. **合成提交事件被当成按键重复**

   XIM 提交时 Xlib 插入的合成 `KeyPress` 的 X keycode 为 0，映射出的 LWJGL `keycode`
   是 `Keyboard.KEY_NONE`，且没有配对的释放。原逻辑把 `key_down_buffer[0]` 置 1：
   第二次提交起会被标成 `repeat`，而 `Keyboard.next()` 在未开启 repeat events 时会
   跳过 repeat 事件（不少 mod 界面和冒烟测试都没开），整串字符被丢掉；
   `Keyboard.isKeyDown(0)` 也会一直为真。修法：按 X 事件 keycode 是否为 0 识别
   合成事件，合成事件不参与 `repeat` 判定，也不写入 `key_down_buffer`；
   真实物理键（包括映射不到 LWJGL keycode 的键）保持原有按键状态行为。

## 产物

内嵌物只有一个 ~30 KB 的补丁 jar：

| 文件 | 大小 | 内容 |
|---|---|---|
| `out/lwjgl-ime-fix-<版本>.jar` | ~30 KB | 被改写的 3 个类及其内部类 |

运行时需要的两个大文件都在用户机器上由官方文件生成，不进安装包。
各产物的 `size` / `sha1` 记录在 `out/manifest.json`。

## 接入启动器

### 1. 文件覆盖

两个文件都是先复制官方原件，再改副本。安装时全部生成，不按当前系统或架构裁剪。

补丁库的 `name` 沿用官方坐标，只把版本串换成「上游版本-本项目版本-ime-fix」，这样本地
路径就是标准 maven 布局，可以直接由 `name` 算出来；不同补丁版本落在不同目录，不会和
官方文件或别的补丁版本冲突。

- `org.lwjgl.lwjgl:lwjgl:<版本串>`：把官方 `lwjgl.jar` 复制到
  `<libraries>/org/lwjgl/lwjgl/lwjgl/<版本串>/lwjgl-<版本串>.jar`，再用补丁 jar 覆盖
  其中同名条目。`<版本串>` 如 `2.9.4-nightly-20150209-0.0.3-ime-fix`。
- `org.lwjgl.lwjgl:lwjgl-platform:<版本串>`：内容只对 Linux 生效，但任何系统安装时都要
  生成。把官方 natives jar 复制到
  `<libraries>/org/lwjgl/lwjgl/lwjgl-platform/<版本串>/lwjgl-platform-<版本串>-natives-linux.jar`，
  再把 `liblwjgl.so` / `liblwjgl64.so` 里的 `"@im=none\0"` 抹成 9 个 0。分类器仍是
  `natives-linux`。

`<libraries>` 是版本的库目录。路径不能随便定：按 maven 坐标推导
`group/artifact/version/artifact-version[-classifier].jar`，`downloads` 里的 `path`
必须等于推导值（natives 分类器用 `<name>:natives-linux` 推导）。`<本项目版本>` 是
release tag 去掉 `v`（如 `0.0.3`），不是 LWJGL 版本：`libraries` 在多个实例间共享，
版本串不同就落在不同目录，不同实例钉不同补丁版本也不会互相覆盖，旧实例的 `sha1` /
`size` 还能对上。

官方原件在 `<libraries>` 下按 maven 坐标摆放；应用补丁前的原版 JSON
（`dmcl-patches[0]`）里仍有它们的下载地址。

覆盖这一步的参考实现见 `tools/repack.py`。

生成时机最晚是第一次启动前。这两个文件没有下载地址，启动器只校验本地文件：缺失或与
`sha1` / `size` 不符时直接报错（dmcl 的提示是「本地文件缺失且没有下载地址」），
不会自己补下载。

### 2. `dmcl-patches` 条目

以 1.8.9 / 1.12.2 用的 `2.9.4-nightly-20150209` 为例（`rules` 必须与目标条目一致）：

```json
{
  "name": "lwjgl2-ime-fix",
  "version": "0.0.3",
  "libraries": [
    {
      "name": "org.lwjgl.lwjgl:lwjgl:2.9.4-nightly-20150209-0.0.3-ime-fix",
      "rules": [
        { "action": "allow" },
        { "action": "disallow", "os": { "name": "osx" } }
      ],
      "downloads": {
        "artifact": {
          "path": "org/lwjgl/lwjgl/lwjgl/2.9.4-nightly-20150209-0.0.3-ime-fix/lwjgl-2.9.4-nightly-20150209-0.0.3-ime-fix.jar",
          "sha1": "2ecea7aded6242d8f40c43c856da5c927f07583a",
          "size": 1045755
        }
      }
    },
    {
      "name": "org.lwjgl.lwjgl:lwjgl-platform:2.9.4-nightly-20150209-0.0.3-ime-fix",
      "rules": [
        { "action": "allow" },
        { "action": "disallow", "os": { "name": "osx" } }
      ],
      "natives": {
        "linux": "natives-linux",
        "osx": "natives-osx",
        "windows": "natives-windows"
      },
      "downloads": {
        "classifiers": {
          "natives-linux": {
            "path": "org/lwjgl/lwjgl/lwjgl-platform/2.9.4-nightly-20150209-0.0.3-ime-fix/lwjgl-platform-2.9.4-nightly-20150209-0.0.3-ime-fix-natives-linux.jar",
            "sha1": "902f39c9bbd723d600c0dbb38ebd3975d1bb305f",
            "size": 578662
          }
        }
      }
    }
  ]
}
```

要点：

- 版本串是 `<上游版本>-<本项目版本>-ime-fix`。启动器按 `group:artifact` 合并库并取版本
  高者，这个串比上游高（`version-compare` 实测）；`-ime-fix` 必须放最末，写成
  `…-ime-fix-0.0.3` 会被当成预发布，反而比上游低。
- `path` 必须是 maven 布局的推导值；natives 分类器固定 `natives-linux`。
- 条目不写 `url`：文件由启动器生成，只做本地校验，缺失或内容不符会直接报错。
- `rules` 从目标条目原样复制。
- 只填 `natives-linux`。
- `sha1` / `size` 用启动器实际生成的文件计算。

`2.9.1`（1.7.5–1.8.1）的结构同上，版本串是 `2.9.1-0.0.3-ime-fix`，`rules` 按目标版本
复制：1.7.5–1.7.10 没有 `rules`，1.8 / 1.8.1 是 `allow` + `disallow osx`。

## 构建

需要 JDK（`javac --release 8` 可用）与 Python 3。

```bash
tools/build.py --check          # 校验上游源码与补丁差异，产出补丁 jar
tools/build.py 2.9.1            # 只构建一条版本线
tools/natives.py                # 产出全部版本线的 Linux natives jar
tools/repack.py                 # 产出全部版本线的完整 jar（out/repacked/）
```

`--check` 做两件事：

- 用**未改动**的上游源码重编译，`javap` 指令流必须与官方 class 一致
  （同时证明上游 ref 选对了、`tools/stubs` 里的 opengles 桩没有副作用）；
- 把补丁后的 class 与上游重编译结果按方法比较：指令流发生变化的方法必须正好是
  `WindowsKeyboard.handleChar`、`LinuxKeyboard.translateEvent`、
  `LinuxKeyboard.handleKeyEvent`、`LinuxDisplay.processEvents`，失败时打印指令 diff。

`tools/natives.py` 接受版本线名（如 `2.9.1`），不带参数时处理全部；官方 natives jar 的
sha1 在 `TARGETS` 里校验。补丁 jar 与 natives jar 的 `size` / `sha1` 写进
`out/manifest.json`。

`cache/` 里放上游源码与官方 jar；缺失时自动从 GitHub / BMCLAPI 拉取，之后可离线构建。

冒烟测试（需要一个 X 显示；Wayland 下走 XWayland）：

```bash
javac -cp cache/lwjgl-2.9.4-nightly-20150209.jar -d /tmp/probe tools/probe/ImeProbe.java
java -cp /tmp/probe:out/repacked/lwjgl-2.9.4-nightly-20150209-ime-fix.jar \
    -Djava.library.path=/tmp/natives ImeProbe 10
```

它把键盘事件逐条打出来。手动切到中文输入法后连续提交两段中文，应每次都能看到
`char` 为汉字的 `state=true`、`repeat=false`、`key0Down=false` 事件；拼音字母和空格
不应出现在事件里。

## 不解决

- **候选框位置**：需要游戏把光标坐标告诉输入法，LWJGL2 没有这个 API；候选框由输入法
  自己决定位置。
- **输入法与游戏按键的冲突**：库只能拿到按键事件，判断不了「当前是不是在文本框里」。
  要「进文本框才开输入法」，需要游戏侧（mod / agent）配合，本分支没有提供开关。
- **Wayland 原生窗口**：LWJGL2 只会走 X11（Wayland 下即 XWayland）；XWayland 的 XIM
  是否可用取决于发行版与输入法配置。
- **1.13+**：LWJGL3 是另一套机制（GLFW/SDL），不在本分支内。

## 待做

- **macOS**：1.8 起的 `2.9.2-nightly-20140822`、1.7.5–1.8.1 的 `2.9.1` osx jar 走 Cocoa，
  `insertText:` 是另一条 native 回调，需要单独的类改动与实机验证。
- **1.7.4 及更早**：1.7.3 / 1.7.4 用 `2.9.1-nightly-20131120`，1.7.2 及以前用 `2.9.0`，
  两条版本线各需要自己的类改动与 natives 补丁。
