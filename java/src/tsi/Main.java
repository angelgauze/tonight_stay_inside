package tsi;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.Iterator;
import java.util.List;

/** Entry point for the Java build of Tonight, Stay Inside. */
public final class Main {

    public static void main(String[] args) {
        int status = run(args);
        if (status != 0) {
            System.exit(status);
        }
    }

    private static int run(String[] args) {
        String script = null;
        String dataDir = null;
        String ignoredSeed = null;
        boolean ignoredNoColor = false;
        boolean forceSound = false;
        boolean noSound = false;
        boolean dumpSounds = false;
        boolean dumpFsm = false;

        for (int i = 0; i < args.length; i++) {
            switch (args[i]) {
                case "--script" -> {
                    if (++i >= args.length) {
                        return usage("--script needs FILE");
                    }
                    script = args[i];
                }
                case "--data-dir" -> {
                    if (++i >= args.length) {
                        return usage("--data-dir needs DIR");
                    }
                    dataDir = args[i];
                }
                case "--seed" -> {
                    if (++i >= args.length) {
                        return usage("--seed needs HEX");
                    }
                    ignoredSeed = args[i];
                }
                case "--no-color" -> ignoredNoColor = true;
                case "--menu-only" -> {
                    // Accepted for command-line parity; the Java build is
                    // menu-only until the game loop is ported.
                }
                case "--sound" -> forceSound = true;
                case "--no-sound" -> noSound = true;
                case "--dump-sounds" -> dumpSounds = true;
                case "--dump-fsm" -> dumpFsm = true;
                default -> {
                    return usage("unknown option " + args[i]);
                }
            }
        }

        // ignoredSeed and ignoredNoColor are accepted but unused by the menu so
        // that all three languages share one command line.

        if (dumpFsm) {
            System.err.println("error: --dump-fsm not implemented yet");
            return 2;
        }

        final String scriptPath = script;
        final boolean quiet = dumpSounds;
        final boolean soundOn = soundEnabled(noSound, forceSound, scriptPath);
        Path data = dataDir == null ? Paths.get("data") : Paths.get(dataDir);

        try {
            // Explicit UTF-8 bytes: the banner is not ASCII, and the platform
            // charset must not affect the parity diff. Prompts need a partial
            // line, so this writer emits fragments rather than whole lines.
            Prompt.Writer write = text -> {
                byte[] bytes = text.getBytes(StandardCharsets.UTF_8);
                System.out.write(bytes, 0, bytes.length);
                System.out.flush();
            };
            Menu.Emitter out = line -> write.write(line + "\n");
            Prompt.Writer gameWrite = quiet ? text -> { } : write;

            Sound sound = Sound.load(data.resolve("sounds.txt"), soundOn);
            Menu menu = Menu.load(data.resolve("menu.txt"), gameWrite, sound);
            Prompt.Reader reader = scriptPath == null
                    ? Prompt.makeKeyReader() : makeReader(scriptPath);
            String action = menu.run(reader);
            if (quiet) {
                sound.dump(out);
            }
            System.out.flush();
            return action.equals("play") || action.equals("exit") ? 0 : 1;
        } catch (IOException exc) {
            System.err.println("error: " + exc.getMessage());
            return 2;
        }
    }

    private static boolean soundEnabled(boolean noSound, boolean forceSound, String script) {
        if (noSound) {
            return false;
        }
        if (forceSound) {
            return true;
        }
        if (script != null) {
            return false;
        }
        return System.console() != null && System.getenv("NO_SOUND") == null;
    }

    private static Prompt.Reader makeReader(String script) throws IOException {
        if (script == null) {
            BufferedReader in = new BufferedReader(
                    new InputStreamReader(System.in, StandardCharsets.US_ASCII)
            );
            return in::readLine;
        }
        List<String> lines = Files.readAllLines(Paths.get(script), StandardCharsets.US_ASCII);
        Iterator<String> iterator = lines.iterator();
        return () -> iterator.hasNext() ? iterator.next() : null;
    }

    private static int usage(String message) {
        System.err.println("error: " + message);
        return 2;
    }

    private Main() {
    }
}
