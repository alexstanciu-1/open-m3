#include "reflection.hpp"
#include <cassert>

namespace model = App::scpp_records_ns_Omi_ns_OpenM3_ns_InvoiceProject;
namespace attr = App::scpp_records_ns_OpenM3_ns_Reflection;
using namespace App::selected;

int main() {
    constexpr auto invoice = reflect<model::Invoice>();
    static_assert(invoice.properties.size() == 9);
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
