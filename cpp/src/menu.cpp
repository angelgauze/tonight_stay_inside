// The main menu state machine. See docs/spec/menu.md.

#include "menu.hpp"

#include <cctype>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>

namespace tsi {
namespace {

enum class Kind { Move, Empty, Key, Invalid };

struct Event {
    Kind kind;
    int delta = 0;
    std::string key;
};

Event classify(const std::string& line) {
    if (line == "\x1b[A" || line == "up") {
        return {Kind::Move, -1, ""};
    }
    if (line == "\x1b[B" || line == "down") {
        return {Kind::Move, 1, ""};
    }
    if (line.empty() || line == "enter") {
        // Enter with no number just shows the prompt again.
        return {Kind::Empty, 0, ""};
    }
    if (line.size() == 1 && line[0] >= '0' && line[0] <= '9') {
        return {Kind::Key, 0, line};
    }
    return {Kind::Invalid, 0, ""};
}

std::string trim(const std::string& text) {
    std::size_t begin = 0;
    while (begin < text.size() && std::isspace(static_cast<unsigned char>(text[begin]))) {
        ++begin;
    }
    std::size_t end = text.size();
    while (end > begin && std::isspace(static_cast<unsigned char>(text[end - 1]))) {
        --end;
    }
    return text.substr(begin, end - begin);
}

std::string normalize_title_line(const std::string& line) {
    std::string result;
    for (std::size_t i = 0; i < line.size(); ++i) {
        unsigned char byte = static_cast<unsigned char>(line[i]);
        // U+00A0 (no-break space) is UTF-8 C2 A0. Alignment is preserved by
        // turning it into an ordinary space.
        if (i + 1 < line.size() && byte == 0xC2 &&
            static_cast<unsigned char>(line[i + 1]) == 0xA0) {
            result.push_back(' ');
            ++i;
        } else {
            result.push_back(line[i]);
        }
    }
    while (!result.empty() && (result.back() == ' ' || result.back() == '\t' ||
                               result.back() == '\r')) {
        result.pop_back();
    }
    return result;
}

}  // namespace

Menu::Menu(std::vector<MenuItem> items, std::vector<std::string> title,
           std::string prompt_label, Writer write, Sound& sound)
    : items_(std::move(items)),
      title_(std::move(title)),
      prompt_label_(std::move(prompt_label)),
      write_(std::move(write)),
      sound_(sound),
      selected_(0) {}

Menu Menu::load(const std::string& path, Writer write, Sound& sound) {
    std::ifstream in(path);
    if (!in) {
        throw std::runtime_error("cannot open menu table: " + path);
    }
    std::vector<MenuItem> items;
    std::vector<std::string> seen;
    std::string raw;
    while (std::getline(in, raw)) {
        std::string row = trim(raw);
        if (row.empty() || row[0] == '#') {
            continue;
        }
        std::istringstream fields(row);
        std::string key;
        std::string label;
        std::string action;
        std::string extra;
        if (!(fields >> key >> label >> action) || (fields >> extra)) {
            throw std::runtime_error("bad menu row: " + raw);
        }
        if (key.size() != 1 || key[0] < '0' || key[0] > '9') {
            throw std::runtime_error("bad menu key: " + key);
        }
        for (const std::string& other : seen) {
            if (other == key) {
                throw std::runtime_error("duplicate menu key: " + key);
            }
        }
        if (action != "play" && action != "exit") {
            throw std::runtime_error("bad menu action: " + action);
        }
        seen.push_back(key);
        items.push_back(MenuItem{key, label, action});
    }
    if (items.empty()) {
        throw std::runtime_error("menu table is empty");
    }

    std::string title_path =
        (std::filesystem::path(path).parent_path() / "menu_title.txt").string();
    std::ifstream title_in(title_path, std::ios::binary);
    if (!title_in) {
        throw std::runtime_error("cannot open menu title: " + title_path);
    }
    std::vector<std::string> title;
    while (std::getline(title_in, raw)) {
        title.push_back(normalize_title_line(raw));
    }
    while (!title.empty() && title.front().empty()) {
        title.erase(title.begin());
    }
    while (!title.empty() && title.back().empty()) {
        title.pop_back();
    }
    if (title.empty()) {
        throw std::runtime_error("menu title is empty");
    }

    std::string prompt_path =
        (std::filesystem::path(path).parent_path() / "prompts.txt").string();
    auto prompts = Prompt::load(prompt_path);
    auto label = prompts.find("main");
    if (label == prompts.end()) {
        throw std::runtime_error("missing prompt id: main");
    }

    return Menu(std::move(items), std::move(title), label->second,
                std::move(write), sound);
}

void Menu::emit(const std::string& line) {
    write_(line + "\n");
}

std::string Menu::run(Reader read) {
    selected_ = 0;
    render();
    Prompt prompt(write_, read);
    while (true) {
        std::optional<std::string> line = prompt.ask(prompt_label_);
        if (!line) {
            return choose_exit();
        }
        Event event = classify(*line);
        switch (event.kind) {
            case Kind::Move: {
                int size = static_cast<int>(items_.size());
                int next = static_cast<int>(selected_) + event.delta;
                selected_ = static_cast<std::size_t>((next + size) % size);
                sound_.play("menu_move");
                render();
                break;
            }
            case Kind::Invalid: {
                reject();
                break;
            }
            case Kind::Empty: {
                break;
            }
            case Kind::Key: {
                std::size_t index = items_.size();
                for (std::size_t i = 0; i < items_.size(); ++i) {
                    if (items_[i].key == event.key) {
                        index = i;
                        break;
                    }
                }
                if (index == items_.size()) {
                    reject();
                } else {
                    return choose(index);
                }
                break;
            }
        }
    }
}

void Menu::render() {
    for (const std::string& line : title_) {
        emit(line);
    }
    for (std::size_t i = 0; i < items_.size(); ++i) {
        std::string prefix = i == selected_ ? ">> " : "   ";
        emit(prefix + items_[i].key + " " + items_[i].label);
    }
}

void Menu::reject() {
    sound_.play("menu_error");
    emit("error: invalid menu key");
    render();
}

std::string Menu::choose_exit() {
    sound_.play("menu_exit");
    emit("== goodbye ==");
    return "exit";
}

std::string Menu::choose(std::size_t index) {
    const MenuItem& item = items_[index];
    if (item.action == "play") {
        sound_.play("menu_play");
        emit("== starting game ==");
    } else {
        sound_.play("menu_exit");
        emit("== goodbye ==");
    }
    return item.action;
}

}  // namespace tsi
