// The main menu state machine. Rows come from data/menu.txt.
// See docs/spec/menu.md.

#ifndef TSI_MENU_HPP
#define TSI_MENU_HPP

#include <cstddef>
#include <string>
#include <vector>

#include "prompt.hpp"
#include "sound.hpp"

namespace tsi {

struct MenuItem {
    std::string key;
    std::string label;
    std::string action;
};

class Menu {
public:
    Menu(std::vector<MenuItem> items, std::vector<std::string> title,
         std::string prompt_label, Writer write, Sound& sound);

    static Menu load(const std::string& path, Writer write, Sound& sound);

    std::string run(Reader read);

private:
    void emit(const std::string& line);
    void render();
    void reject();
    std::string choose(std::size_t index);
    std::string choose_exit();

    std::vector<MenuItem> items_;
    std::vector<std::string> title_;
    std::string prompt_label_;
    Writer write_;
    Sound& sound_;
    std::size_t selected_;
};

}  // namespace tsi

#endif  // TSI_MENU_HPP
