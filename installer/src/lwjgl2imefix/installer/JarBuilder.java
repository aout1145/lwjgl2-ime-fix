package lwjgl2imefix.installer;

import java.io.BufferedOutputStream;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.Closeable;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Enumeration;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.zip.CRC32;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import java.util.zip.ZipInputStream;

/** 生成确定性补丁 jar，并读取安装器内嵌资源。 */
final class JarBuilder {
    private JarBuilder() {}

    static byte[] readResource(String name) throws IOException {
        InputStream in = JarBuilder.class.getResourceAsStream(name);
        if (in == null) {
            throw new IOException("Installer jar is missing resource: " + name);
        }
        try {
            return readAll(in);
        } finally {
            in.close();
        }
    }

    static void writeClassJar(Path official, byte[] patchJar, Path temp)
            throws IOException {
        Map<String, byte[]> replacements = new LinkedHashMap<String, byte[]>();
        try (ZipInputStream zin = new ZipInputStream(new ByteArrayInputStream(patchJar))) {
            ZipEntry entry;
            while ((entry = zin.getNextEntry()) != null) {
                if (!entry.isDirectory() && !entry.getName().startsWith("META-INF/")) {
                    replacements.put(entry.getName(), readAll(zin));
                }
            }
        }

        int replaced = 0;
        try (ZipFile source = new ZipFile(official.toFile());
                StoredZipWriter out = new StoredZipWriter(temp)) {
            Enumeration<? extends ZipEntry> entries = source.entries();
            while (entries.hasMoreElements()) {
                ZipEntry entry = entries.nextElement();
                byte[] data = readEntry(source, entry);
                byte[] patch = replacements.remove(entry.getName());
                if (patch != null) {
                    data = patch;
                    replaced++;
                }
                out.addEntry(entry.getName(), data);
            }
            for (Map.Entry<String, byte[]> entry : replacements.entrySet()) {
                out.addEntry(entry.getKey(), entry.getValue());
            }
            out.finish();
        }
        if (replaced == 0) {
            throw new IOException(
                    "Patch jar and official " + official.getFileName() + " share no entry names");
        }
    }

    static void writeNatives(
            Path official, Map<String, byte[]> helpers, boolean patchLinux, Path temp)
            throws IOException {
        int changed = 0;
        try (ZipFile source = new ZipFile(official.toFile());
                StoredZipWriter out = new StoredZipWriter(temp)) {
            Enumeration<? extends ZipEntry> entries = source.entries();
            while (entries.hasMoreElements()) {
                ZipEntry entry = entries.nextElement();
                byte[] data = readEntry(source, entry);
                if (patchLinux
                        && ("liblwjgl.so".equals(entry.getName())
                                || "liblwjgl64.so".equals(entry.getName()))) {
                    data = patchMarker(data, entry.getName());
                    changed++;
                }
                out.addEntry(entry.getName(), data);
            }
            for (Map.Entry<String, byte[]> entry : helpers.entrySet()) {
                out.addEntry(entry.getKey(), entry.getValue());
            }
            out.finish();
        }
        if (patchLinux && changed == 0) {
            throw new IOException("Official natives-linux jar does not contain liblwjgl*.so");
        }
    }

    private static byte[] readEntry(ZipFile source, ZipEntry entry) throws IOException {
        if (entry.isDirectory()) {
            return new byte[0];
        }
        try (InputStream in = source.getInputStream(entry)) {
            return readAll(in);
        }
    }

    private static byte[] patchMarker(byte[] blob, String name) throws IOException {
        byte[] marker = "@im=none\0".getBytes(StandardCharsets.US_ASCII);
        int first = -1;
        int hits = 0;
        for (int pos = indexOf(blob, marker, 0);
                pos >= 0;
                pos = indexOf(blob, marker, pos + marker.length)) {
            if (first < 0) {
                first = pos;
            }
            hits++;
        }
        if (hits != 1) {
            throw new IOException(
                    name + ": expected @im=none to occur exactly once, found " + hits + " times");
        }
        byte[] patched = blob.clone();
        for (int i = 0; i < marker.length; i++) {
            patched[first + i] = 0;
        }
        return patched;
    }

    private static int indexOf(byte[] data, byte[] pattern, int from) {
        for (int i = from; i <= data.length - pattern.length; i++) {
            boolean match = true;
            for (int j = 0; j < pattern.length; j++) {
                if (data[i + j] != pattern[j]) {
                    match = false;
                    break;
                }
            }
            if (match) {
                return i;
            }
        }
        return -1;
    }

    /**
     * 直接写 STORED zip 条目，固定时间且不带 extra field，避免 JDK 版本对
     * 0x5455 扩展时间戳的处理差异改变产物字节。
     */
    private static final class StoredZipWriter implements Closeable {
        private final OutputStream out;
        private final ByteArrayOutputStream central = new ByteArrayOutputStream();
        private long offset;
        private int count;

        StoredZipWriter(Path temp) throws IOException {
            this.out = new BufferedOutputStream(Files.newOutputStream(temp));
        }

        void addEntry(String name, byte[] data) throws IOException {
            if (count == 0xFFFF) {
                throw new IOException("ZIP archive has too many entries");
            }
            byte[] nameBytes = name.getBytes(StandardCharsets.UTF_8);
            if (nameBytes.length > 0xFFFF) {
                throw new IOException("ZIP entry name too long: " + name);
            }
            long entryOffset = offset;
            if (entryOffset > 0xFFFFFFFFL) {
                throw new IOException("ZIP archive is too large");
            }
            CRC32 crc = new CRC32();
            crc.update(data);
            int crcValue = (int) crc.getValue();
            int size = data.length;

            ByteBuffer local = littleEndian(30);
            local.putInt(0x04034b50).putShort((short) 20).putShort((short) 0x0800)
                    .putShort((short) 0).putShort((short) 0).putShort((short) 0x0021)
                    .putInt(crcValue).putInt(size).putInt(size)
                    .putShort((short) nameBytes.length).putShort((short) 0);
            out.write(local.array());
            out.write(nameBytes);
            out.write(data);

            offset += 30L + nameBytes.length + data.length;
            count++;
            ByteBuffer entry = littleEndian(46);
            entry.putInt(0x02014b50).putShort((short) 20).putShort((short) 20)
                    .putShort((short) 0x0800).putShort((short) 0).putShort((short) 0)
                    .putShort((short) 0x0021).putInt(crcValue).putInt(size).putInt(size)
                    .putShort((short) nameBytes.length).putShort((short) 0)
                    .putShort((short) 0).putShort((short) 0).putShort((short) 0)
                    .putInt(0).putInt((int) entryOffset);
            central.write(entry.array());
            central.write(nameBytes);
        }

        void finish() throws IOException {
            byte[] directory = central.toByteArray();
            if (offset + directory.length > 0xFFFFFFFFL) {
                throw new IOException("ZIP archive is too large");
            }
            ByteBuffer end = littleEndian(22);
            end.putInt(0x06054b50).putShort((short) 0).putShort((short) 0)
                    .putShort((short) count).putShort((short) count)
                    .putInt(directory.length).putInt((int) offset).putShort((short) 0);
            out.write(directory);
            out.write(end.array());
            out.flush();
        }

        @Override
        public void close() throws IOException {
            out.close();
        }

        private static ByteBuffer littleEndian(int length) {
            return ByteBuffer.allocate(length).order(ByteOrder.LITTLE_ENDIAN);
        }
    }

    private static byte[] readAll(InputStream in) throws IOException {
        ByteArrayOutputStream buffer = new ByteArrayOutputStream();
        byte[] block = new byte[8192];
        int count;
        while ((count = in.read(block)) != -1) {
            buffer.write(block, 0, count);
        }
        return buffer.toByteArray();
    }
}
