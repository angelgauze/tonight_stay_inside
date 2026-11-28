package tsi;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.Map;

import org.jline.terminal.Attributes;
import org.jline.terminal.Terminal;
import org.jline.terminal.TerminalBuilder;
import org.jline.utils.NonBlockingReader;

/**
 * A reusable prompt that leaves the cursor on the input line.
 *
 * <p>The prompt writes {@code <label> > } with no newline, reads one event,
 * then echoes that event and a newline. Interactive runs use JLine raw mode so
 * arrow keys do not get echoed as escape sequences.
 */
public final class Prompt {

    public interface Writer {
        void write(String text);
    }

    public interface Reader {
        /** Returns one event token, or null at end of input. */
        String read() throws IOException;
    }

    private final Writer write;
    private final Reader read;

    public Prompt(Writer write, Reader read) {
        this.write = write;
        this.read = read;
    }

    public String ask(String label) throws IOException {
        write.write(label + " > ");
        String token = read.read();
        if (token == null || token.equals("up") || token.equals("down")
                || token.equals("\u001b[A") || token.equals("\u001b[B")
                || token.isEmpty() || token.equals("enter")) {
            write.write("\n");
        } else {
            write.write(token + "\n");
        }
        return token;
    }

    public static Map<String, String> load(Path path) throws IOException {
        Map<String, String> prompts = new LinkedHashMap<>();
        for (String raw : Files.readAllLines(path, StandardCharsets.US_ASCII)) {
            String line = raw.strip();
            if (line.isEmpty() || line.startsWith("#")) {
                continue;
            }
            int split = line.indexOf(' ');
            if (split < 1 || split == line.length() - 1) {
                throw new IOException("bad prompt row: " + raw);
            }
            String id = line.substring(0, split);
            String label = line.substring(split + 1).strip();
            if (prompts.putIfAbsent(id, label) != null) {
                throw new IOException("duplicate prompt id: " + id);
            }
        }
        if (prompts.isEmpty()) {
            throw new IOException("prompt table is empty");
        }
        return prompts;
    }

    /** A Reader that decodes single keypresses from an interactive terminal. */
    public static Reader makeKeyReader() {
        if (System.console() == null) {
            // Piped stdin has no terminal to put in raw mode; fall back to lines.
            BufferedReader in = new BufferedReader(
                    new InputStreamReader(System.in, StandardCharsets.US_ASCII)
            );
            return in::readLine;
        }
        Terminal terminal;
        try {
            terminal = TerminalBuilder.builder().system(true).build();
        } catch (IOException exc) {
            throw new UncheckedIOException(exc);
        }
        NonBlockingReader input = terminal.reader();

        return () -> {
            Attributes saved = terminal.enterRawMode();
            try {
                int first = input.read();
                if (first == NonBlockingReader.EOF || first == 3 || first == 4) {
                    return null;
                }
                if (first == '\r' || first == '\n') {
                    return "";
                }
                if (first == 27) {
                    int bracket = input.read(100);
                    int code = bracket == NonBlockingReader.READ_EXPIRED
                            ? -1 : input.read(100);
                    if (bracket == '[' && code == 'A') {
                        return "up";
                    }
                    if (bracket == '[' && code == 'B') {
                        return "down";
                    }
                    return "\u001b";
                }
                return String.valueOf((char) first);
            } finally {
                terminal.setAttributes(saved);
            }
        };
    }

    private Prompt() {
        throw new UnsupportedOperationException();
    }
}
