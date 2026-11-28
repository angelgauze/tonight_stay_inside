// Reusable prompt and terminal input. See docs/spec/menu.md.

#include "prompt.hpp"

#include <fstream>
#include <iostream>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <utility>

#if defined(_WIN32)
#include <conio.h>
#else
#include <poll.h>
#include <termios.h>
#include <unistd.h>
#endif

namespace tsi {
namespace {

bool is_silent_token(const std::string& token) {
    return token == "up" || token == "down" || token == "\x1b[A" ||
           token == "\x1b[B" || token.empty() || token == "enter";
}

std::string trim(const std::string& text) {
    std::size_t begin = 0;
    while (begin < text.size() &&
           (text[begin] == ' ' || text[begin] == '\t' || text[begin] == '\r')) {
        ++begin;
    }
    std::size_t end = text.size();
    while (end > begin &&
           (text[end - 1] == ' ' || text[end - 1] == '\t' || text[end - 1] == '\r')) {
        --end;
    }
    return text.substr(begin, end - begin);
}

}  // namespace

Prompt::Prompt(Writer write, Reader read)
    : write_(std::move(write)), read_(std::move(read)) {}

std::optional<std::string> Prompt::ask(const std::string& label) {
    write_(label + " > ");
    std::optional<std::string> token = read_();
    if (!token || is_silent_token(*token)) {
        write_("\n");
    } else {
        write_(*token + "\n");
    }
    return token;
}

std::map<std::string, std::string> Prompt::load(const std::string& path) {
    std::ifstream in(path);
    if (!in) {
        throw std::runtime_error("cannot open prompt table: " + path);
    }
    std::map<std::string, std::string> prompts;
    std::string raw;
    while (std::getline(in, raw)) {
        std::string line = trim(raw);
        if (line.empty() || line[0] == '#') {
            continue;
        }
        std::istringstream fields(line);
        std::string id;
        std::string label;
        if (!(fields >> id) || !std::getline(fields, label)) {
            throw std::runtime_error("bad prompt row: " + raw);
        }
        label = trim(label);
        if (label.empty()) {
            throw std::runtime_error("bad prompt row: " + raw);
        }
        if (!prompts.emplace(id, label).second) {
            throw std::runtime_error("duplicate prompt id: " + id);
        }
    }
    if (prompts.empty()) {
        throw std::runtime_error("prompt table is empty");
    }
    return prompts;
}

#if defined(_WIN32)
Reader Prompt::make_key_reader() {
    return []() -> std::optional<std::string> {
        int first = _getch();
        if (first == 3 || first == 4) {
            return std::nullopt;
        }
        if (first == '\r' || first == '\n') {
            return std::string();
        }
        if (first == 0 || first == 0xE0) {
            int second = _getch();
            if (second == 72) {
                return std::string("up");
            }
            if (second == 80) {
                return std::string("down");
            }
            return std::string("\x1b");
        }
        return std::string(1, static_cast<char>(first));
    };
}
#else
namespace {

class RawMode {
public:
    RawMode() : fd_(STDIN_FILENO), active_(false) {
        if (tcgetattr(fd_, &saved_) != 0) {
            throw std::runtime_error("cannot read terminal attributes");
        }
    }

    ~RawMode() {
        if (active_) {
            tcsetattr(fd_, TCSADRAIN, &saved_);
        }
    }

    void enter() {
        termios raw = saved_;
        cfmakeraw(&raw);
        if (tcsetattr(fd_, TCSANOW, &raw) != 0) {
            throw std::runtime_error("cannot enter raw mode");
        }
        active_ = true;
    }

    void leave() {
        if (active_) {
            tcsetattr(fd_, TCSADRAIN, &saved_);
            active_ = false;
        }
    }

    int read_byte(int timeout_ms = -1) {
        if (timeout_ms >= 0) {
            pollfd pfd{fd_, POLLIN, 0};
            if (poll(&pfd, 1, timeout_ms) <= 0) {
                return -1;
            }
        }
        unsigned char byte = 0;
        ssize_t count = ::read(fd_, &byte, 1);
        return count == 1 ? static_cast<int>(byte) : -1;
    }

private:
    int fd_;
    termios saved_;
    bool active_;
};

}  // namespace

Reader Prompt::make_key_reader() {
    if (!isatty(STDIN_FILENO)) {
        // Piped stdin has no terminal to put in raw mode; fall back to lines.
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
    auto mode = std::make_shared<RawMode>();
    return [mode]() -> std::optional<std::string> {
        mode->enter();
        std::optional<std::string> result;
        try {
            int first = mode->read_byte();
            if (first < 0 || first == 3 || first == 4) {
                result = std::nullopt;
            } else if (first == '\r' || first == '\n') {
                result = std::string();
            } else if (first == 0x1B) {
                int bracket = mode->read_byte(100);
                int code = bracket < 0 ? -1 : mode->read_byte(100);
                if (bracket == '[' && code == 'A') {
                    result = std::string("up");
                } else if (bracket == '[' && code == 'B') {
                    result = std::string("down");
                } else {
                    result = std::string("\x1b");
                }
            } else {
                result = std::string(1, static_cast<char>(first));
            }
        } catch (...) {
            mode->leave();
            throw;
        }
        mode->leave();
        return result;
    };
}
#endif

}  // namespace tsi
