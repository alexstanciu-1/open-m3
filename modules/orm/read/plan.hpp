// Include the application's generated reflection header before preparing queries.
#pragma once
#include "openm3_storage.hpp"
#include <algorithm>
#include <array>
#include <cstdint>
#include <span>
#include <optional>
#include <stdexcept>
#include <string>
#include <vector>

namespace openm3::read {
namespace schema = App::metadata::module_openm3;
namespace attr = App::scpp_records_ns_OpenM3_ns_Reflection;
using namespace App::selected;

enum class Membership { complete, filtered };

struct Column {
    std::string_view name;          // borrowed from static schema metadata
    const storage::Column* storage; // junction owner keys use the referenced parent key type
    const property* destination;    // null for bookkeeping-only columns and unprojected Id
    bool from_junction = false;
};

enum class InputKind { scalar, list, page };

struct Parameter {
    int64_t caller_index;           // -1 for a numeric literal
    std::string literal;            // owned so the parsed tree can be discarded
    InputKind kind = InputKind::scalar;
};

// Parent IDs originate from the preceding result. Only a strictly consecutive
// ascending batch can be represented by its inclusive endpoints.
class OwnerBatch {
    std::span<const int64_t> ids;
    std::array<int64_t, 2> endpoints{};
    bool contiguous = false;
public:
    explicit OwnerBatch(std::span<const int64_t> keys) : ids(keys) {
        if (keys.size() < 3) return;
        contiguous = std::adjacent_find(keys.begin(), keys.end(), [](int64_t a, int64_t b) {
            return b <= a || a + 1 != b;
        }) == keys.end();
        if (contiguous) endpoints = {keys.front(), keys.back()};
    }
    bool uses_range() const { return contiguous; }
    std::span<const int64_t> parameters() const {
        return contiguous ? std::span<const int64_t>(endpoints) : ids;
    }
};

struct Step {
    const schema_property* collection;
    std::optional<size_t> parent;   // parent identity output supplies this batch's keys
    std::optional<size_t> owner_slot;
    size_t identity_slot{};
    bool projects_identity{};
    Membership on_success = Membership::complete;
    std::vector<Column> columns;
    std::optional<Parameter> predicate_input;
    std::string sql;
    std::vector<Parameter> inputs;
    std::string listing;
    const storage::Occurrence* occurrence{};
    size_t owner_placeholder = std::string::npos;

    // Owner keys precede the predicate bind. An empty batch performs no I/O.
    std::optional<std::string> batch_sql(size_t owners) const {
        if (!parent || !owners) return std::nullopt;
        std::string result(sql, 0, owner_placeholder);
        for (size_t i = 0; i < owners; ++i) result += i ? ",?" : "?";
        result.append(sql, owner_placeholder + 1);
        return result;
    }

    std::optional<std::string> batch_sql(const OwnerBatch& batch) const {
        if (!batch.uses_range()) return batch_sql(batch.parameters().size());
        if (!parent) return std::nullopt;
        constexpr std::string_view prefix = " IN (";
        return sql.substr(0, owner_placeholder - prefix.size()) + " BETWEEN ? AND ?" +
               sql.substr(owner_placeholder + 2);
    }
};

struct Plan {
    std::vector<Step> steps;        // parents precede children
    size_t caller_inputs{};
};

namespace detail {
inline std::string quoted(std::string_view name) {
    std::string out = "`";
    for (char c : name) {
        if (c == '`') out += '`';
        out += c;
    }
    return out + "`";
}

inline const schema_property* lookup(const model_descriptor& model, std::string_view name) {
    for (const auto& member : model.properties)
        if (member.field->name == name) return &member;
    return nullptr;
}

inline const storage::Occurrence& occurrence(const storage::Occurrence* parent, const schema_property* edge) {
    auto parent_id = parent ? parent - storage::occurrences.data() : -1;
    for (const auto& row : storage::occurrences)
        if (row.parent == parent_id && row.edge == edge) return row;
    throw std::invalid_argument("unmapped relationship");
}

inline const storage::Column* scalar_column(const storage::Occurrence& row, std::string_view name) {
    for (const auto& column : row.columns)
        if ((column.field ? column.field->name : column.name) == name) return &column;
    return nullptr;
}

inline const storage::Occurrence& related(const storage::Occurrence& parent, const schema_property* member) {
    const auto& row = occurrence(&parent, member);
    if (row.owner.empty())
        throw std::invalid_argument("missing relationship owner key at " + std::string(member->field->name));
    return row;
}

inline std::string source_table(const storage::Occurrence& row, const std::string& alias, const std::string& link) {
    auto target = quoted(row.table) + " " + alias;
    if (row.junction.empty()) return target;
    return quoted(row.junction) + " " + link + " JOIN " + target + " ON " +
           link + "." + quoted(row.target_column) + " = " + alias + "." + quoted(row.identity);
}

template<class Op> const char* comparison(Op op) {
    switch (op) {
        case Op::equal: return "=";
        case Op::unequal: return "<>";
        case Op::less: return "<";
        case Op::less_equal: return "<=";
        case Op::greater: return ">";
        case Op::greater_equal: return ">=";
        case Op::is_null: return "IS NULL";
        case Op::is_not_null: return "IS NOT NULL";
        case Op::like_value: return "LIKE";
        case Op::not_like: return "NOT LIKE";
        case Op::in_list: return "IN";
        case Op::not_in: return "NOT IN";
    }
    throw std::invalid_argument("invalid comparison operator");
}

inline size_t column(Step& step, std::string_view name, const property* destination = nullptr) {
    for (size_t i = 0; i < step.columns.size(); ++i) {
        if (step.columns[i].from_junction || step.columns[i].name != name) continue;
        if (destination) step.columns[i].destination = destination;
        return i;
    }
    for (const auto& physical : step.occurrence->columns) {
        if (physical.name == name) {
            step.columns.push_back({physical.name, &physical, destination});
            return step.columns.size() - 1;
        }
    }
    throw std::invalid_argument("unmapped result column " + std::string(name));
}

class Builder {
    std::string_view source;
    Plan plan;

    template<class Span> std::string_view text(const Span& span) const {
        return source.substr(span->start, span->end - span->start);
    }

    template<class Predicate>
    std::string condition(const storage::Occurrence& row, const Predicate& p, int depth = 0) {
        const auto name = text(p.path.at(depth));
        const auto* member = lookup(*row.edge->target, name);
        const auto alias = "r" + std::to_string(depth);
        using Op = decltype(p.op);
        bool null_test = p.op == Op::is_null || p.op == Op::is_not_null;
        if (depth + 1 == p.path.size()) {
            if (null_test && member && member->target && member->field->element_type.empty()) {
                const auto& child = related(row, member);
                std::string exists = p.op == Op::is_null ? "NOT EXISTS" : "EXISTS";
                return exists + " (SELECT 1 FROM " + quoted(child.table) + " n WHERE n." +
                       quoted(child.owner) + " = " + alias + "." + quoted(row.identity) + ")";
            }
            const auto* field = scalar_column(row, name);
            if (!field)
                throw std::invalid_argument("expected scalar predicate at " + std::string(name));
            std::string suffix = " ?";
            if (null_test) suffix.clear();
            if (p.op == Op::in_list || p.op == Op::not_in) suffix = " (?)";
            return alias + "." + quoted(field->name) + " " + comparison(p.op) + suffix;
        }
        if (!member) throw std::invalid_argument("unknown predicate path " + std::string(name));
        const auto& child_row = related(row, member);
        const auto next = "r" + std::to_string(depth + 1);
        const auto link = "j" + std::to_string(depth + 1);
        return "EXISTS (SELECT 1 FROM " + source_table(child_row, next, link) +
               " WHERE " + (child_row.junction.empty() ? next : link) + "." + quoted(child_row.owner) + " = " + alias + "." + quoted(row.identity) + " AND " +
               condition(child_row, p, depth + 1) + ")";
    }

    template<class Node>
    void select(size_t index, const Node& node) {
        const auto& row = *plan.steps[index].occurrence;
        for (int64_t i = 0; i < node.children.size(); ++i) {
            const auto& child = node.children.at(i);
            const auto name = text(child->name);
            const auto* member = lookup(*row.edge->target, name);
            const auto* field = scalar_column(row, name);
            if (!member && !field) throw std::invalid_argument("unknown field " + std::string(name));
            if (member && member->target) {
                if (!child->children.size()) throw std::invalid_argument("select relationship fields explicitly");
                const auto& child_row = related(row, member);
                size_t next = 0;
                for (; next < plan.steps.size(); ++next)
                    if (plan.steps[next].parent == index && plan.steps[next].collection == member) break;
                if (next == plan.steps.size()) {
                    Step nested{member, index};
                    nested.occurrence = &child_row;
                    if (child_row.junction.empty()) {
                        nested.owner_slot = column(nested, child_row.owner);
                    } else {
                        nested.owner_slot = 0;
                        const auto& parent_step = plan.steps[index];
                        const auto* key_type = parent_step.columns[parent_step.identity_slot].storage;
                        nested.columns.push_back({child_row.owner, key_type, nullptr, true});
                    }
                    nested.identity_slot = column(nested, child_row.identity);
                    plan.steps.push_back(std::move(nested));
                } else if (plan.steps[next].on_success == Membership::filtered || child->predicate) {
                    throw std::invalid_argument("ambiguous repeated collection with WHERE");
                }
                select(next, *child.operator->());
            } else {
                if (child->children.size()) throw std::invalid_argument("cannot traverse scalar " + std::string(name));
                auto& step = plan.steps[index];
                // Store static model names only; parsed source can die after preparation.
                if (!field) throw std::invalid_argument("unmapped scalar " + std::string(name));
                column(step, field->name, field->field);
                if (field->name == row.identity) step.projects_identity = true;
            }
        }
        auto& step = plan.steps[index];
        for (int64_t i = 0; i < node.conditions.size(); ++i) {
            const auto part = node.conditions.at(i);
            using Op = decltype(part->op);
            if (i) step.sql += part->joins_or ? " OR " : " AND ";
            step.sql.append(part->opens, '(');
            step.sql += condition(row, *part.operator->());
            step.sql.append(part->closes, ')');
            step.on_success = Membership::filtered;
            if (part->op != Op::is_null && part->op != Op::is_not_null) {
                Parameter input{part->bind_index, part->bind_index < 0 ? std::string(text(part->operand)) : ""};
                if (part->op == Op::in_list || part->op == Op::not_in) input.kind = InputKind::list;
                step.inputs.push_back(input);
                if (i == 0) step.predicate_input = input;
            }
        }
        if (step.parent && node.conditions.size() > 1) step.sql = "(" + step.sql + ")";
        bool sorted_identity = false;
        for (int64_t i = 0; i < node.ordering.size(); ++i) {
            auto order = node.ordering.at(i);
            const auto* field = scalar_column(row, text(order->name));
            if (!field) throw std::invalid_argument("ORDER BY requires a mapped scalar");
            step.listing += i ? ", " : " ORDER BY ";
            step.listing += "r0." + quoted(field->name) + (order->descending ? " DESC" : " ASC");
            sorted_identity |= field->name == row.identity;
        }
        if (node.ordering.size() && !sorted_identity) step.listing += ", r0." + quoted(row.identity);
        if (step.listing.empty()) step.listing = " ORDER BY r0." + quoted(row.identity);
        auto page = [&](const auto& value, const char* keyword) {
            if (value) {
                step.listing += keyword;
                step.inputs.push_back({value->bind_index, value->bind_index < 0 ? std::string(text(value->value)) : "", InputKind::page});
            }
        };
        page(node.limit, " LIMIT ?");
        page(node.offset, " OFFSET ?");
    }

public:
    explicit Builder(std::string_view text) : source(text) {}

    template<class Tree> Plan build(const Tree& tree) {
        const auto name = text(tree.root->name);
        const auto* root = lookup(schema::entry_model, name);
        if (!root || !root->target || root->field->element_type.empty())
            throw std::invalid_argument("unknown root collection " + std::string(name));
        Step first{root, std::nullopt};
        first.occurrence = &occurrence(nullptr, root);
        first.identity_slot = column(first, first.occurrence->identity);
        plan.steps.push_back(std::move(first));
        plan.caller_inputs = tree.bind_count;
        select(0, *tree.root.operator->());
        for (auto& step : plan.steps) {
            auto predicate = std::move(step.sql);
            step.sql = "SELECT ";
            for (size_t i = 0; i < step.columns.size(); ++i) {
                if (i) step.sql += ", ";
                step.sql += (step.columns[i].from_junction ? "j0." : "r0.") + quoted(step.columns[i].name);
            }
            step.sql += " FROM " + source_table(*step.occurrence, "r0", "j0");
            if (step.parent) {
                step.sql += step.occurrence->junction.empty() ? " WHERE r0." : " WHERE j0.";
                step.sql += quoted(step.columns[*step.owner_slot].name) + " IN (";
                step.owner_placeholder = step.sql.size();
                step.sql += "?)";
            }
            if (!predicate.empty()) step.sql += (step.parent ? " AND " : " WHERE ") + predicate;
            step.sql += step.listing;
            step.listing.clear();
        }
        return std::move(plan);
    }
};
} // namespace detail

// ParsedQuery from modules/query/parser.phs. All execution state is caller-owned.
template<class Tree> Plan prepare(const Tree& tree) {
    return detail::Builder({tree.source.data(), static_cast<size_t>(tree.source.size())}).build(tree);
}
} // namespace openm3::read
