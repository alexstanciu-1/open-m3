#include <sapi/embed/php_embed.h>
#include <Zend/zend_exceptions.h>

#include <cstdio>
#include <fstream>
#include <iterator>
#include <string>

// Fixed adapter code. Model bytes and paths are passed separately as PHP values.
static constexpr char parser_adapter[] = R"PHP(
static function (string $boot, string $path, string $bytes, int $offset): array {
    require_once $boot;
    static $frontend;
    $frontend ??= new \scpp\compiler\Source_Frontend();
    $source = new \scpp\compiler\source_file($path, $bytes, \scpp\compiler\flavor::js);
    $fn = $frontend->js_function_fragment($source, $offset);
    return [
        array_map(static fn($p) => $p->short_name, $fn->parameters),
        $fn->body->byte_start(), $fn->body->byte_end(), $fn->byte_end()
    ];
}
)PHP";

static int parse_invoice(const char *boot, const char *path, const std::string &bytes,
                         std::size_t offset)
{
    zval callback, args[4], result;
    if (zend_eval_string(parser_adapter, &callback, "OpenM3 parser adapter") != SUCCESS)
        return 1;
    ZVAL_STRING(&args[0], boot);
    ZVAL_STRING(&args[1], path);
    ZVAL_STRINGL(&args[2], bytes.data(), bytes.size());
    ZVAL_LONG(&args[3], static_cast<zend_long>(offset));
    ZVAL_UNDEF(&result);
    const auto status = call_user_function(nullptr, nullptr, &callback, &result, 4, args);
    for (auto &arg : args) zval_ptr_dtor(&arg);
    zval_ptr_dtor(&callback);

    if (EG(exception)) {
        zend_exception_error(EG(exception), E_WARNING);
        return 1;
    }
    if (status != SUCCESS || Z_TYPE(result) != IS_ARRAY) return 1;

    HashTable *fields = Z_ARRVAL(result);
    HashTable *params = Z_ARRVAL_P(zend_hash_index_find(fields, 0));
    std::printf("params:");
    zval *param;
    ZEND_HASH_FOREACH_VAL(params, param) {
        std::printf(" %s", Z_STRVAL_P(param));
    } ZEND_HASH_FOREACH_END();
    const auto start = Z_LVAL_P(zend_hash_index_find(fields, 1));
    const auto end = Z_LVAL_P(zend_hash_index_find(fields, 2));
    const auto resume = Z_LVAL_P(zend_hash_index_find(fields, 3));
    std::printf("\nbody: [" ZEND_LONG_FMT ", " ZEND_LONG_FMT ")\nresume: " ZEND_LONG_FMT "\n",
                start, end, resume);
    zval_ptr_dtor(&result);
    return 0;
}

int main(int argc, char **argv)
{
    if (argc != 3) {
        std::fprintf(stderr, "Usage: %s /path/to/compiler/boot.php invoice.model\n", argv[0]);
        return 2;
    }
    std::ifstream model(argv[2], std::ios::binary);
    if (!model) {
        std::perror(argv[2]);
        return 1;
    }
    const std::string bytes{std::istreambuf_iterator<char>(model), {}};
    // Stand-in for the .model reader at the invoice sample's readonly_if rule.
    const std::string marker = "readonly_if: ";
    const auto field = bytes.find(marker + "fn(");
    if (field == std::string::npos) {
        std::fprintf(stderr, "Expected readonly_if: fn( in %s\n", argv[2]);
        return 1;
    }

    if (php_embed_init(argc, argv) != SUCCESS) return 1;
    volatile int status = 1;
    zend_first_try {
        status = parse_invoice(argv[1], argv[2], bytes, field + marker.size());
    } zend_catch {
        status = 1;
    } zend_end_try();
    php_embed_shutdown();
    return status;
}
