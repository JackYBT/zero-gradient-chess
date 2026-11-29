// Writes tensors as raw little-endian files plus a JSON manifest (name, dtype, shape).
// Used by the dump harnesses; it adds no values of its own.
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <string>
#include <vector>

class DumpWriter {
public:
    explicit DumpWriter(std::string directory) : dir_(std::move(directory)) {
        const uint16_t probe = 1;
        if (*reinterpret_cast<const uint8_t*>(&probe) != 1) fail("big-endian hosts are not supported", "");
    }
    void put(const std::string& name, const char* dtype, const std::vector<long>& shape,
             const void* data, size_t bytes) {
        const std::string path = dir_ + "/" + name + ".bin";
        FILE* f = std::fopen(path.c_str(), "wb");
        if (!f) fail("cannot open for writing: ", path);
        if (bytes && std::fwrite(data, 1, bytes, f) != bytes) fail("short write: ", path);
        std::fclose(f);
        std::string dims;
        for (size_t i = 0; i < shape.size(); i++) dims += (i ? ", " : "") + std::to_string(shape[i]);
        entries_ += std::string(entries_.empty() ? "" : ",\n  ") + "{\"name\": \"" + name +
                    "\", \"dtype\": \"" + dtype + "\", \"shape\": [" + dims + "]}";
    }
    void count(const std::string& name, long value) {
        counts_ += std::string(counts_.empty() ? "" : ", ") + "\"" + name + "\": " + std::to_string(value);
    }
    void finish() {
        const std::string path = dir_ + "/manifest.json";
        FILE* f = std::fopen(path.c_str(), "w");
        if (!f) fail("cannot open for writing: ", path);
        std::fprintf(f, "{\"tensors\": [\n  %s\n], \"counts\": {%s}}\n", entries_.c_str(), counts_.c_str());
        std::fclose(f);
    }

private:
    [[noreturn]] static void fail(const char* what, const std::string& path) {
        std::fprintf(stderr, "dump: %s%s\n", what, path.c_str());
        std::exit(2);
    }
    std::string dir_, entries_, counts_;
};
