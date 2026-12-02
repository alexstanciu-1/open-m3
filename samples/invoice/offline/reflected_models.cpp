// Build-time adapter from the compiler's native reflection API to the PHP-flavor ORM.
#include "reflection.hpp"
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

namespace selected = App::selected;
namespace attrs = App::scpp_records_ns_OpenM3_ns_Reflection;
namespace invoice = App::scpp_records_ns_Omi_ns_OpenM3_ns_InvoiceProject;

static std::string literal(std::string_view text) {
    std::string value = "'";
    for (char c : text) {
        if (c == '\'' || c == '\\') value += '\\';
        value += c;
    }
    return value + "'";
}

template<class T>
static const auto* attr(selected::attribute_set set) {
    return set.get<selected::attribute<T>>();
}

static void overrides(std::string_view paths, bool required) {
    while (!paths.empty()) {
        auto end = paths.find(' ');
        std::cout << "    $model->required_overrides[" << literal(paths.substr(0, end))
                  << "] = " << required << ";\n";
        if (end == paths.npos) break;
        paths.remove_prefix(end + 1);
    }
}

template<class T>
static void emit(std::string_view name) {
    constexpr auto model = selected::reflect<T>();
    auto table = attr<attrs::Table>(model.attributes);
    std::cout << "    $fields = [];\n";
    for (const auto* p : model.properties) {
        auto f = attr<attrs::Field>(p->attributes);
        if (!f && table && p->name == "Id") continue; // ORM schema supplies the implicit primary key.
        if (!f) throw std::runtime_error("Missing field metadata on " + std::string(p->model) + "." + std::string(p->name));
        auto many = attr<attrs::HasMany>(p->attributes);
        auto junction = attr<attrs::ManyToMany>(p->attributes);
        auto shared = attr<attrs::OneToOne>(p->attributes);
        std::cout << "    $field = new ModelProperty(" << literal(f->model_type) << ", "
                  << !p->element_type.empty() << ", " << literal(many ? many->owner_column : "") << ", "
                  << f->required << ", " << f->not_null << ", " << f->indexed << ");\n"
                  << "    $field->weak_ref = " << f->weak_ref << ";\n"
                  << "    $field->sub = " << f->sub << ";\n";
        if (auto ref = attr<attrs::Reference>(p->attributes)) std::cout << "    $field->reference_column = " << literal(ref->column) << ";\n";
        if (junction) std::cout << "    $field->junction = " << literal(junction->junction) << ";\n";
        if (shared) std::cout << "    $field->shared_key = " << literal(shared->shared_key) << ";\n";
        std::cout << "    $fields[" << literal(p->name) << "] = $field;\n";
    }
    std::cout << "    $model = new ModelDefinition(" << literal(name) << ", "
              << literal(table ? table->name : "") << ", " << literal(table ? table->id_sequence : "")
              << ", $fields);\n    $model->model_namespace = $ns;\n";
    if (auto paths = attr<attrs::RequiredPaths>(model.attributes)) {
        overrides(paths->required, true);
        overrides(paths->optional, false);
    }
    std::cout << "    $types[" << literal(name) << "] = $model;\n";
}

static bool numeric_type(std::string_view type) {
    return type == "float" || type == "integer" || type == "int";
}

static std::string source_text(const selected::property& p) {
    auto type = attr<attrs::Field>(p.attributes)->model_type;
    std::string value = "$source->" + std::string(p.name);
    if (numeric_type(type)) {
        if (!p.nullable) return "(string)" + value;
        return std::string(type == "float" ? "invoice_decimal_text(" : "invoice_integer_text(") + value + ")";
    }
    if (type == "string" || type == "date") return value;
    throw std::runtime_error("Unsupported write projection for " + std::string(p.model) + "." + std::string(p.name));
}

// Only scalar values are copied. The writer supplies identities and traverses
// the three relation shapes separately so each level can share a SQL batch.
template<class T>
static void write_projection(std::string_view name, std::string_view owner = {}) {
    constexpr auto model = selected::reflect<T>();
    std::vector<const selected::property*> scalars;
    for (auto p : model.properties) {
        if (p->name == "Id" || p->name == owner || !p->element_type.empty() ||
            attr<attrs::OneToOne>(p->attributes) || attr<attrs::Reference>(p->attributes)) continue;
        scalars.push_back(p);
    }
    std::cout << "class " << name << "ResolvedScalars {\n";
    for (auto p : scalars) std::cout << "    public ResolvedProperty $" << p->name << ";\n";
    std::cout << "    public function __construct(StorageOccurrence $occurrence) {\n";
    for (auto p : scalars) {
        std::cout << "        $this->" << p->name << " = $occurrence->fields[" << literal(p->name) << "];\n";
    }
    std::cout << "    }\n}\nclass " << name << "WriteFields {\n";
    for (auto p : scalars) {
        std::cout << "    public " << (p->nullable ? "?" : "") << "string $" << p->name << ";\n";
    }
    std::cout << "    public static function columns(string $key): vector<string> {\n"
              << "        return [mysql_identifier($key)";
    for (auto p : scalars) std::cout << ", mysql_identifier(" << literal(p->name) << ")";
    std::cout << "];\n    }\n"
              << "    public function bind_fields(" << name << "ResolvedScalars $fields, InvoiceInsertBatch $batch): void {\n";
    for (auto p : scalars) {
        std::cout << "        $batch->values[] = resolved_text_binding($fields->" << p->name
                  << ", $this->" << p->name << ");\n";
    }
    std::string owner_guard;
    if (!owner.empty()) {
        std::cout << "    }\n    public static function check_owner(Authored" << name << " $source, int $owner): void {\n"
                  << "        if ($source->" << owner << " !== 0 && $source->" << owner << " !== $owner) { throw new Exception("
                  << literal("Incorrect owner at App.Invoices.Items." + std::string(owner)) << "); }\n";
        owner_guard = "        if ($source->" + std::string(owner) + " !== 0) { throw new Exception("
            + literal("Expected an unassigned owner at App.Invoices.Items." + std::string(owner)) + "); }\n";
        std::cout << "    }\n    public static function bind_authored(Authored" << name << " $source, "
                  << name << "ResolvedScalars $fields, InvoiceInsertBatch $batch): void {\n" << owner_guard;
        for (auto p : scalars) {
            std::string value = "$source->" + std::string(p->name);
            if (p->nullable) {
                value = "$value_" + std::string(p->name);
                std::cout << "        " << value << " = $source->" << p->name << ";\n"
                          << "        if (" << value << " === null) {\n"
                          << "            $batch->values[] = resolved_text_binding($fields->" << p->name
                          << ", null);\n        } else {\n";
            }
            const auto type = attr<attrs::Field>(p->attributes)->model_type;
            const auto indent = p->nullable ? "            " : "        ";
            std::cout << indent << "$batch->values[] = " << (numeric_type(type) ? "(string)" : "") << value << ";\n";
            if (p->nullable) std::cout << "        }\n";
        }
    }
    std::cout << "    }\n    public function copy_fields(Authored" << name << " $source): void {\n" << owner_guard;
    for (auto p : scalars) {
        std::cout << "        $this->" << p->name << " = " << source_text(*p) << ";\n";
    }
    std::cout << "    }\n    public static function supplied(Authored" << name
              << " $source): hash<ItemFieldValue,string> {\n        $fields hash<ItemFieldValue,string> = [];\n";
    for (auto p : scalars) {
        std::cout << "        if ($source->orm_has(" << literal(p->name) << ")) { $fields[" << literal(p->name)
                  << "] = new ItemFieldValue(" << source_text(*p) << "); }\n";
    }
    std::cout << "        return $fields;\n";
    std::cout << "    }\n}\n";
}

int main(int argc, char** argv) {
    if (argc == 2 && std::string_view(argv[1]) == "--write-fields") {
        for (auto name : {"Invoice", "InvoiceItem", "DeliveryNote"}) {
            std::cout << "use Omi\\OpenM3\\InvoiceProject\\" << name << " as Authored" << name << ";\n";
        }
        write_projection<invoice::Invoice>("Invoice");
        auto many = attr<attrs::HasMany>(selected::reflect<invoice::Invoice>().property_Items.attributes);
        if (!many) throw std::runtime_error("Expected owned items at App.Invoices.Items");
        write_projection<invoice::InvoiceItem>("InvoiceItem", many->owner_column);
        write_projection<invoice::DeliveryNote>("DeliveryNote");
        return 0;
    }
    constexpr auto root = selected::reflect<invoice::App>().properties.front()->model;
    std::cout << std::boolalpha
              << "function reflected_invoice_models(string $ns): hash<ModelDefinition,string> {\n"
              << "    if ($ns !== " << literal(root.substr(0, root.rfind('\\')))
              << ") { throw new Exception(\"Unknown model namespace $ns\"); }\n"
              << "    $types hash<ModelDefinition,string> = [];\n"
              << "    $fields hash<ModelProperty,string> = [];\n";
    emit<invoice::App>("App");
    emit<invoice::Customer>("Customer");
    emit<invoice::Invoice>("Invoice");
    emit<invoice::InvoiceItem>("InvoiceItem");
    emit<invoice::DeliveryNote>("DeliveryNote");
    std::cout << "    validate_model_refinements($types);\n    return $types;\n}\n";
}
