// Link-time probes on calls from the runtime into MariaDB Connector/C.
#include "profile_transport.hpp"
#include <mysql.h>
#include <vector>

namespace profile {
static std::map<std::string, MYSQL_STMT*> native_inserts;
}

extern "C" {
int __real_mysql_stmt_prepare(MYSQL_STMT*, const char*, unsigned long);
int __wrap_mysql_stmt_prepare(MYSQL_STMT* s, const char* q, unsigned long n) {
    profile::Timer t("prepare");
    int result = __real_mysql_stmt_prepare(s,q,n);
    if (!result && profile::transport() == "bulk") profile::native_inserts.emplace(std::string(q,n), s);
    return result;
}
int __real_mysql_stmt_execute(MYSQL_STMT*);
int __wrap_mysql_stmt_execute(MYSQL_STMT* s) {
    profile::Timer t("execute_insert"); return __real_mysql_stmt_execute(s);
}
my_bool __real_mysql_stmt_close(MYSQL_STMT*);
my_bool __wrap_mysql_stmt_close(MYSQL_STMT* s) {
    profile::Timer t("stmt_close");
    if (profile::transport() == "bulk")
        std::erase_if(profile::native_inserts, [s](const auto& entry) { return entry.second == s; });
    return __real_mysql_stmt_close(s);
}
my_bool __real_mysql_commit(MYSQL*);
my_bool __wrap_mysql_commit(MYSQL* db) {
    profile::Timer t("commit"); return __real_mysql_commit(db);
}
int __real_mysql_query(MYSQL*, const char*);
int __wrap_mysql_query(MYSQL* db, const char* q) {
    profile::Timer t("begin"); return __real_mysql_query(db,q);
}
int __real_mysql_real_query(MYSQL*, const char*, unsigned long);
int __wrap_mysql_real_query(MYSQL* db, const char* q, unsigned long n) {
    std::string_view sql(q,n);
    const char* name = sql.starts_with("INSERT") ? "execute_insert" :
                       sql.starts_with("SELECT seq") ? "allocate" :
                       sql.starts_with("SELECT Id") ? "lock" :
                       sql.starts_with("SELECT @@") ? "transaction_status" : "other_query";
    profile::Timer t(name); return __real_mysql_real_query(db,q,n);
}
}

namespace profile {
void plain_insert(const scpp::mysqli& db, const scpp::string& sql,
                  const scpp::string& types, const scpp::dynamic& bindings) {
    auto query = literal_insert(view(sql), types, bindings);
    plain_sql_bytes += query.size();
    (void)scpp::mysqli_api::query(db, query);
    if (scpp::mysqli_api::errno_code(db)) throw std::runtime_error("Plain INSERT failed");
}

struct BulkColumn {
    std::vector<char> indicators;
    std::vector<long long> integers;
    std::vector<scpp::string> strings;
    std::vector<const char*> pointers;
    std::vector<unsigned long> lengths;
};

// The SQL lookup bridges the benchmark's single connection to its Connector/C
// handle. The production SaveStatements object owns preparation and closure.
bool bulk_execute(const scpp::string& sql, const scpp::string& types, const scpp::dynamic& values) {
    Timer timer("bind_and_execute");
    auto stmt = native_inserts.at(std::string(view(sql)));
    const auto width = mysql_stmt_param_count(stmt);
    const auto size = view(types).size();
    if (!width || !size || size % width || size != static_cast<size_t>(values.container_size()))
        throw std::runtime_error("Invalid bulk parameter count");
    unsigned rows = size / width; // invoice batches contain at most 500 rows
    std::vector<BulkColumn> columns(width);
    std::vector<MYSQL_BIND> bindings(width);
    for (size_t i = 0; i < width; ++i) {
        auto& col = columns[i];
        auto& bind = bindings[i];
        const char type = types.data()[i];
        col.indicators.resize(rows);
        bind.u.indicator = col.indicators.data();
        if (type == 'i') {
            col.integers.resize(rows);
            bind.buffer_type = MYSQL_TYPE_LONGLONG;
            bind.buffer = col.integers.data();
        } else if (type == 's') {
            col.strings.resize(rows);
            col.pointers.resize(rows);
            col.lengths.resize(rows);
            bind.buffer_type = MYSQL_TYPE_STRING;
            bind.buffer = col.pointers.data();
            bind.length = col.lengths.data();
        } else throw std::runtime_error("Unsupported bulk bind type");
        for (unsigned r = 0; r < rows; ++r) {
            const auto offset = r * width + i;
            if (types.data()[offset] != type) throw std::runtime_error("Inconsistent bulk bind types");
            auto value = values.read(static_cast<scpp::int64>(offset));
            if (value.kind() == scpp::boxed_kind::null) {
                col.indicators[r] = STMT_INDICATOR_NULL;
            } else if (type == 'i' && value.kind() == scpp::boxed_kind::integer) {
                col.integers[r] = value.get_integer();
            } else if (type == 's' && value.kind() == scpp::boxed_kind::string) {
                col.strings[r] = value.get_string();
                col.pointers[r] = col.strings[r].data();
                col.lengths[r] = col.strings[r].size();
            } else throw std::runtime_error("Unexpected bulk value");
        }
    }
    if (mysql_stmt_attr_set(stmt, STMT_ATTR_ARRAY_SIZE, &rows) || mysql_stmt_bind_param(stmt, bindings.data())
        || mysql_stmt_execute(stmt)) {
        std::fprintf(stderr, "Bulk INSERT failed: %s\n", mysql_stmt_error(stmt));
        return false;
    }
    return true;
}
}
