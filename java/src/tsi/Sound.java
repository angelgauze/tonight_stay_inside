package tsi;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import javax.sound.sampled.AudioFormat;
import javax.sound.sampled.AudioSystem;
import javax.sound.sampled.LineUnavailableException;
import javax.sound.sampled.SourceDataLine;

/**
 * Menu sound traces and optional JDK playback.
 *
 * <p>The trace is part of the parity contract; playback is not. See
 * docs/spec/sound.md.
 */
public final class Sound {

    private static final int SAMPLE_RATE = 44100;
    private static final int AMPLITUDE = 8000;

    public record Tone(String id, int freqHz, int durationMs) {
    }

    private final Map<String, Tone> tones = new LinkedHashMap<>();
    private final List<String> trace = new ArrayList<>();
    private boolean enabled;
    private boolean attempted;
    private SourceDataLine line;

    private Sound(boolean enabled) {
        this.enabled = enabled;
    }

    public static Sound load(Path path, boolean enabled) throws IOException {
        Sound sound = new Sound(enabled);
        for (String raw : Files.readAllLines(path, StandardCharsets.US_ASCII)) {
            String row = raw.strip();
            if (row.isEmpty() || row.startsWith("#")) {
                continue;
            }
            String[] parts = row.split("\\s+");
            if (parts.length != 3) {
                throw new IOException("bad sound row: " + raw);
            }
            String id = parts[0];
            if (sound.tones.containsKey(id)) {
                throw new IOException("duplicate sound id: " + id);
            }
            int hz;
            int ms;
            try {
                hz = Integer.parseInt(parts[1]);
                ms = Integer.parseInt(parts[2]);
            } catch (NumberFormatException exc) {
                throw new IOException("bad sound number in " + raw, exc);
            }
            if (hz <= 0 || ms <= 0) {
                throw new IOException("sound values must be positive in " + raw);
            }
            sound.tones.put(id, new Tone(id, hz, ms));
        }
        if (sound.tones.isEmpty()) {
            throw new IOException("sound table is empty");
        }
        return sound;
    }

    public void play(String id) {
        Tone tone = tones.get(id);
        if (tone == null) {
            throw new IllegalArgumentException("unknown sound id: " + id);
        }
        trace.add(tone.id() + " " + tone.freqHz() + " " + tone.durationMs());
        if (!enabled) {
            return;
        }
        try {
            if (!attempted) {
                attempted = true;
                openLine();
            }
            if (line != null) {
                byte[] pcm = pcm(tone);
                line.write(pcm, 0, pcm.length);
            }
        } catch (Exception exc) {
            // No audio device: stay silent, never change the game.
            enabled = false;
            line = null;
        }
    }

    public void dump(Menu.Emitter emit) {
        for (String entry : trace) {
            emit.emit(entry);
        }
    }

    private void openLine() throws LineUnavailableException {
        AudioFormat format = new AudioFormat(SAMPLE_RATE, 16, 1, true, false);
        SourceDataLine opened = AudioSystem.getSourceDataLine(format);
        opened.open(format);
        opened.start();
        line = opened;
    }

    private static byte[] pcm(Tone tone) {
        int frames = SAMPLE_RATE * tone.durationMs() / 1000;
        byte[] bytes = new byte[frames * 2];
        for (int i = 0; i < frames; i++) {
            double value = Math.sin(2.0 * Math.PI * tone.freqHz() * i / SAMPLE_RATE);
            short sample = (short) (value * AMPLITUDE);
            bytes[i * 2] = (byte) (sample & 0xff);
            bytes[i * 2 + 1] = (byte) ((sample >> 8) & 0xff);
        }
        return bytes;
    }
}
