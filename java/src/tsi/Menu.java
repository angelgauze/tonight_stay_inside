package tsi;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/**
 * The main menu state machine.
 *
 * <p>Rows come from data/menu.txt and the prompt label from data/prompts.txt so
 * all three languages load the same tables. See docs/spec/menu.md.
 */
public final class Menu {

    public interface Emitter {
        void emit(String line);
    }

    public record Item(String key, String label, String action) {
    }

    private enum Kind { MOVE, EMPTY, KEY, INVALID }

    private record Event(Kind kind, int delta, String key) {
        static Event move(int delta) {
            return new Event(Kind.MOVE, delta, "");
        }

        static Event empty() {
            return new Event(Kind.EMPTY, 0, "");
        }

        static Event key(String key) {
            return new Event(Kind.KEY, 0, key);
        }

        static Event invalid() {
            return new Event(Kind.INVALID, 0, "");
        }
    }

    private final List<Item> items;
    private final List<String> title;
    private final String promptLabel;
    private final Prompt.Writer write;
    private final Sound sound;
    private int selected;

    private Menu(List<Item> items, List<String> title, String promptLabel,
                 Prompt.Writer write, Sound sound) {
        this.items = items;
        this.title = title;
        this.promptLabel = promptLabel;
        this.write = write;
        this.sound = sound;
        this.selected = 0;
    }

    public static Menu load(Path path, Prompt.Writer write, Sound sound) throws IOException {
        List<Item> items = new ArrayList<>();
        List<String> seen = new ArrayList<>();
        for (String raw : Files.readAllLines(path, StandardCharsets.US_ASCII)) {
            String line = raw.strip();
            if (line.isEmpty() || line.startsWith("#")) {
                continue;
            }
            String[] parts = line.split("\\s+");
            if (parts.length != 3) {
                throw new IOException("bad menu row: " + raw);
            }
            String key = parts[0];
            String label = parts[1];
            String action = parts[2];
            if (key.length() != 1 || key.charAt(0) < '0' || key.charAt(0) > '9') {
                throw new IOException("bad menu key: " + key);
            }
            if (seen.contains(key)) {
                throw new IOException("duplicate menu key: " + key);
            }
            if (!action.equals("play") && !action.equals("exit")) {
                throw new IOException("bad menu action: " + action);
            }
            seen.add(key);
            items.add(new Item(key, label, action));
        }
        if (items.isEmpty()) {
            throw new IOException("menu table is empty");
        }

        List<String> title = new ArrayList<>();
        Path titlePath = path.resolveSibling("menu_title.txt");
        for (String raw : Files.readAllLines(titlePath, StandardCharsets.UTF_8)) {
            title.add(raw.replace('\u00a0', ' ').stripTrailing());
        }
        while (!title.isEmpty() && title.get(0).isEmpty()) {
            title.remove(0);
        }
        while (!title.isEmpty() && title.get(title.size() - 1).isEmpty()) {
            title.remove(title.size() - 1);
        }
        if (title.isEmpty()) {
            throw new IOException("menu title is empty");
        }

        Map<String, String> prompts = Prompt.load(path.resolveSibling("prompts.txt"));
        String label = prompts.get("main");
        if (label == null) {
            throw new IOException("missing prompt id: main");
        }
        return new Menu(items, title, label, write, sound);
    }

    public String run(Prompt.Reader reader) throws IOException {
        selected = 0;
        render();
        Prompt prompt = new Prompt(write, reader);
        while (true) {
            String token = prompt.ask(promptLabel);
            if (token == null) {
                return chooseExit();
            }
            Event event = classify(token);
            switch (event.kind()) {
                case MOVE -> {
                    selected = Math.floorMod(selected + event.delta(), items.size());
                    sound.play("menu_move");
                    render();
                }
                case INVALID -> reject();
                case EMPTY -> {
                    // Enter with no number just shows the prompt again.
                }
                case KEY -> {
                    int index = -1;
                    for (int i = 0; i < items.size(); i++) {
                        if (items.get(i).key().equals(event.key())) {
                            index = i;
                            break;
                        }
                    }
                    if (index < 0) {
                        reject();
                    } else {
                        return choose(index);
                    }
                }
            }
        }
    }

    private static Event classify(String line) {
        if (line.equals("\u001b[A") || line.equals("up")) {
            return Event.move(-1);
        }
        if (line.equals("\u001b[B") || line.equals("down")) {
            return Event.move(1);
        }
        if (line.isEmpty() || line.equals("enter")) {
            return Event.empty();
        }
        if (line.length() == 1 && line.charAt(0) >= '0' && line.charAt(0) <= '9') {
            return Event.key(line);
        }
        return Event.invalid();
    }

    private void emit(String line) {
        write.write(line + "\n");
    }

    private void reject() {
        sound.play("menu_error");
        emit("error: invalid menu key");
        render();
    }

    private String chooseExit() {
        sound.play("menu_exit");
        emit("== goodbye ==");
        return "exit";
    }

    private String choose(int index) {
        Item item = items.get(index);
        if (item.action().equals("play")) {
            sound.play("menu_play");
            emit("== starting game ==");
        } else {
            sound.play("menu_exit");
            emit("== goodbye ==");
        }
        return item.action();
    }

    private void render() {
        for (String line : title) {
            emit(line);
        }
        for (int i = 0; i < items.size(); i++) {
            Item item = items.get(i);
            String prefix = i == selected ? ">> " : "   ";
            emit(prefix + item.key() + " " + item.label());
        }
    }

    private Menu() {
        throw new UnsupportedOperationException();
    }
}
