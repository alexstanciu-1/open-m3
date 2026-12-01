#include <sapi/embed/php_embed.h>
#include <scpp/exception.hpp>

#include <fstream>
#include <functional>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <string>

// Native signature emitted for read_model in model.phs.
namespace App {
scpp::string read_model_source_(scpp::string, std::function<scpp::int64(scpp::int64, scpp::string&)>,
                         scpp::int64&, scpp::string&, scpp::bool_t, scpp::string&);
scpp::string storage_records_(scpp::string, scpp::string, scpp::string);
scpp::string generate_model_(scpp::string, scpp::string, scpp::string, scpp::string, scpp::bool_t);
}

struct PhpValue {
    zval value;
    PhpValue() { ZVAL_UNDEF(&value); }
    ~PhpValue() { zval_ptr_dtor(&value); }
    PhpValue(const PhpValue&) = delete;
    PhpValue& operator=(const PhpValue&) = delete;
};

static void call(zval *function, PhpValue &result, uint32_t count, zval *args)
{
    auto status = call_user_function(nullptr, nullptr, function, &result.value, count, args);
    if (status != SUCCESS) throw std::runtime_error("Unable to call embedded PHP parser");
    if (Z_TYPE(result.value) == IS_STRING) {
        throw std::runtime_error(std::string(Z_STRVAL(result.value), Z_STRLEN(result.value)));
    }
}

static void read_file(const char *boot, const char *path, bool generate, bool php)
{
    std::ifstream file(path, std::ios::binary);
    if (!file) throw std::runtime_error(std::string("Unable to open ") + path);
    const std::string bytes{std::istreambuf_iterator<char>(file), {}};
    PhpValue factory, callback;
    ZVAL_STRING(&factory.value, "openm3_open_model");
    {
        PhpValue compiler, filename, content;
        ZVAL_STRING(&compiler.value, boot);
        ZVAL_STRING(&filename.value, path);
        ZVAL_STRINGL(&content.value, bytes.data(), bytes.size());
        zval args[] = {compiler.value, filename.value, content.value};
        call(&factory.value, callback, 3, args);
    }

    auto fragment = [&](scpp::int64 start, scpp::string &descriptor) -> scpp::int64 {
        zval offset;
        ZVAL_LONG(&offset, start);
        PhpValue result;
        call(&callback.value, result, 1, &offset);
        auto *fields = Z_ARRVAL(result.value);
        auto *json = zend_hash_index_find(fields, 1);
        descriptor = scpp::string(Z_STRVAL_P(json), Z_STRLEN_P(json));
        return Z_LVAL_P(zend_hash_index_find(fields, 0));
    };
    scpp::int64 offset = 0;
    scpp::string error;
    scpp::string source(bytes.data(), bytes.size());
    scpp::string metadata;
    auto model = App::read_model_source_(source, fragment, offset, error, generate, metadata);
    if (!error.empty()) {
        throw std::runtime_error(std::string(path) + " at byte " + std::to_string(offset) +
                                 ": " + std::string(error.data(), error.size()));
    }
    if (generate) {
        try {
            model = App::generate_model_(model, source, metadata, scpp::string(path), php);
        } catch (const scpp::exception &exception) {
            const auto message = exception.get_message();
            throw std::runtime_error(std::string(path) + ": " + std::string(message.data(), message.size()));
        }
    }
    std::cout.write(model.data(), model.size()) << '\n';
}

static int run(int argc, char **argv)
{
    zend_file_handle adapter;
    zend_stream_init_filename(&adapter, OPENM3_FRAGMENT_ADAPTER);
    const bool loaded = php_execute_script(&adapter);
    zend_destroy_file_handle(&adapter);
    if (!loaded) return 1;
    try {
        const bool php = std::string(argv[2]) != "--generate-js";
        const bool generate = !php || std::string(argv[2]) == "--generate";
        if (generate && argc < 4) return 2;
        for (int i = generate ? 3 : 2; i < argc; ++i) read_file(argv[1], argv[i], generate, php);
        return 0;
    } catch (const std::exception &error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}

int main(int argc, char **argv)
{
    if (argc < 3) {
        std::cerr << "Usage: model-reader /path/to/compiler/boot.php [--generate|--generate-js] FILE.model [FILE.model ...]\n";
        return 2;
    }
    if (argc == 5 && std::string(argv[1]) == "--storage") {
        try {
            auto rows = App::storage_records_(scpp::string(argv[2]), scpp::string(argv[3]), scpp::string(argv[4]));
            std::cout.write(rows.data(), rows.size());
            return 0;
        } catch (const scpp::exception& error) {
            auto message = error.get_message();
            std::cerr.write(message.data(), message.size()) << '\n';
            return 1;
        }
    }
    if (php_embed_init(argc, argv) != SUCCESS) return 1;
    volatile int status = 1;
    zend_first_try { status = run(argc, argv); } zend_catch { status = 1; } zend_end_try();
    php_embed_shutdown();
    return status;
}
