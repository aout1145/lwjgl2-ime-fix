import org.lwjgl.LWJGLUtil;
import org.lwjgl.input.Keyboard;
import org.lwjgl.input.Mouse;
import org.lwjgl.opengl.Display;

/**
 * 冒烟测试：用改过的 lwjgl-ime 覆盖 jar 起一个窗口，打印键盘事件。
 *
 * 运行（参数 1 是窗口存活秒数，参数 2 传 grab 时抓取鼠标，模拟游玩中）：
 *   java -cp lwjgl-ime-fix.jar:lwjgl.jar -Djava.library.path=<natives 目录> ImeProbe 10 [grab]
 *
 * 手动验证输入法（不传 grab）：窗口获得焦点后切到中文输入法，连续提交两段中文，
 * 应当每次都能看到 char 为汉字的按下事件（state=true、repeat=false、key0Down=false）。
 * Windows 还需要解压打过补丁的 natives-windows jar，让辅助 DLL 在 natives 目录里。
 *
 * 手动验证游玩中的门槛（传 grab）：窗口会抓鼠标并隐藏光标，时间到自动结束；切到中文
 * 输入法后直接敲字母，应当看到普通按键事件（英文字符），而不是输入法提交。
 */
public class ImeProbe {
	public static void main(String[] args) throws Exception {
		int seconds = args.length > 0 ? Integer.parseInt(args[0]) : 10;
		boolean grab = args.length > 1 && "grab".equals(args[1]);

		String keyboard_name = LWJGLUtil.getPlatform() == LWJGLUtil.PLATFORM_WINDOWS
				? "org.lwjgl.opengl.WindowsKeyboard" : "org.lwjgl.opengl.LinuxKeyboard";
		Class<?> keyboard = Class.forName(keyboard_name);
		System.out.println(keyboard.getSimpleName() + " 来自: " + keyboard.getProtectionDomain().getCodeSource().getLocation());

		Display.setTitle("dmcl-ime probe");
		Display.create();
		Keyboard.create();
		Mouse.create();
		if (grab)
			Mouse.setGrabbed(true);

		long deadline = System.currentTimeMillis() + seconds * 1000L;
		while (System.currentTimeMillis() < deadline && !Display.isCloseRequested()) {
			while (Keyboard.next()) {
				System.out.println("key=" + Keyboard.getEventKey()
						+ " state=" + Keyboard.getEventKeyState()
						+ " char=" + (int) Keyboard.getEventCharacter()
						+ (Keyboard.getEventCharacter() > ' ' ? " (" + Keyboard.getEventCharacter() + ")" : "")
						+ " repeat=" + Keyboard.isRepeatEvent()
						+ " key0Down=" + Keyboard.isKeyDown(Keyboard.KEY_NONE));
			}
			Display.update();
			Thread.sleep(10);
		}

		if (grab)
			Mouse.setGrabbed(false);
		Display.destroy();
		System.out.println("done");
	}
}
