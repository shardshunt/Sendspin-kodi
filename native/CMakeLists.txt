cmake_minimum_required(VERSION 3.16)
project(sendspin_kodi_backend LANGUAGES C CXX)

include(FetchContent)
find_package(PkgConfig REQUIRED)
pkg_check_modules(AVAHI_CLIENT REQUIRED IMPORTED_TARGET avahi-client)

set(BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
set(SENDSPIN_BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(SENDSPIN_ENABLE_SOURCE OFF CACHE BOOL "" FORCE)
set(SENDSPIN_ENABLE_OPUS OFF CACHE BOOL "" FORCE)
set(SENDSPIN_ENABLE_COLOR OFF CACHE BOOL "" FORCE)
set(SENDSPIN_ENABLE_VISUALIZER OFF CACHE BOOL "" FORCE)

# LibreELEC provides ALSA but does not ship PortAudio. Build PortAudio into
# the backend as a static ALSA-only library so the add-on does not require
# libportaudio.so.2, JACK, PulseAudio, or PipeWire on the target box.
set(PA_BUILD_SHARED_LIBS OFF CACHE BOOL "" FORCE)
set(PA_BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(PA_BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
set(PA_USE_ALSA ON CACHE BOOL "" FORCE)
set(PA_USE_JACK OFF CACHE BOOL "" FORCE)
set(PA_USE_PULSEAUDIO OFF CACHE BOOL "" FORCE)
set(PA_USE_SNDIO OFF CACHE BOOL "" FORCE)

FetchContent_Declare(
    portaudio
    GIT_REPOSITORY https://github.com/PortAudio/portaudio.git
    GIT_TAG v19.7.0
    GIT_SHALLOW TRUE
)
FetchContent_MakeAvailable(portaudio)

FetchContent_Declare(
    sendspin_cpp
    GIT_REPOSITORY https://github.com/Sendspin/sendspin-cpp.git
    # renovate: datasource=github-releases depName=Sendspin/sendspin-cpp
    GIT_TAG v0.10.0
    GIT_SHALLOW FALSE
)
FetchContent_MakeAvailable(sendspin_cpp)

# Music Assistant 2.10.1 / aiosendspin 9.1.1 omits psk_category from the
# Noise handshake message. Apply the compatibility patch to the fetched tree.
function(apply_sendspin_compat_patch patch_file source_file marker)
    if(EXISTS "${patch_file}")
        file(READ "${source_file}" source_text)
        string(FIND "${source_text}" "${marker}" marker_position)
        if(marker_position EQUAL -1)
            execute_process(
                COMMAND git apply "${patch_file}"
                WORKING_DIRECTORY "${sendspin_cpp_SOURCE_DIR}"
                RESULT_VARIABLE patch_result
                OUTPUT_VARIABLE patch_output
                ERROR_VARIABLE patch_error
            )
            if(NOT patch_result EQUAL 0)
                message(FATAL_ERROR
                    "Could not apply sendspin-cpp compatibility patch:\n"
                    "${patch_output}\n${patch_error}")
            endif()
        endif()
    endif()
endfunction()

apply_sendspin_compat_patch(
    "${CMAKE_CURRENT_SOURCE_DIR}/patches/sendspin-cpp-legacy-psk-category.patch"
    "${sendspin_cpp_SOURCE_DIR}/src/noise_handshake.cpp"
    "SENDSPIN_KODI_LEGACY_CATEGORY_COMPAT")

# Music Assistant 2.10.1 / aiosendspin 9.1.1 uses the pre-v0.9 client message
# shapes. Keep these compatibility rewrites local to the fetched dependency.
set(SENDSPIN_PROTOCOL_SOURCE "${sendspin_cpp_SOURCE_DIR}/src/protocol.cpp")
file(READ "${SENDSPIN_PROTOCOL_SOURCE}" SENDSPIN_PROTOCOL_TEXT)
string(FIND "${SENDSPIN_PROTOCOL_TEXT}" "SENDSPIN_KODI_MA2101_CLIENT_HELLO_COMPAT" SENDSPIN_HELLO_MARKER)
if(SENDSPIN_HELLO_MARKER EQUAL -1)
    string(REPLACE
        [=[        JsonObject methods_obj = root["payload"]["supported_pair_methods"].to<JsonObject>();
        for (const auto& desc : msg->supported_pair_methods) {
            JsonObject method_obj = methods_obj[to_cstr(desc.method)].to<JsonObject>();
            const auto& out_channels = desc.out_channels;
            if (out_channels.has_value() && !out_channels->empty()) {
                JsonArray ch_arr = method_obj["out_channels"].to<JsonArray>();
                for (const auto& ch : out_channels.value()) {
                    ch_arr.add(to_cstr(ch));
                }
            }
            const auto& formats = desc.formats;
            if (formats.has_value() && !formats->empty()) {
                JsonArray fmt_arr = method_obj["formats"].to<JsonArray>();
                for (const auto& fmt : formats.value()) {
                    fmt_arr.add(to_cstr(fmt));
                }
            }
            const auto& locations = desc.locations;]=]
        [=[        // SENDSPIN_KODI_MA2101_CLIENT_HELLO_COMPAT: older list representation.
        JsonArray methods_array = root["payload"]["supported_pair_methods"].to<JsonArray>();
        for (const auto& desc : msg->supported_pair_methods) {
            JsonObject method_obj = methods_array.add<JsonObject>();
            method_obj["method"] = to_cstr(desc.method);
            const auto& out_channels = desc.out_channels;
            if (out_channels.has_value() && !out_channels->empty()) {
                JsonArray ch_arr = method_obj["out_channels"].to<JsonArray>();
                for (const auto& ch : out_channels.value()) {
                    ch_arr.add(to_cstr(ch));
                }
            }
            const auto& locations = desc.locations;]=]
        SENDSPIN_PROTOCOL_TEXT "${SENDSPIN_PROTOCOL_TEXT}")
    file(WRITE "${SENDSPIN_PROTOCOL_SOURCE}" "${SENDSPIN_PROTOCOL_TEXT}")
endif()

file(READ "${SENDSPIN_PROTOCOL_SOURCE}" SENDSPIN_PLAYER_TEXT)
string(FIND "${SENDSPIN_PLAYER_TEXT}" "SENDSPIN_KODI_MA2101_PLAYER_COMMANDS_COMPAT" SENDSPIN_COMMAND_MARKER)
if(SENDSPIN_COMMAND_MARKER EQUAL -1)
    string(REPLACE
        [=[        root["payload"]["player@v1_support"]["buffer_capacity"] =
            msg->player_v1_support.value().buffer_capacity;]=]
        [=[        root["payload"]["player@v1_support"]["buffer_capacity"] =
            msg->player_v1_support.value().buffer_capacity;
        // SENDSPIN_KODI_MA2101_PLAYER_COMMANDS_COMPAT
        JsonArray commands_list =
            root["payload"]["player@v1_support"]["supported_commands"].to<JsonArray>();
        commands_list.add("volume");
        commands_list.add("mute");]=]
        SENDSPIN_PLAYER_TEXT "${SENDSPIN_PLAYER_TEXT}")
    file(WRITE "${SENDSPIN_PROTOCOL_SOURCE}" "${SENDSPIN_PLAYER_TEXT}")
endif()

string(REPLACE
    [=[root["payload"]["player"]["output_delay_ms"] = player_state.output_delay_ms;]=]
    [=[root["payload"]["player"]["static_delay_ms"] = player_state.output_delay_ms;]=]
    SENDSPIN_PLAYER_TEXT "${SENDSPIN_PLAYER_TEXT}")
string(REPLACE
    [=[commands_list.add(to_cstr(cmd));]=]
    [=[if (cmd == SendspinPlayerCommand::SET_OUTPUT_DELAY) {
                commands_list.add("set_static_delay");
            }]=]
    SENDSPIN_PLAYER_TEXT "${SENDSPIN_PLAYER_TEXT}")
file(WRITE "${SENDSPIN_PROTOCOL_SOURCE}" "${SENDSPIN_PLAYER_TEXT}")

set(PORTAUDIO_SINK_SOURCE "${sendspin_cpp_SOURCE_DIR}/examples/common/portaudio_sink.cpp")
file(READ "${PORTAUDIO_SINK_SOURCE}" PORTAUDIO_SINK_TEXT)
string(FIND "${PORTAUDIO_SINK_TEXT}" "SENDSPIN_KODI_PORTAUDIO_DEVICE_DIAGNOSTICS" PORTAUDIO_DEVICE_MARKER)
if(PORTAUDIO_DEVICE_MARKER EQUAL -1)
    string(REPLACE
        [=[    PaDeviceIndex device = Pa_GetDefaultOutputDevice();]=]
        [=[    PaDeviceIndex device = select_output_device();]=]
        PORTAUDIO_SINK_TEXT "${PORTAUDIO_SINK_TEXT}")
    string(REPLACE
        [=[static constexpr size_t RING_BUFFER_CAPACITY = 16384;]=]
        [=[static constexpr size_t RING_BUFFER_CAPACITY = 16384;

// SENDSPIN_KODI_PORTAUDIO_DEVICE_DIAGNOSTICS: PortAudio's ALSA host API can
// report paNoDevice as its default while still exposing usable output
// devices. Prefer the requested ALSA identity, then the PortAudio default,
// then the first enumerated output device.
static PaDeviceIndex select_output_device() {
    const char* requested = std::getenv("SENDSPIN_AUDIO_DEVICE");
    const int device_count = Pa_GetDeviceCount();
    std::fprintf(stderr, "PortAudio: requested device '%s', output devices=%d\\n",
                 requested == nullptr ? "" : requested, device_count);
    if (requested != nullptr && requested[0] != '\0' && device_count >= 0) {
        for (PaDeviceIndex index = 0; index < device_count; ++index) {
            const PaDeviceInfo* info = Pa_GetDeviceInfo(index);
            if (info != nullptr && info->maxOutputChannels > 0) {
                std::fprintf(stderr, "PortAudio: device[%d] '%s' outputs=%d\\n",
                             index, info->name, info->maxOutputChannels);
            }
            if (info != nullptr && info->maxOutputChannels > 0 &&
                std::strstr(info->name, requested) != nullptr) {
                std::fprintf(stderr, "PortAudio: selected requested device[%d] '%s'\\n",
                             index, info->name);
                return index;
            }
        }
    }

    const PaDeviceIndex default_device = Pa_GetDefaultOutputDevice();
    if (default_device != paNoDevice) {
        const PaDeviceInfo* info = Pa_GetDeviceInfo(default_device);
        if (info != nullptr && info->maxOutputChannels > 0) {
            std::fprintf(stderr, "PortAudio: selected default device[%d] '%s'\\n",
                         default_device, info->name);
            return default_device;
        }
    }

    if (device_count >= 0) {
        for (PaDeviceIndex index = 0; index < device_count; ++index) {
            const PaDeviceInfo* info = Pa_GetDeviceInfo(index);
            if (info != nullptr && info->maxOutputChannels > 0) {
                std::fprintf(stderr, "PortAudio: selected first output device[%d] '%s'\\n",
                             index, info->name);
                return index;
            }
        }
    }
    return paNoDevice;
}]=]
        PORTAUDIO_SINK_TEXT "${PORTAUDIO_SINK_TEXT}")
    file(WRITE "${PORTAUDIO_SINK_SOURCE}" "${PORTAUDIO_SINK_TEXT}")
endif()

set(PORTAUDIO_SINK_HEADER "${sendspin_cpp_SOURCE_DIR}/examples/common/portaudio_sink.h")
file(READ "${PORTAUDIO_SINK_HEADER}" PORTAUDIO_SINK_HEADER_TEXT)
string(FIND "${PORTAUDIO_SINK_HEADER_TEXT}" "SENDSPIN_KODI_LAZY_PORTAUDIO_INIT" PORTAUDIO_LAZY_HEADER_MARKER)
if(PORTAUDIO_LAZY_HEADER_MARKER EQUAL -1)
    string(REPLACE
        [=[    bool muted_{false};]=]
        [=[    bool muted_{false};
    bool portaudio_initialized_{false};
    // SENDSPIN_KODI_LAZY_PORTAUDIO_INIT]=]
        PORTAUDIO_SINK_HEADER_TEXT "${PORTAUDIO_SINK_HEADER_TEXT}")
    file(WRITE "${PORTAUDIO_SINK_HEADER}" "${PORTAUDIO_SINK_HEADER_TEXT}")
endif()

file(READ "${PORTAUDIO_SINK_SOURCE}" PORTAUDIO_LAZY_TEXT)
string(FIND "${PORTAUDIO_LAZY_TEXT}" "SENDSPIN_KODI_LAZY_PORTAUDIO_INIT" PORTAUDIO_LAZY_SOURCE_MARKER)
if(PORTAUDIO_LAZY_SOURCE_MARKER EQUAL -1)
    string(REPLACE
        [=[PortAudioSink::PortAudioSink() : ring_buffer_(RING_BUFFER_CAPACITY) {
    PaError err = Pa_Initialize();
    if (err != paNoError) {
        fprintf(stderr, "PortAudio init failed: %s\n", Pa_GetErrorText(err));
    }
}]=]
        [=[// SENDSPIN_KODI_LAZY_PORTAUDIO_INIT: wait until Kodi releases the target device.
PortAudioSink::PortAudioSink() : ring_buffer_(RING_BUFFER_CAPACITY) {}]=]
        PORTAUDIO_LAZY_TEXT "${PORTAUDIO_LAZY_TEXT}")
    string(REPLACE
        [=[PortAudioSink::~PortAudioSink() {
    stop();
    Pa_Terminate();
}]=]
        [=[PortAudioSink::~PortAudioSink() {
    stop();
    if (portaudio_initialized_) {
        Pa_Terminate();
    }
}]=]
        PORTAUDIO_LAZY_TEXT "${PORTAUDIO_LAZY_TEXT}")
    string(REPLACE
        [=[bool PortAudioSink::configure(uint32_t sample_rate, uint8_t channels, uint8_t bits_per_sample) {
    stop();]=]
        [=[bool PortAudioSink::configure(uint32_t sample_rate, uint8_t channels, uint8_t bits_per_sample) {
    if (!portaudio_initialized_) {
        PaError initialize_error = Pa_Initialize();
        if (initialize_error != paNoError) {
            fprintf(stderr, "PortAudio init failed: %s\n", Pa_GetErrorText(initialize_error));
            return false;
        }
        portaudio_initialized_ = true;
    }
    stop();]=]
        PORTAUDIO_LAZY_TEXT "${PORTAUDIO_LAZY_TEXT}")
    file(WRITE "${PORTAUDIO_SINK_SOURCE}" "${PORTAUDIO_LAZY_TEXT}")
endif()

# The server's older schema calls the adjustable-delay command
# set_static_delay and carries static_delay_ms; v0.9.3 used output_delay names.
set(SENDSPIN_COMMAND_SOURCE "${sendspin_cpp_SOURCE_DIR}/src/protocol_messages.h")
file(READ "${SENDSPIN_COMMAND_SOURCE}" SENDSPIN_COMMAND_TEXT)
string(REPLACE
    [=[    if (str == "set_output_delay") {]=]
    [=[    if (str == "set_output_delay" || str == "set_static_delay") {]=]
    SENDSPIN_COMMAND_TEXT "${SENDSPIN_COMMAND_TEXT}")
file(WRITE "${SENDSPIN_COMMAND_SOURCE}" "${SENDSPIN_COMMAND_TEXT}")

string(REPLACE
    [=[    if (auto v = read_uint_field<uint16_t>(player_object["output_delay_ms"], "output_delay_ms")) {
        player_cmd->output_delay_ms = v;
    }]=]
    [=[    if (auto v = read_uint_field<uint16_t>(player_object["static_delay_ms"], "static_delay_ms")) {
        player_cmd->output_delay_ms = v;
    } else if (auto v = read_uint_field<uint16_t>(player_object["output_delay_ms"], "output_delay_ms")) {
        player_cmd->output_delay_ms = v;
    }]=]
    SENDSPIN_PLAYER_TEXT "${SENDSPIN_PLAYER_TEXT}")
file(WRITE "${SENDSPIN_PROTOCOL_SOURCE}" "${SENDSPIN_PLAYER_TEXT}")

set(SENDSPIN_CPP_EXAMPLES_DIR "${sendspin_cpp_SOURCE_DIR}/examples/common")

add_executable(sendspin-kodi-backend
    backend_main.cpp
    control_socket.cpp
    mdns_advertiser.cpp
    "${SENDSPIN_CPP_EXAMPLES_DIR}/file_persistence_provider.cpp"
    "${SENDSPIN_CPP_EXAMPLES_DIR}/portaudio_sink.cpp"
)
target_compile_features(sendspin-kodi-backend PRIVATE cxx_std_20)
target_include_directories(sendspin-kodi-backend PRIVATE "${SENDSPIN_CPP_EXAMPLES_DIR}")
target_link_libraries(sendspin-kodi-backend PRIVATE sendspin portaudio_static PkgConfig::AVAHI_CLIENT)
target_compile_definitions(sendspin-kodi-backend PRIVATE SENDSPIN_KODI_VERSION="0.1.0")
