// Menu sound traces and optional miniaudio playback.
// The trace is part of the parity contract; playback is not.
// See docs/spec/sound.md.

#ifndef TSI_SOUND_HPP
#define TSI_SOUND_HPP

#include <functional>
#include <map>
#include <memory>
#include <string>
#include <vector>

#include "miniaudio.h"

namespace tsi {

using Emitter = std::function<void(const std::string&)>;

class Sound {
public:
    struct Tone {
        std::string id;
        int freq_hz;
        int duration_ms;
    };

    ~Sound();

    static std::unique_ptr<Sound> load(const std::string& path, bool enabled);

    void play(const std::string& id);
    void dump(const Emitter& emit) const;

private:
    explicit Sound(bool enabled) : enabled_(enabled) {}

    void ensure_backend();

    bool enabled_;
    bool attempted_ = false;
    std::map<std::string, Tone> tones_;
    std::vector<std::string> trace_;
    std::unique_ptr<ma_engine> engine_;
};

}  // namespace tsi

#endif  // TSI_SOUND_HPP
