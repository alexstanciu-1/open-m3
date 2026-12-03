#pragma once
#include "row_decoder.hpp"
#include <unordered_map>

namespace openm3::read {
// Each registered owner has a selected collection, including owners with zero matches.
// Membership describes every collection in this result. A failed fetch publishes none.
template<class Collection> struct JunctionCollections {
    Membership membership;
    std::unordered_map<int64_t, Collection> by_owner;
};

template<class Collection, class Row = TextRow> class JunctionDecoder {
    using Target = decltype(std::declval<Collection&>().at(0));
    RowDecoder<Target, Row> decoder;
    size_t owner_slot;
    size_t identity_slot;
    Membership membership;

    static int64_t key(const Row& row, size_t slot) {
        if constexpr (std::is_same_v<Row, TextRow>) return detail::scalar<int64_t>(row[slot]);
        else return row.template value<scpp::int64>(slot);
    }

public:
    explicit JunctionDecoder(const Step& step) : decoder(step), owner_slot(step.owner_slot.value()),
        identity_slot(step.identity_slot), membership(step.on_success) {
        if (step.occurrence->junction.empty()) throw std::invalid_argument("expected a junction collection");
    }

    // Consume this step's rows in planner order (target primary key). All links to
    // a customer are adjacent, so identity reuse costs one handle regardless of fanout.
    template<class Cursor>
    JunctionCollections<Collection> load(std::span<const int64_t> owners, Cursor& cursor) const {
        JunctionCollections<Collection> result{membership, {}};
        result.by_owner.reserve(owners.size());
        for (auto id : owners) result.by_owner.try_emplace(id);
        std::optional<int64_t> previous;
        std::optional<Target> target;
        while (cursor.next()) {
            auto row = cursor.row();
            const auto id = key(row, identity_slot);
            if (previous != id) {
                target.emplace(decoder.decode(row));
                previous = id;
            }
            result.by_owner.at(key(row, owner_slot)).append(*target);
        }
        return result;
    }
};
} // namespace openm3::read
