#pragma once
#include "row_decoder.hpp"
#include <mariadb/mysql.h>
#include <memory>
#include "arguments.hpp"

namespace openm3::read {
// The prepared protocol converts numeric columns into the corresponding
// native model types. Customer-facing strings and dates stay length-delimited.
struct NativeRow : TextRow {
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
        else if constexpr (std::is_same_v<T, uint32_t>) {
            auto value = key(i);
            if (!std::in_range<uint32_t>(value)) throw std::out_of_range("invalid uint32 result");
            return static_cast<uint32_t>(value);
        }
        else return detail::scalar<T>((*this)[i]);
    }
};

struct Statement {
    using Row = NativeRow;
    std::unique_ptr<MYSQL_STMT, decltype(&mysql_stmt_close)> handle;
    // Re-fetch long text cells by their reported byte length.
    std::vector<std::array<char, 256>> buffers;
    std::vector<std::string> long_text;
    std::vector<unsigned long> lengths;
    std::vector<int64_t> integers;
    std::vector<double> decimals;
    std::vector<my_bool> nulls;
    std::vector<const char*> pointers;
    std::vector<MYSQL_BIND> outputs, inputs;

    Statement(MYSQL* db, const std::string& sql, const Step& step)
        : handle(mysql_stmt_init(db), mysql_stmt_close), buffers(step.columns.size()),
          long_text(buffers.size()), lengths(buffers.size()), integers(buffers.size()), decimals(buffers.size()),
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
            if (sql_type == "INT" || sql_type == "INT UNSIGNED") {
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
    void execute(std::span<const Scalar> values) {
        if (values.size() != inputs.size()) throw std::invalid_argument("statement argument count");
        for (size_t i = 0; i < values.size(); ++i) {
            auto& bind = inputs[i];
            bind = {};
            std::visit([&](const auto& value) {
                using T = std::decay_t<decltype(value)>;
                if constexpr (std::is_same_v<T, std::nullptr_t>) bind.buffer_type = MYSQL_TYPE_NULL;
                else if constexpr (std::is_same_v<T, std::string>) {
                    bind.buffer_type = MYSQL_TYPE_STRING;
                    bind.buffer = const_cast<char*>(value.data());
                    bind.buffer_length = value.size();
                } else {
                    bind.buffer_type = std::is_same_v<T, int64_t> ? MYSQL_TYPE_LONGLONG : MYSQL_TYPE_DOUBLE;
                    bind.buffer = const_cast<T*>(&value);
                    bind.buffer_length = sizeof(value);
                }
            }, values[i]);
        }
        if (!inputs.empty()) check(mysql_stmt_bind_param(handle.get(), inputs.data()));
        execute();
    }
    void execute() {
        check(mysql_stmt_execute(handle.get()));
        check(mysql_stmt_store_result(handle.get()));
    }
    bool next() {
        int status = mysql_stmt_fetch(handle.get());
        if (status == MYSQL_NO_DATA) return false;
        if (status != MYSQL_DATA_TRUNCATED) check(status);
        for (size_t i = 0; i < pointers.size(); ++i) {
            pointers[i] = nulls[i] ? nullptr : buffers[i].data();
            if (!nulls[i] && outputs[i].buffer_type == MYSQL_TYPE_STRING && lengths[i] > buffers[i].size()) {
                auto& text = long_text[i];
                text.resize(lengths[i]);
                auto output = outputs[i];
                output.buffer = text.data();
                output.buffer_length = text.size();
                check(mysql_stmt_fetch_column(handle.get(), &output, i, 0));
                pointers[i] = text.data();
            }
        }
        return true;
    }
    NativeRow row() const { return {{pointers, lengths}, integers, decimals, nulls}; }
    size_t rows() const { return mysql_stmt_num_rows(handle.get()); }
    void clear() { check(mysql_stmt_free_result(handle.get())); }
};

} // namespace openm3::read
