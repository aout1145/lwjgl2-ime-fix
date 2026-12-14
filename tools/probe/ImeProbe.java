import org.lwjgl.input.Keyboard;
import org.lwjgl.opengl.Display;

/**
 * 冒烟测试：用改过的 lwjgl-ime 覆盖 jar 起一个窗口，打印键盘事件。
 *
 * 运行（参数是窗口存活秒数）：
 *   java -cp lwjgl-ime-fix.jar:lwjgl.jar -Djava.library.path=<natives 目录> ImeProbe 10
 *
 * 手动验证输入法：窗口获得焦点后切到中文输入法，敲拼音再敲空格，
 * 应当看到 char 为汉字的按下事件（state=true）。
 */
public class ImeProbe {
	public static void main(String[] args) throws Exception {
		int seconds = args.length > 0 ? Integer.parseInt(args[0]) : 10;

		Class<?> keyboard = Class.forName("org.lwjgl.opengl.LinuxKeyboard");
		System.out.println("LinuxKeyboard 来自: " + keyboard.getProtectionDomain().getCodeSource().getLocation());
		System.out.println("handleIMEEvent 存在: "
				+ java.util.Arrays.stream(keyboard.getDeclaredMethods()).anyMatch(m -> m.getName().equals("handleIMEEvent")));

		Display.setTitle("dmcl-ime probe");
		Display.create();

		long deadline = System.currentTimeMillis() + seconds * 1000L;
		while (System.currentTimeMillis() < deadline && !Display.isCloseRequested()) {
			while (Keyboard.next()) {
				System.out.println("key=" + Keyboard.getEventKey()
						+ " state=" + Keyboard.getEventKeyState()
						+ " char=" + (int) Keyboard.getEventCharacter()
						+ (Keyboard.getEventCharacter() > ' ' ? " (" + Keyboard.getEventCharacter() + ")" : ""));
			}
			Display.update();
			Thread.sleep(10);
		}

		Display.destroy();
		System.out.println("done");
	}
}
