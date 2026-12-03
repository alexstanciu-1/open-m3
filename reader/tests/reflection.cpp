#include "openm3_reflection.hpp"
#include <cassert>

namespace model = App::scpp_records_ns_Omi_ns_OpenM3_ns_InvoiceProject;
namespace attr = App::scpp_records_ns_OpenM3_ns_Reflection;
using namespace App::selected;

namespace orm_schema = App::metadata::module_openm3;
constexpr const auto& root = orm_schema::entry_model;
static_assert(&root == &orm_schema::model_of<model::App>);
static_assert(root.properties.size() == 3);
static_assert(root.properties[0].field == &reflect<model::App>().property_Misc_Scalar);
static_assert(root.properties[1].target == &orm_schema::model_of<model::Customer>);
static_assert(root.properties[2].field == &reflect<model::App>().property_Invoices);
static_assert(root.properties[2].target == &orm_schema::model_of<model::Invoice>);

struct OrmSetup final : metadata_visitor {
    bool saw_root = false;
    bool saw_items = false;

    void begin_model(const model_descriptor& model, attribute_set attrs) override {
        if (&model == &root) saw_root = attrs.get<attribute<attr::ORMEntry>>() != nullptr;
    }
    void member(const schema_property& member, attribute_set attrs) override {
        if (member.field == &reflect<model::Invoice>().property_Items) {
            const auto* relation = attrs.get<attribute<attr::HasMany>>();
            saw_items = relation && relation->owner_column == "InvoiceId" &&
                        member.target == &orm_schema::model_of<model::InvoiceItem>;
        }
    }
    void end_model() override {}
};

int main() {
    OrmSetup setup;
    orm_schema::group_orm::visit(setup);
    assert(setup.saw_root && setup.saw_items);
    constexpr auto invoice = reflect<model::Invoice>();
    static_assert(invoice.properties.size() == 11);
    static_assert(invoice.property_Id.nullable);
    static_assert(invoice.property_IssueDate.nullable);
    static_assert(invoice.property_Items.element_type != "");
    const auto table = invoice.attributes.get<attribute<attr::Table>>();
    assert(table && table->name == "Invoices" && table->id_sequence == "Invoice_Id_seq");
    const auto number = invoice.property_Number.attributes.get<attribute<attr::Field>>();
    const auto predicate = invoice.property_Number.attributes.get<attribute<attr::ReadonlyIf>>();
    assert(number && number->indexed && number->required);
    assert(predicate && predicate->method == "Number_readonly_if");
    const auto items = invoice.property_Items.attributes.get<attribute<attr::HasMany>>();
    const auto recipients = invoice.property_Recipients.attributes.get<attribute<attr::ManyToMany>>();
    const auto note = invoice.property_DeliveryNote.attributes.get<attribute<attr::OneToOne>>();
    assert(items && items->owner_column == "InvoiceId");
    assert(recipients && recipients->junction == "InvoiceRecipients");
    assert(note && note->shared_key == "Id");
    assert(invoice.property_Recipients.attributes.get<attribute<attr::Field>>()->weak_ref);
    assert(invoice.property_DeliveryNote.attributes.get<attribute<attr::Field>>()->sub);
    const auto paths = reflect<model::App>().attributes.get<attribute<attr::RequiredPaths>>();
    assert(paths && paths->required == "Invoices.Items.Quantity" && paths->optional.empty());
    assert(!reflect<model::InvoiceItem>().property_Quantity.attributes.get<attribute<attr::Field>>()->required);
}
