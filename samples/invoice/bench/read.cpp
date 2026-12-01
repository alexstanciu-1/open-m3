// Invoice benchmark driver. Uses the real parser, planner, generated owners and decoders.
#include "application.hpp"
#include "junction_decoder.hpp"
#include <cassert>
#include <mariadb/mysql.h>
#include <chrono>
#include <iostream>
#include <memory>
#include <unordered_map>

namespace read = openm3::read;
namespace model = App::scpp_records_ns_Omi_ns_OpenM3_ns_InvoiceProject;
using Invoice = decltype(model::App{}.Invoices.at(0));
using Item = decltype(model::Invoice{}.Items.at(0));
using Clock = std::chrono::steady_clock;
constexpr char query[] = "Invoices.{Number,IssueDate,Items.{Description,Quantity} WHERE Id<=?}";

enum Stage { parse, prepare, decoder_setup, server_prepare, bind, root_query, child_query,
             fetch, decode, attach, release, total, stages };
using Times = std::array<int64_t, stages>;

// The control run compiles out every intermediate clock read.
template<bool Measure, class Fn>
decltype(auto) timed(Times& times, Stage stage, Fn&& fn) {
    if constexpr (Measure) {
        struct Timer {
            int64_t& elapsed;
            Clock::time_point start = Clock::now();
            ~Timer() { elapsed += std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-start).count(); }
        } timer{times[stage]};
        return fn();
    } else {
        return fn();
    }
}

// The prepared protocol converts numeric columns into the corresponding
// native model types. Customer-facing strings and dates stay length-delimited.
struct NativeRow : read::TextRow {
    const std::vector<int64_t>& integers;
    const std::vector<double>& decimals;
    const std::vector<my_bool>& nulls;

    int64_t key(size_t i) const {
        if (nulls[i]) throw std::runtime_error("null identity");
        return integers[i];
    }
    template<class T> T value(size_t i) const {
        if constexpr (std::is_same_v<T, scpp::nullable_float64>)
            return nulls[i] ? T{} : T(decimals[i]);
        else if constexpr (std::is_same_v<T, double>) {
            if (nulls[i]) throw std::runtime_error("SQL NULL for required decimal");
            return decimals[i];
        } else if constexpr (std::is_same_v<T, scpp::nullable_int64>)
            return nulls[i] ? T{} : T(integers[i]);
        else if constexpr (std::is_same_v<T, scpp::int64>) return key(i);
        else return read::detail::scalar<T>((*this)[i]);
    }
};

struct Statement {
    using Row = NativeRow;
    std::unique_ptr<MYSQL_STMT, decltype(&mysql_stmt_close)> handle;
    // The fixture uses bounded VARCHARs. Fail on truncation instead of timing a partial result.
    std::vector<std::array<char, 256>> buffers;
    std::vector<unsigned long> lengths;
    std::vector<int64_t> integers;
    std::vector<double> decimals;
    std::vector<my_bool> nulls;
    std::vector<const char*> pointers;
    std::vector<MYSQL_BIND> outputs, inputs;

    Statement(MYSQL* db, const std::string& sql, const read::Step& step)
        : handle(mysql_stmt_init(db), mysql_stmt_close), buffers(step.columns.size()),
          lengths(buffers.size()), integers(buffers.size()), decimals(buffers.size()),
          nulls(buffers.size()), pointers(buffers.size()), outputs(buffers.size()) {
        auto width = buffers.size();
        if (!handle) throw std::bad_alloc();
        check(mysql_stmt_prepare(handle.get(), sql.data(), sql.size()));
        if (mysql_stmt_field_count(handle.get()) != width) throw std::runtime_error("result width mismatch");
        inputs.resize(mysql_stmt_param_count(handle.get()));
        for (size_t i = 0; i < width; ++i) {
            outputs[i].buffer_type = MYSQL_TYPE_STRING;
            outputs[i].buffer = buffers[i].data();
            outputs[i].buffer_length = buffers[i].size();
            auto sql_type = step.columns[i].storage->sql_type;
            if (sql_type == "INT") {
                outputs[i].buffer_type = MYSQL_TYPE_LONGLONG;
                outputs[i].buffer = &integers[i];
                outputs[i].buffer_length = sizeof(integers[i]);
            } else if (sql_type.starts_with("DECIMAL(")) {
                outputs[i].buffer_type = MYSQL_TYPE_DOUBLE;
                outputs[i].buffer = &decimals[i];
                outputs[i].buffer_length = sizeof(decimals[i]);
            }
            outputs[i].length = &lengths[i];
            outputs[i].is_null = &nulls[i];
        }
        check(mysql_stmt_bind_result(handle.get(), outputs.data()));
    }
    void check(int status) const {
        if (status) throw std::runtime_error(mysql_stmt_error(handle.get()));
    }
    void bind_ids(std::span<const int64_t> ids) {
        if (ids.size() != inputs.size()) throw std::runtime_error("parameter count mismatch");
        for (size_t i = 0; i < ids.size(); ++i) {
            inputs[i].buffer_type = MYSQL_TYPE_LONGLONG;
            inputs[i].buffer = const_cast<int64_t*>(&ids[i]); // Connector/C input buffers are read-only.
        }
        check(mysql_stmt_bind_param(handle.get(), inputs.data()));
    }
    void execute() {
        check(mysql_stmt_execute(handle.get()));
        check(mysql_stmt_store_result(handle.get()));
    }
    bool next() {
        int status = mysql_stmt_fetch(handle.get());
        if (status == MYSQL_NO_DATA) return false;
        check(status);
        for (size_t i = 0; i < pointers.size(); ++i)
            pointers[i] = nulls[i] ? nullptr : buffers[i].data();
        return true;
    }
    NativeRow row() const { return {{pointers, lengths}, integers, decimals, nulls}; }
    size_t rows() const { return mysql_stmt_num_rows(handle.get()); }
    void clear() { check(mysql_stmt_free_result(handle.get())); }
};

struct Direct {
    using Row = read::TextRow;
    MYSQL* db;
    std::string pattern, sql;
    size_t width;
    std::unique_ptr<MYSQL_RES, decltype(&mysql_free_result)> result{nullptr, mysql_free_result};
    MYSQL_ROW current{};
    const unsigned long* lengths{};

    Direct(MYSQL* db, const std::string& pattern, const read::Step& step)
        : db(db), pattern(pattern), width(step.columns.size()) {
        // Fixed benchmark schema: every '?' in these statements is an integer parameter.
    }
    void bind_ids(std::span<const int64_t> ids) {
        sql.clear();
        size_t pos = 0;
        char buffer[32];
        for (auto id : ids) {
            const auto marker = pattern.find('?', pos);
            if (marker == pattern.npos) throw std::runtime_error("unexpected parameter");
            sql.append(pattern, pos, marker - pos);
            auto end = std::to_chars(buffer, buffer + sizeof(buffer), id).ptr;
            sql.append(buffer, end);
            pos = marker + 1;
        }
        if (pattern.find('?', pos) != pattern.npos) throw std::runtime_error("missing parameter");
        sql.append(pattern, pos);
    }
    void execute() {
        if (mysql_real_query(db, sql.data(), sql.size())) throw std::runtime_error(mysql_error(db));
        result.reset(mysql_store_result(db));
        if (!result || mysql_num_fields(result.get()) != width) throw std::runtime_error("invalid direct result");
    }
    bool next() {
        current = mysql_fetch_row(result.get());
        if (current) lengths = mysql_fetch_lengths(result.get());
        return current != nullptr;
    }
    Row row() const { return {{current, width}, {lengths, width}}; }
    size_t rows() const { return mysql_num_rows(result.get()); }
    void clear() { result.reset(); }
};

template<class Driver> struct Prepared {
    std::optional<read::Plan> plan;
    std::optional<read::RowDecoder<Invoice, typename Driver::Row>> invoices;
    std::optional<read::RowDecoder<Item, typename Driver::Row>> items;
    std::optional<Driver> parents, children;
};

int64_t identity(const read::TextRow& row, size_t slot) { return read::detail::scalar<scpp::int64>(row[slot]); }
int64_t identity(const NativeRow& row, size_t slot) { return row.key(slot); }

template<bool Measure, class Driver>
Times run(MYSQL* db, int64_t count, int stride, Prepared<Driver>* cache, bool verify) {
    Times times{};
    auto start = Clock::now();
    Clock::time_point release_start;
    {
        Prepared<Driver> local;
        constexpr Stage setup = std::is_same_v<Driver, Direct> ? bind : server_prepare;
        auto& state = cache ? *cache : local;
        if (!state.plan) {
            auto tree = timed<Measure>(times, parse, [] { return App::parse_query_(scpp::string(query)); });
            timed<Measure>(times, prepare, [&] { state.plan.emplace(read::prepare(*tree.operator->())); });
            timed<Measure>(times, decoder_setup, [&] {
                state.invoices.emplace(state.plan->steps.at(0));
                state.items.emplace(state.plan->steps.at(1));
            });
        }
        const auto& parent = state.plan->steps[0];
        const auto& child = state.plan->steps[1];
        if (!state.parents) timed<Measure>(times, setup, [&] {
            state.parents.emplace(db, parent.sql, parent);
        });
        auto& parents = *state.parents;
        int64_t limit = count * stride;
        timed<Measure>(times, bind, [&] { parents.bind_ids({&limit,1}); });
        timed<Measure>(times, root_query, [&] { parents.execute(); });
        std::vector<int64_t> ids;
        std::unordered_map<int64_t, size_t> by_id;
        model::App graph;
        const auto n = parents.rows();
        graph.Invoices.reserve(n);
        ids.reserve(n);
        by_id.reserve(n);
        while (timed<Measure>(times, fetch, [&] { return parents.next(); })) {
            auto row = parents.row();
            auto invoice = timed<Measure>(times, decode, [&] { return state.invoices->decode(row); });
            timed<Measure>(times, attach, [&] {
                auto id = identity(row, parent.identity_slot);
                by_id.emplace(id, ids.size());
                ids.push_back(id);
                graph.Invoices.append(std::move(invoice));
            });
        }
        timed<Measure>(times, release, [&] { parents.clear(); });
        if (ids.size() != static_cast<size_t>(count)) throw std::runtime_error("missing invoices");
        auto owners = timed<Measure>(times, bind, [&] { return read::OwnerBatch(ids); });
        if (!state.children) {
            auto sql = timed<Measure>(times, bind, [&] { return *child.batch_sql(owners); });
            timed<Measure>(times, setup, [&] { state.children.emplace(db, sql, child); });
        }
        auto& children = *state.children;
        timed<Measure>(times, bind, [&] { children.bind_ids(owners.parameters()); });
        timed<Measure>(times, child_query, [&] { children.execute(); });
        while (timed<Measure>(times, fetch, [&] { return children.next(); })) {
            auto row = children.row();
            auto item = timed<Measure>(times, decode, [&] { return state.items->decode(row); });
            timed<Measure>(times, attach, [&] {
                auto owner = identity(row, *child.owner_slot);
                graph.Invoices.at(by_id.at(owner))->Items.append(std::move(item));
            });
        }
        timed<Measure>(times, release, [&] { children.clear(); });
        if (verify) {
            for (int64_t i = 0; i < count; ++i) {
                auto invoice = graph.Invoices.at(i);
                auto expected_items = (i + 1) % 5 == 0 ? 0 : 5;
                if (invoice->Items.size() != expected_items ||
                    invoice->IssueDate.has_value() != ((i + 1) % 2 == 0) ||
                    invoice->Number != scpp::string(("INV-" + std::to_string(i + 1)).c_str()))
                    throw std::runtime_error("incorrect invoice");
                for (int j = 0; j < expected_items; ++j) {
                    auto item = invoice->Items.at(j);
                    if (item->Quantity.value() != j + 1.25 ||
                        item->Description != scpp::string(("Invoice item description " + std::to_string(i+1) + "/" + std::to_string(j+1)).c_str()))
                        throw std::runtime_error("incorrect item");
                }
            }
        }
        if constexpr (Measure) release_start = Clock::now();
    }
    const auto end = Clock::now();
    if constexpr (Measure)
        times[release] += std::chrono::duration_cast<std::chrono::nanoseconds>(end-release_start).count();
    times[total] = std::chrono::duration_cast<std::chrono::nanoseconds>(end-start).count();
    return times;
}

// Independent diagnostic pass. Server durations overlap client query wall time.
template<class Driver> void profile_server(MYSQL* db, int n, int stride, Prepared<Driver>& cached) {
    auto command = [&](const char* sql) {
        if (mysql_query(db, sql)) throw std::runtime_error(mysql_error(db));
    };
    auto history = [&] {
        command("SHOW PROFILES");
        return std::unique_ptr<MYSQL_RES, decltype(&mysql_free_result)>(mysql_store_result(db), mysql_free_result);
    };
    command("SET profiling_history_size=100, profiling=1");
    unsigned long cutoff = 0;
    {
        auto result = history();
        while (auto row = mysql_fetch_row(result.get())) cutoff = std::stoul(row[0]);
    }
    for (int i = 0; i < 12; ++i) run<false>(db, n, stride, &cached, false);
    auto result = history();
    std::array<double, 2> seconds{};
    std::array<int, 2> counts{};
    while (auto row = mysql_fetch_row(result.get())) {
        if (std::stoul(row[0]) <= cutoff) continue;
        std::string_view statement(row[2]);
        size_t stage;
        if (statement.find("FROM `Invoices`") != statement.npos) stage = 0;
        else if (statement.find("FROM `InvoiceItems`") != statement.npos) stage = 1;
        else continue;
        seconds[stage] += std::stod(row[1]);
        ++counts[stage];
    }
    command("SET profiling=0");
    std::cout << "server," << n << ',' << (std::is_same_v<Driver, Direct> ? "direct" : "prepared");
    for (size_t i = 0; i < counts.size(); ++i)
        std::cout << ',' << (counts[i] == 12 ? seconds[i] * 1e6 / counts[i] : -1);
    std::cout << '\n';
}

// Fixed-shape benchmark and end-to-end regression. Register every root before
// consuming the child result so an empty selected collection carries load state.
template<class Driver>
void recipient_graph(MYSQL* db, int count) {
    using Row = typename Driver::Row;
    using Collection = decltype(model::Invoice{}.Recipients);
    auto tree = App::parse_query_(scpp::string("Invoices.{Id,Recipients.{Id,Name} WHERE Id<=?}"));
    auto plan = read::prepare(*tree.operator->());
    const auto& parent = plan.steps.at(0);
    const auto& child = plan.steps.at(1);
    read::RowDecoder<Invoice, Row> invoices(parent);
    read::JunctionDecoder<Collection, Row> recipients(child);
    Driver parents(db, parent.sql, parent);
    std::optional<Driver> links;
    const int64_t limit = count;
    std::vector<double> elapsed, query_times;
    for (int trial = -3; trial < 31; ++trial) {
        double db_us = 0;
        auto execute = [&](Driver& driver, std::span<const int64_t> inputs) {
            driver.bind_ids(inputs);
            const auto start = Clock::now();
            driver.execute();
            db_us += std::chrono::duration<double, std::micro>(Clock::now() - start).count();
        };
        const auto start = Clock::now();
        execute(parents, {&limit, 1});
        model::App graph;
        std::vector<int64_t> ids;
        ids.reserve(parents.rows());
        graph.Invoices.reserve(parents.rows());
        while (parents.next()) {
            auto invoice = invoices.decode(parents.row());
            ids.push_back(invoice->Id.value());
            graph.Invoices.append(std::move(invoice));
        }
        parents.clear();
        read::OwnerBatch batch(ids);
        if (!links) links.emplace(db, child.batch_sql(batch).value(), child);
        execute(*links, batch.parameters());
        auto collections = recipients.load(ids, *links);
        links->clear();
        for (size_t i = 0; i < ids.size(); ++i)
            graph.Invoices.at(i)->Recipients = std::move(collections.by_owner.at(ids[i]));
        auto total_us = std::chrono::duration<double, std::micro>(Clock::now() - start).count();
        if (trial >= 0) {
            elapsed.push_back(total_us);
            query_times.push_back(db_us);
        }
        assert(ids.size() == static_cast<size_t>(count));
        assert(collections.membership == read::Membership::complete && collections.by_owner.size() == ids.size());
        if (count == 3) {
            auto a = graph.Invoices.at(0), b = graph.Invoices.at(1);
            assert(a->Recipients.size() == 1 && b->Recipients.size() == 1);
            assert(graph.Invoices.at(2)->Recipients.size() == 0 && collections.by_owner.contains(3));
            auto c = a->Recipients.at(0);
            assert(c.operator->() == b->Recipients.at(0).operator->());
            assert(c->Name == scpp::string("Shared") && c->Id.value() == 7);
        } else {
            for (size_t i = 0; i < ids.size(); ++i)
                assert(graph.Invoices.at(i)->Recipients.size() == (ids[i] % 5 ? 4 : 0));
        }
    }
    if (count == 3) {
        auto filtered_tree = App::parse_query_(scpp::string("Invoices.{Recipients.{Name WHERE Id>?} WHERE Recipients.Id=?}"));
        auto filtered = read::prepare(*filtered_tree.operator->());
        Driver qualifying(db, filtered.steps[0].sql, filtered.steps[0]);
        const int64_t customer = 7;
        qualifying.bind_ids({&customer, 1});
        qualifying.execute();
        std::vector<int64_t> matching;
        while (qualifying.next()) matching.push_back(identity(qualifying.row(), filtered.steps[0].identity_slot));
        assert((matching == std::vector<int64_t>{1, 2}));
        qualifying.clear();
        const auto& subset = filtered.steps[1];
        Driver cursor(db, subset.batch_sql(matching.size()).value(), subset);
        const int64_t binds[]{matching[0], matching[1], customer};
        cursor.bind_ids(binds);
        cursor.execute();
        read::JunctionDecoder<Collection, Row> subset_decoder(subset);
        auto empty = subset_decoder.load(matching, cursor);
        assert(empty.membership == read::Membership::filtered && empty.by_owner.size() == 2);
        assert(empty.by_owner.at(1).size() == 0 && empty.by_owner.at(2).size() == 0);
        cursor.clear();
    }
    std::sort(elapsed.begin(), elapsed.end());
    std::sort(query_times.begin(), query_times.end());
    std::cout << (std::is_same_v<Driver, Direct> ? "direct" : "prepared") << ", invoices=" << count
              << ", full read p50 us=" << elapsed[15] << ", execute+buffer p50 us=" << query_times[15] << '\n';
}

int main(int argc, char** argv) {
    bool recipients = argc == 4 && std::string_view(argv[3]) == "--recipients";
    if (!recipients && argc != 3) return 2;
    std::unique_ptr<MYSQL, decltype(&mysql_close)> db(mysql_init(nullptr), mysql_close);
    if (!db || !mysql_real_connect(db.get(), nullptr, "root", "", recipients ? "sample" : "read_profile", 0, argv[1], 0))
        throw std::runtime_error(db ? mysql_error(db.get()) : "mysql_init");
    if (mysql_query(db.get(), "SET SESSION query_cache_type=OFF")) throw std::runtime_error(mysql_error(db.get()));
    int stride = std::stoi(argv[2]);
    if (recipients) {
        recipient_graph<Statement>(db.get(), stride);
        recipient_graph<Direct>(db.get(), stride);
        return 0;
    }
    for (int n : {1, 100, 1000}) {
        Prepared<Statement> cached;
        Prepared<Direct> direct;
        for (int sample = -5; sample < 51; ++sample) {
            for (int mode = 0; mode < 8; ++mode) {
                int variant = (mode + sample + 8) % 8;
                auto measure = [&](auto& cache) {
                    auto* state = variant % 2 ? &cache : nullptr;
                    return variant < 4 ? run<true>(db.get(), n, stride, state, sample == -5)
                                       : run<false>(db.get(), n, stride, state, sample == -5);
                };
                auto times = (variant % 4 < 2) ? measure(cached) : measure(direct);
                if (sample >= 0) {
                    std::cout << n << ',' << variant;
                    for (auto ns : times) std::cout << ',' << ns;
                    std::cout << '\n';
                }
            }
        }
        profile_server(db.get(), n, stride, cached);
        profile_server(db.get(), n, stride, direct);
    }
}
