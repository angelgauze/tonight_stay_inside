// Entry point for the C++ build of Tonight, Stay Inside.
// See docs/spec/menu.md and docs/spec/sound.md.

#include <cstdlib>
#include <fstream>
#include <iostream>
#include <memory>
#include <optional>
#include <string>
#include <vector>

#if defined(_WIN32)
#include <io.h>
#else
#include <unistd.h>
#endif

#include "menu.hpp"
#include "prompt.hpp"
#include "sound.hpp"

namespace {

struct Options {
    std::string script;
    std::string data_dir = "data";
    bool force_sound = false;
    bool no_sound = false;
    bool dump_sounds = false;
    bool dump_fsm = false;
};

bool is_tty() {
#if defined(_WIN32)
    return _isatty(_fileno(stdout)) != 0;
#else
    return isatty(STDOUT_FILENO) != 0;
#endif
}

int usage(const std::string& message) {
    std::cerr << "error: " << message << '\n';
    return 2;
}

tsi::Reader make_reader(const std::string& script) {
    if (script.empty()) {
        return []() -> std::optional<std::string> {
            std::string line;
            if (!std::getline(std::cin, line)) {
                return std::nullopt;
            }
            if (!line.empty() && line.back() == '\r') {
                line.pop_back();
            }
            return line;
        };
    }

    auto lines = std::make_shared<std::vector<std::string>>();
    std::ifstream in(script);
    if (!in) {
        return []() -> std::optional<std::string> { return std::nullopt; };
    }
    std::string line;
    while (std::getline(in, line)) {
        if (!line.empty() && line.back() == '\r') {
            line.pop_back();
        }
        lines->push_back(line);
    }
    std::size_t index = 0;
    return [lines, index]() mutable -> std::optional<std::string> {
        if (index >= lines->size()) {
            return std::nullopt;
        }
        return (*lines)[index++];
    };
}

}  // namespace

int main(int argc, char** argv) {
    Options options;
    for (int i = 1; i < argc; ++i) {
        std::string arg = argv[i];
        if (arg == "--script" || arg == "--data-dir" || arg == "--seed") {
            if (++i >= argc) {
                return usage(arg + " needs a value");
            }
            std::string value = argv[i];
            if (arg == "--script") {
                options.script = value;
            } else if (arg == "--data-dir") {
                options.data_dir = value;
            }
            // --seed is accepted but unused by the menu.
        } else if (arg == "--no-color") {
            // Accepted for command-line parity with the other languages.
        } else if (arg == "--menu-only") {
            // Accepted for command-line parity; the C++ build is menu-only
            // until the game loop is ported.
        } else if (arg == "--sound") {
            options.force_sound = true;
        } else if (arg == "--no-sound") {
            options.no_sound = true;
        } else if (arg == "--dump-sounds") {
            options.dump_sounds = true;
        } else if (arg == "--dump-fsm") {
            options.dump_fsm = true;
        } else {
            return usage("unknown option " + arg);
        }
    }

    if (options.dump_fsm) {
        std::cerr << "error: --dump-fsm not implemented yet\n";
        return 2;
    }
    if (!options.script.empty()) {
        std::ifstream check(options.script);
        if (!check) {
            return usage("cannot open script: " + options.script);
        }
    }

    bool sound_on = false;
    if (!options.no_sound) {
        if (options.force_sound) {
            sound_on = true;
        } else if (options.script.empty() && std::getenv("NO_SOUND") == nullptr) {
            sound_on = is_tty();
        }
    }

    try {
        auto sound = tsi::Sound::load(options.data_dir + "/sounds.txt", sound_on);
        tsi::Writer write = [](const std::string& text) {
            std::cout << text;
            std::cout.flush();
        };
        tsi::Writer game_write = options.dump_sounds
            ? tsi::Writer([](const std::string&) {}) : write;
        tsi::Menu menu = tsi::Menu::load(
            options.data_dir + "/menu.txt", game_write, *sound);
        tsi::Reader read = options.script.empty()
            ? tsi::Prompt::make_key_reader() : make_reader(options.script);
        std::string action = menu.run(read);
        if (options.dump_sounds) {
            sound->dump([&write](const std::string& line) { write(line + "\n"); });
        }
        std::cout.flush();
        return action == "play" || action == "exit" ? 0 : 1;
    } catch (const std::exception& exc) {
        std::cerr << "error: " << exc.what() << '\n';
        return 2;
    }
}
