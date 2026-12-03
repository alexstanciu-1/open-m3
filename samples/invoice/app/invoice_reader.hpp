#pragma once
#include "../bench/native_reader/mariadb_statement.hpp"
#include <unordered_map>

// Compile with the generated invoice model definitions and query parser in scope.
namespace openm3::invoice {
namespace model = App::scpp_records_ns_Omi_ns_OpenM3_ns_InvoiceProject;
using Invoice = decltype(model::App{}.Invoices.at(0));
using Item = decltype(model::Invoice{}.Items.at(0));
using Customer = decltype(model::Invoice{}.Recipients.at(0));
using Note = decltype(model::Invoice{}.DeliveryNote);

enum class NoteState { unloaded, present, absent, filtered_out };

struct InvoiceRead {
    model::App graph;
    // Projection and completeness apply to every root in this freshly loaded graph.
    std::shared_ptr<const read::Plan> projection;

    std::optional<read::Membership> selected(const App::selected::property& field) const {
        for (const auto& step : projection->steps)
            if (step.collection->field == &field) return step.on_success;
        return std::nullopt;
    }

    NoteState delivery_note_state(size_t index) const {
        auto loaded = selected(App::selected::reflect<model::Invoice>().property_DeliveryNote);
        if (!loaded) return NoteState::unloaded;
        if (graph.Invoices.at(index)->DeliveryNote) return NoteState::present;
        return *loaded == read::Membership::complete ? NoteState::absent : NoteState::filtered_out;
    }
};

// One connection, one most-recent statement shape per step. Results own their
// graph and projection. Caller-owned transactions retain their own isolation level.
class InvoiceReader {
    MYSQL* db;
    std::shared_ptr<const read::Plan> plan;
    using Row = read::NativeRow;
    using Decoder = std::variant<read::RowDecoder<Invoice, Row>, read::RowDecoder<Item, Row>,
                                 read::RowDecoder<Customer, Row>, read::RowDecoder<Note, Row>>;
    struct PreparedStep {
        Decoder decoder;
        std::string sql;
        std::unique_ptr<read::Statement> statement;
    };
    std::vector<PreparedStep> steps;

    template<class T> static PreparedStep bind(const read::Step& step) {
        return {read::RowDecoder<T, Row>(step, true), {}, {}};
    }

    read::Statement& execute(size_t i, std::span<const int64_t> owners, std::span<const read::Argument> args) {
        const auto& step = plan->steps[i];
        auto command = read::bind_command(step, owners, args);
        auto& cached = steps[i];
        if (!cached.statement || cached.sql != command.sql) {
            cached.statement = std::make_unique<read::Statement>(db, command.sql, step);
            cached.sql = std::move(command.sql);
        }
        cached.statement->execute(command.values);
        return *cached.statement;
    }

public:
    InvoiceReader(MYSQL* connection, std::string_view query) : db(connection) {
        auto tree = App::parse_query_(scpp::string(query.data(), query.size()));
        plan = std::make_shared<read::Plan>(read::prepare(*tree.operator->()));
        const auto& fields = App::selected::reflect<model::Invoice>();
        for (const auto& step : plan->steps) {
            auto field = step.collection->field;
            if (field == &App::selected::reflect<model::App>().property_Invoices) steps.push_back(bind<Invoice>(step));
            else if (field == &fields.property_Items) steps.push_back(bind<Item>(step));
            else if (field == &fields.property_Recipients) steps.push_back(bind<Customer>(step));
            else if (field == &fields.property_DeliveryNote) steps.push_back(bind<Note>(step));
            else throw std::invalid_argument("expected an invoice selector");
        }
    }

    InvoiceRead run(std::span<const read::Argument> args = {}) {
        if (args.size() != plan->caller_inputs) throw std::invalid_argument("invoice query argument count");
        for (const auto& step : plan->steps) read::validate_arguments(step, args);
        bool own_transaction = steps.size() > 1 && (db->server_status & SERVER_STATUS_AUTOCOMMIT)
                               && !(db->server_status & SERVER_STATUS_IN_TRANS);
        if (own_transaction) {
            command("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ");
            command("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY");
        }
        try {
            auto result = read_graph(args);
            if (own_transaction) command("COMMIT");
            return result;
        } catch (...) {
            for (auto& step : steps) step.statement.reset();
            if (own_transaction) mysql_rollback(db);
            throw;
        }
    }

private:
    void command(const char* sql) {
        if (mysql_query(db, sql)) throw std::runtime_error(mysql_error(db));
    }

    InvoiceRead read_graph(std::span<const read::Argument> args) {
        InvoiceRead result{{}, plan};
        std::vector<int64_t> ids;
        std::unordered_map<int64_t, size_t> by_id;
        auto& parents = execute(0, {}, args);
        if (steps.size() > 1) {
            ids.reserve(parents.rows());
            by_id.reserve(parents.rows());
        }
        result.graph.Invoices.reserve(parents.rows());
        auto& decode = std::get<read::RowDecoder<Invoice, Row>>(steps[0].decoder);
        while (parents.next()) {
            auto invoice = decode.decode(parents.row());
            if (steps.size() > 1) {
                auto id = invoice->Id.value();
                by_id.emplace(id, ids.size());
                ids.push_back(id);
            }
            result.graph.Invoices.append(std::move(invoice));
        }
        parents.clear();
        for (size_t i = 1; i < steps.size(); ++i) {
            const auto& step = plan->steps[i];
            std::unordered_map<int64_t, Customer> customers;
            auto& decoder = steps[i].decoder;
            for (size_t start = 0; start < ids.size(); start += 500) {
                auto owners = std::span(ids).subspan(start, std::min<size_t>(500, ids.size() - start));
                auto& cursor = execute(i, owners, args);
                std::visit([&](auto& typed) {
                    using Target = decltype(typed.decode(cursor.row()));
                    while (cursor.next()) {
                        auto row = cursor.row();
                        auto owner = result.graph.Invoices.at(by_id.at(row.key(*step.owner_slot)));
                        if constexpr (std::is_same_v<Target, Item>) owner->Items.append(typed.decode(row));
                        else if constexpr (std::is_same_v<Target, Note>) owner->DeliveryNote = typed.decode(row);
                        else if constexpr (std::is_same_v<Target, Customer>) {
                            auto [found, fresh] = customers.try_emplace(row.key(step.identity_slot));
                            if (fresh) found->second = typed.decode(row);
                            owner->Recipients.append(found->second);
                        }
                    }
                }, decoder);
                cursor.clear();
            }
        }
        return result;
    }
};
}
