package lwjgl2imefix.installer;

import java.io.IOException;
import java.nio.file.AtomicMoveNotSupportedException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.StandardCopyOption;
import java.util.Map;
import java.util.TreeMap;

/**
 * 在已有 .minecraft 目录上生成补丁后的 LWJGL 库文件。
 *
 * 官方输入库由启动器按 install_profile.json 准备好；本工具只校验并生成，
 * 不联网、不写 versions/，不改父版本 JSON。
 */
public final class Installer {
    private static final String USAGE =
            "Usage: java -jar lwjgl2-ime-fix-installer-<version>.jar "
                    + "--minecraft-dir <dir> --lwjgl-version "
                    + "<2.9.0|2.9.1-nightly-20131120|2.9.1|2.9.3|2.9.4-nightly-20150209>";

    private Installer() {}

    public static void main(String[] args) {
        int code;
        try {
            code = run(args);
        } catch (Exception e) {
            String message = e.getMessage();
            System.err.println("Error: " + (message == null || message.isEmpty() ? e.toString() : message));
            code = 1;
        }
        if (code != 0) {
            System.exit(code);
        }
    }

    private static int run(String[] args) throws Exception {
        String minecraftDir = null;
        String lwjglVersion = null;
        for (int i = 0; i < args.length; i++) {
            String arg = args[i];
            if ("--help".equals(arg) || "-h".equals(arg)) {
                System.out.println(USAGE);
                return 0;
            }
            if ("--minecraft-dir".equals(arg)) {
                if (++i >= args.length) {
                    throw new IOException("--minecraft-dir requires a path\n" + USAGE);
                }
                minecraftDir = args[i];
            } else if (arg.startsWith("--minecraft-dir=")) {
                minecraftDir = arg.substring("--minecraft-dir=".length());
            } else if ("--lwjgl-version".equals(arg)) {
                if (++i >= args.length) {
                    throw new IOException("--lwjgl-version requires a version\n" + USAGE);
                }
                lwjglVersion = args[i];
            } else if (arg.startsWith("--lwjgl-version=")) {
                lwjglVersion = arg.substring("--lwjgl-version=".length());
            } else {
                throw new IOException("Unknown argument: " + arg + "\n" + USAGE);
            }
        }
        if (minecraftDir == null || minecraftDir.isEmpty()) {
            throw new IOException("Missing --minecraft-dir\n" + USAGE);
        }
        if (lwjglVersion == null || lwjglVersion.isEmpty()) {
            throw new IOException("Missing --lwjgl-version\n" + USAGE);
        }

        Path root = Paths.get(minecraftDir).toAbsolutePath().normalize();
        if (!Files.isDirectory(root)) {
            throw new IOException("Minecraft directory does not exist: " + root);
        }
        Path libraries = root.resolve("libraries");
        if (!Files.isDirectory(libraries)) {
            throw new IOException("libraries directory not found: " + libraries);
        }

        InstallPlan plan = InstallPlan.load(lwjglVersion);
        for (Map.Entry<String, InstallPlan.FileRef> entry : plan.inputs.entrySet()) {
            Path path = entry.getValue().resolve(libraries, "input library path");
            InstallPlan.verifyFile(path, entry.getValue(), "input library " + entry.getKey());
        }

        Map<String, byte[]> linuxHelpers = new TreeMap<String, byte[]>();
        linuxHelpers.put("liblwjgl2_ime_fix.so", JarBuilder.readResource("/data/liblwjgl2_ime_fix.so"));
        linuxHelpers.put("liblwjgl2_ime_fix64.so", JarBuilder.readResource("/data/liblwjgl2_ime_fix64.so"));
        Map<String, byte[]> windowsHelpers = new TreeMap<String, byte[]>();
        windowsHelpers.put("lwjgl2_ime_fix.dll", JarBuilder.readResource("/data/lwjgl2_ime_fix.dll"));
        windowsHelpers.put("lwjgl2_ime_fix64.dll", JarBuilder.readResource("/data/lwjgl2_ime_fix64.dll"));

        Path lwjglInput = plan.inputs.get("lwjgl").resolve(libraries, "input library path");
        Path linuxInput = plan.inputs.get("natives-linux").resolve(libraries, "input library path");
        Path windowsInput = plan.inputs.get("natives-windows").resolve(libraries, "input library path");
        byte[] classPatch = JarBuilder.readResource("/data/lwjgl-ime-fix-" + lwjglVersion + ".jar");

        writeOutput(libraries, plan.outputs.get("lwjgl"),
                temp -> JarBuilder.writeClassJar(lwjglInput, classPatch, temp));
        if (plan.hasPlatformOutput()) {
            Path platformInput = plan.inputs.get("lwjgl-platform").resolve(libraries, "input library path");
            writeOutput(libraries, plan.outputs.get("lwjgl-platform"),
                    temp -> Files.copy(platformInput, temp, StandardCopyOption.REPLACE_EXISTING));
        }
        writeOutput(libraries, plan.outputs.get("natives-linux"),
                temp -> JarBuilder.writeNatives(linuxInput, linuxHelpers, true, temp));
        writeOutput(libraries, plan.outputs.get("natives-windows"),
                temp -> JarBuilder.writeNatives(windowsInput, windowsHelpers, false, temp));

        System.out.println("Generated lwjgl2-ime-fix libraries for " + lwjglVersion);
        return 0;
    }

    private interface Writer {
        void write(Path temp) throws IOException;
    }

    private static void writeOutput(Path libraries, InstallPlan.FileRef expected, Writer writer)
            throws IOException {
        Path target = expected.resolve(libraries, "output library path");
        if (!expected.sha1.isEmpty()
                && Files.isRegularFile(target)
                && Files.size(target) == expected.size
                && InstallPlan.sha1(target).equalsIgnoreCase(expected.sha1)) {
            System.out.println("  " + expected.path + " (exists)");
            return;
        }
        Path parent = target.getParent();
        if (parent != null) {
            Files.createDirectories(parent);
        }
        Path temp = Files.createTempFile(parent, ".lwjgl2-ime-fix-", ".tmp");
        try {
            writer.write(temp);
            InstallPlan.verifyFile(temp, expected, "generated file");
            try {
                Files.move(temp, target, StandardCopyOption.REPLACE_EXISTING, StandardCopyOption.ATOMIC_MOVE);
            } catch (AtomicMoveNotSupportedException e) {
                Files.move(temp, target, StandardCopyOption.REPLACE_EXISTING);
            }
        } finally {
            Files.deleteIfExists(temp);
        }
        System.out.println("  " + expected.path);
    }
}
