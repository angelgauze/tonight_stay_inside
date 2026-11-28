// A reusable prompt that leaves the cursor on the input line.
// See docs/spec/menu.md.

#ifndef TSI_PROMPT_HPP
#define TSI_PROMPT_HPP

#include <functional>
#include <map>
#include <optional>
#include <string>

namespace tsi {

using Writer = std::function<void(const std::string&)>;
using Reader = std::function<std::optional<std::string>()>;

class Prompt {
public:
    Prompt(Writer write, Reader read);

    std::optional<std::string> ask(const std::string& label);

    static std::map<std::string, std::string> load(const std::string& path);

    // Decode single keypresses from an interactive terminal. Raw mode is
    // entered for each read and restored immediately afterwards.
    static Reader make_key_reader();

private:
    Writer write_;
    Reader read_;
};

}  // namespace tsi

#endif  // TSI_PROMPT_HPP
