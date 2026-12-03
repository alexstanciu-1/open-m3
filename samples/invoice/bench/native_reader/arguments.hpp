#pragma once
#include "plan.hpp"
#include <charconv>
#include <variant>

namespace openm3::read {
using Scalar = std::variant<std::nullptr_t, int64_t, double, std::string>;
using Argument = std::variant<Scalar, std::vector<Scalar>>;

inline int64_t page_number(std::string_view text) {
    int64_t value{};
    auto end = text.data() + text.size();
    auto parsed = std::from_chars(text.data(), end, value);
    if (parsed.ec != std::errc{} || parsed.ptr != end || value < 0)
        throw std::invalid_argument("invalid pagination value");
    return value;
}

inline void validate_arguments(const Step& step, std::span<const Argument> args) {
    for (const auto& input : step.inputs) {
        if (input.caller_index < 0) {
            if (input.kind == InputKind::page) page_number(input.literal);
            continue;
        }
        if (static_cast<size_t>(input.caller_index) >= args.size()) throw std::invalid_argument("missing query argument");
        const auto& arg = args[input.caller_index];
        if ((input.kind == InputKind::list) != std::holds_alternative<std::vector<Scalar>>(arg))
            throw std::invalid_argument("expected matching scalar/list argument");
        if (input.kind == InputKind::page) {
            auto n = std::get_if<int64_t>(&std::get<Scalar>(arg));
            if (!n || *n < 0) throw std::invalid_argument("pagination requires a nonnegative integer");
        }
    }
}

struct BoundCommand {
    std::string sql;
    std::vector<Scalar> values;
};

inline Scalar literal(const Parameter& input) {
    const auto& text = input.literal;
    if (input.kind == InputKind::page) return page_number(text);
    if (!text.starts_with('\'')) return text; // Preserve decimal precision on the wire.
    std::string value;
    for (size_t i = 1; i + 1 < text.size(); ++i) {
        value += text[i];
        if (text[i] == '\'') ++i;
    }
    return value;
}

inline BoundCommand bind_command(const Step& step, std::span<const int64_t> owners, std::span<const Argument> args) {
    BoundCommand result;
    std::string sql = step.sql;
    size_t owner_inputs = 0;
    if (step.parent) {
        OwnerBatch batch(owners);
        sql = step.batch_sql(batch).value();
        for (auto id : batch.parameters()) result.values.emplace_back(id);
        owner_inputs = result.values.size();
    }
    // Only list arity changes SQL. Skip quoted identifiers, including doubled backticks.
    size_t pos = 0, index = 0;
    bool quoted = false;
    for (size_t i = 0; i < sql.size(); ++i) {
        if (sql[i] == '`') quoted = !quoted;
        if (quoted || sql[i] != '?') continue;
        if (owner_inputs) { --owner_inputs; continue; }
        const auto& input = step.inputs.at(index++);
        if (input.kind != InputKind::list) {
            result.values.push_back(input.caller_index < 0 ? literal(input) : std::get<Scalar>(args[input.caller_index]));
            continue;
        }
        const auto& list = std::get<std::vector<Scalar>>(args[input.caller_index]);
        result.sql.append(sql, pos, i-pos);
        if (list.empty()) result.sql += "SELECT NULL WHERE FALSE";
        else {
            for (size_t n = 0; n < list.size(); ++n) result.sql += n ? ",?" : "?";
            result.values.insert(result.values.end(), list.begin(), list.end());
        }
        pos = i + 1;
    }
    result.sql.append(sql, pos);
    return result;
}
} // namespace openm3::read
