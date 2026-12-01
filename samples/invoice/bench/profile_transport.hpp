// Benchmark-only transports for the fixed, single-connection invoice INSERT workload.
#pragma once
#include <scpp/mysqli/execute_values.hpp>
#include <scpp/mysqli/prepare.hpp>
#include <scpp/mysqli/query.hpp>
#include <scpp/mysqli/errno_code.hpp>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <map>
#include <stdexcept>
#include <string>
#include <string_view>

namespace profile {
using Clock = std::chrono::steady_clock;
struct Metric {
    unsigned long calls{};
    Clock::duration elapsed{};
};
inline std::map<std::string, Metric> metrics;
struct Timer {
    Metric& metric;
    Clock::time_point start = Clock::now();
    explicit Timer(const char* name) : metric(metrics[name]) {}
    ~Timer() { metric.elapsed += Clock::now() - start; ++metric.calls; }
};
inline size_t plain_sql_bytes = 0;
inline void report() {
    if (plain_sql_bytes) std::fprintf(stderr, "plain_sql_bytes %zu 0\n", plain_sql_bytes);
    for (const auto& [label, m] : metrics)
        std::fprintf(stderr, "%s %lu %.9f\n", label.c_str(), m.calls,
                     std::chrono::duration<double>(m.elapsed).count());
}

inline std::string_view view(const scpp::string& value) {
    return {value.data(), static_cast<size_t>(value.size())};
}

// Only handles controlled INSERT templates with placeholders in the VALUES list.
// The benchmark explicitly enables NO_BACKSLASH_ESCAPES on its session.
inline scpp::string literal_insert(std::string_view sql, const scpp::string& types, const scpp::dynamic& bindings) {
    Timer timer("render_literals");
    auto values = sql.find(" VALUES ");
    if (values == sql.npos || !sql.starts_with("INSERT INTO ")) throw std::runtime_error("Expected INSERT");
    std::string out(sql.substr(0, values));
    size_t i = 0;
    for (char c : sql.substr(values)) {
        if (c != '?') { out.push_back(c); continue; }
        if (i >= view(types).size()) throw std::runtime_error("Missing bind type");
        const auto value = bindings.read(static_cast<scpp::int64>(i));
        char type = types.data()[i++];
        if (value.kind() == scpp::boxed_kind::null) out += "NULL";
        else if (type == 'i' && value.kind() == scpp::boxed_kind::integer) out += std::to_string(value.get_integer());
        else if (type == 's' && value.kind() == scpp::boxed_kind::string) {
            out.push_back('\'');
            const auto text = value.get_string();
            for (char ch : view(text)) {
                if (ch == '\'') out.push_back('\'');
                out.push_back(ch);
            }
            out.push_back('\'');
        } else throw std::runtime_error("Unexpected parameter type");
    }
    if (i != view(types).size() || i != static_cast<size_t>(bindings.container_size()))
        throw std::runtime_error("Parameter count mismatch");
    return scpp::string(out.data(), out.size());
}

inline scpp::bool_t execute_values(const scpp::mysqli_stmt& stmt, const scpp::string& types,
                                   const scpp::dynamic& bindings) {
    Timer timer("bind_and_execute");
    return scpp::mysqli_api::execute_values(stmt, types, bindings);
}

inline std::string_view transport() {
    static const char* configured = std::getenv("OM3_BENCH_TRANSPORT");
    return configured ? configured : "cached";
}

void plain_insert(const scpp::mysqli& db, const scpp::string& sql,
                  const scpp::string& types, const scpp::dynamic& bindings);
bool bulk_execute(const scpp::string& sql, const scpp::string& types, const scpp::dynamic& bindings);
}
