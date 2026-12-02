// Build-time adapter from the compiler's native reflection API to the PHP-flavor ORM.
#include "reflection.hpp"
#include <iostream>
#include <stdexcept>
#include <string>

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

int main() {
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
