#pragma once
#include "plan.hpp"
#include <scpp/carriers.hpp>
#include <scpp/conversions.hpp>
#include <charconv>
#include <tuple>

namespace openm3::read {
// A MariaDB text-protocol cell borrows bytes for the lifetime of the current row.
using Cell = std::optional<std::string_view>;

// View over mysql_fetch_row / mysql_fetch_lengths buffers. No temporary array
// of cell variants is needed. A null pointer and a zero-length value differ.
class TextRow {
    std::span<const char* const> values;
    std::span<const unsigned long> lengths;
public:
    TextRow(std::span<const char* const> values, std::span<const unsigned long> lengths)
        : values(values), lengths(lengths) {
        if (values.size() != lengths.size()) throw std::invalid_argument("missing result lengths");
    }
    size_t size() const { return values.size(); }
    Cell operator[](size_t i) const {
        return values[i] ? Cell(std::string_view(values[i], lengths[i])) : std::nullopt;
    }
};

namespace detail {
// Both the coefficient and the divisor for <=15 digits are exactly
// representable in binary64. One division rounds the result. Other valid
// spellings and larger DECIMAL values use the runtime's checked conversion.
inline double decimal(std::string_view text) {
    auto digits = text;
    bool negative = digits.starts_with('-');
    if (negative) digits.remove_prefix(1);
    auto dot = digits.find('.');
    if (!digits.empty() && digits.size() - (dot != digits.npos) <= 15) {
        uint64_t coefficient = 0, divisor = 1;
        size_t i = 0;
        for (; i < digits.size(); ++i) {
            if (i == dot) continue;
            unsigned d = static_cast<unsigned>(digits[i] - '0');
            if (d > 9) break;
            coefficient = coefficient * 10 + d;
            if (i > dot) divisor *= 10;
        }
        if (i == digits.size() && digits != ".") {
            double value = static_cast<double>(coefficient) / static_cast<double>(divisor);
            return negative ? -value : value;
        }
    }
    return scpp::checked_string_to_float64(text.empty() ? scpp::string{} : scpp::string(text.data(), text.size()));
}

template<class T> T scalar(Cell cell) {
    if constexpr (std::is_same_v<T, scpp::nullable_string>) {
        return cell ? T(scalar<scpp::string>(cell)) : T{};
    } else if constexpr (std::is_same_v<T, scpp::nullable_int64>) {
        return cell ? T(scalar<scpp::int64>(cell)) : T{};
    } else if constexpr (std::is_same_v<T, scpp::nullable_float64>) {
        return cell ? T(scalar<double>(cell)) : T{};
    } else {
        if (!cell) throw std::invalid_argument("SQL NULL for required field");
        if constexpr (std::is_same_v<T, scpp::string>) {
            return cell->empty() ? T{} : T(cell->data(), cell->size());
        } else if constexpr (std::is_same_v<T, scpp::int64> || std::is_same_v<T, uint32_t>) {
            T value{};
            if (!cell->empty()) {
                auto end = cell->data() + cell->size();
                auto parsed = std::from_chars(cell->data(), end, value);
                if (parsed.ec == std::errc{} && parsed.ptr == end) return value;
            }
            throw std::invalid_argument("invalid integer result");
        } else if constexpr (std::is_same_v<T, double>) {
            return decimal(*cell);
        }
    }
}
} // namespace detail

// Bind columns once to compiled member setters. No property lookup or row map
// during decoding. The plan carries projection presence and internal identities.
template<class Owner, class Row = TextRow> class RowDecoder {
    using Model = std::remove_pointer_t<decltype(std::declval<Owner>().operator->())>;
    using Setter = void (*)(Model&, const Row&, size_t);
    struct Binding { size_t column; Setter set; };
    std::vector<Binding> bindings;
    size_t width;
    size_t identity_slot;

    template<size_t I> static Setter setter() {
        using Fields = decltype(Model::scpp_escape_data_schema());
        using Member = std::tuple_element_t<1, std::tuple_element_t<I, Fields>>;
        using T = std::remove_reference_t<decltype(std::declval<Model&>().*std::declval<Member>())>;
        if constexpr (std::is_same_v<T, scpp::string> || std::is_same_v<T, uint32_t> || std::is_same_v<T, scpp::int64> ||
                      std::is_same_v<T, double> || std::is_same_v<T, scpp::nullable_string> ||
                      std::is_same_v<T, scpp::nullable_int64> || std::is_same_v<T, scpp::nullable_float64>) {
            return [](Model& object, const Row& row, size_t slot) {
                static const auto member = std::get<1>(std::get<I>(Model::scpp_escape_data_schema()));
                if constexpr (std::is_same_v<Row, TextRow>) object.*member = detail::scalar<T>(row[slot]);
                else object.*member = row.template value<T>(slot);
            };
        }
        return nullptr;
    }

public:
    explicit RowDecoder(const Step& step, bool hydrate_identity = false)
        : width(step.columns.size()), identity_slot(step.identity_slot) {
        if (step.collection->target != &schema::model_of<Model>)
            throw std::invalid_argument("row decoder model mismatch");
        static const auto setters = []<size_t... I>(std::index_sequence<I...>) {
            return std::array<Setter, sizeof...(I)>{setter<I>()...};
        }(std::make_index_sequence<reflection<Model>::properties.size()>{});
        for (size_t i = 0; i < width; ++i) {
            auto* field = step.columns[i].destination;
            if (hydrate_identity && i == step.identity_slot) field = step.columns[i].storage->field;
            if (field) {
                auto set = setters.at(field->slot);
                if (!set) throw std::invalid_argument("unsupported scalar decoder");
                bindings.push_back({i, set});
            }
        }
    }

    Owner decode(const Row& cells) const {
        if (cells.size() != width) throw std::invalid_argument("unexpected result column count");
        auto result = Owner::make();
        auto& object = *result.operator->();
        for (const auto& binding : bindings) binding.set(object, cells, binding.column);
        if constexpr (requires { object.Id.has_value(); object.orm_persisted_id = object.Id; }) {
            if (object.Id.has_value()) object.orm_persisted_id = object.Id;
            else if constexpr (std::is_same_v<Row, TextRow>)
                object.orm_persisted_id = scpp::nullable_int64{detail::scalar<int64_t>(cells[identity_slot])};
            else object.orm_persisted_id = scpp::nullable_int64{cells.template value<scpp::int64>(identity_slot)};
        }
        return result;
    }
};
} // namespace openm3::read
