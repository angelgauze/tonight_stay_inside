// Sound trace and miniaudio backend. See docs/spec/sound.md.

#define MINIAUDIO_IMPLEMENTATION
#include "miniaudio.h"

#include "sound.hpp"

#include <chrono>
#include <cctype>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <thread>

namespace tsi {
namespace {

constexpr int kSampleRate = 44100;
constexpr double kAmplitude = 8000.0;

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

}  // namespace

Sound::~Sound() {
    if (engine_) {
        ma_engine_uninit(engine_.get());
    }
}

std::unique_ptr<Sound> Sound::load(const std::string& path, bool enabled) {
    std::unique_ptr<Sound> sound(new Sound(enabled));
    std::ifstream in(path);
    if (!in) {
        throw std::runtime_error("cannot open sound table: " + path);
    }
    std::string raw;
    while (std::getline(in, raw)) {
        std::string row = trim(raw);
        if (row.empty() || row[0] == '#') {
            continue;
        }
        std::istringstream fields(row);
        std::string id;
        std::string freq;
        std::string duration;
        std::string extra;
        if (!(fields >> id >> freq >> duration) || (fields >> extra)) {
            throw std::runtime_error("bad sound row: " + raw);
        }
        if (sound->tones_.count(id) != 0) {
            throw std::runtime_error("duplicate sound id: " + id);
        }
        int hz = 0;
        int ms = 0;
        try {
            hz = std::stoi(freq);
            ms = std::stoi(duration);
        } catch (const std::exception&) {
            throw std::runtime_error("bad sound number in " + raw);
        }
        if (hz <= 0 || ms <= 0) {
            throw std::runtime_error("sound values must be positive in " + raw);
        }
        sound->tones_[id] = Tone{id, hz, ms};
    }
    if (sound->tones_.empty()) {
        throw std::runtime_error("sound table is empty");
    }
    return sound;
}

void Sound::play(const std::string& id) {
    auto found = tones_.find(id);
    if (found == tones_.end()) {
        throw std::runtime_error("unknown sound id: " + id);
    }
    const Tone& tone = found->second;
    trace_.push_back(tone.id + " " + std::to_string(tone.freq_hz) + " " +
                     std::to_string(tone.duration_ms));
    if (!enabled_) {
        return;
    }
    if (!attempted_) {
        attempted_ = true;
        ensure_backend();
    }
    if (!enabled_ || !engine_) {
        return;
    }

    const int frames = kSampleRate * tone.duration_ms / 1000;
    std::vector<std::int16_t> pcm(static_cast<std::size_t>(frames));
    for (int i = 0; i < frames; ++i) {
        double value = std::sin(2.0 * 3.14159265358979323846 * tone.freq_hz * i /
                                kSampleRate);
        pcm[static_cast<std::size_t>(i)] =
            static_cast<std::int16_t>(value * kAmplitude);
    }

    ma_audio_buffer_config config = ma_audio_buffer_config_init(
        ma_format_s16, 1, static_cast<ma_uint64>(frames), pcm.data(), nullptr);
    ma_audio_buffer buffer;
    if (ma_audio_buffer_init(&config, &buffer) != MA_SUCCESS) {
        enabled_ = false;
        return;
    }
    ma_sound sound;
    if (ma_sound_init_from_data_source(engine_.get(), &buffer, 0, nullptr,
                                       &sound) != MA_SUCCESS) {
        ma_audio_buffer_uninit(&buffer);
        enabled_ = false;
        return;
    }
    ma_sound_start(&sound);
    while (ma_sound_is_playing(&sound)) {
        std::this_thread::sleep_for(std::chrono::milliseconds(5));
    }
    ma_sound_uninit(&sound);
    ma_audio_buffer_uninit(&buffer);
}

void Sound::dump(const Emitter& emit) const {
    for (const std::string& entry : trace_) {
        emit(entry);
    }
}

void Sound::ensure_backend() {
    engine_ = std::make_unique<ma_engine>();
    if (ma_engine_init(nullptr, engine_.get()) != MA_SUCCESS) {
        engine_.reset();
        enabled_ = false;
    }
}

}  // namespace tsi
