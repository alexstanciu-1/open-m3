#include "application.hpp"
#include "row_decoder.hpp"
#include <cassert>
#include <chrono>
#include <bit>
#include <iostream>

namespace read = openm3::read;
namespace model = App::scpp_records_ns_Omi_ns_OpenM3_ns_InvoiceProject;

static read::Plan prepare(const char* text) {
    auto tree = App::parse_query_(scpp::string(text));
    return read::prepare(*tree.operator->());
}

int main(int argc, char** argv) {
    auto plan = prepare("Invoices.{Id,Number,IssueDate,Items.{Description,InvoiceId} WHERE Id>=?}");
    assert(plan.steps.size() == 2 && plan.caller_inputs == 1);
    const auto& invoices = plan.steps[0];
    const auto& items = plan.steps[1];
    assert(invoices.sql == "SELECT r0.`Id`, r0.`Number`, r0.`IssueDate` FROM `Invoices` r0 WHERE r0.`Id` >= ? ORDER BY r0.`Id`");
    const auto& id = *invoices.columns[invoices.identity_slot].storage;
    assert(id.field && id.sql_type == "INT UNSIGNED" && id.sequence == "Invoice_Id_seq");
    assert(items.columns[*items.owner_slot].storage->name == items.occurrence->owner);
    assert(items.columns[items.identity_slot].storage->auto_increment);
    assert(invoices.columns[1].storage->field == invoices.columns[1].destination);
    assert(invoices.predicate_input->caller_index == 0 && invoices.projects_identity);
    assert(items.parent == 0 && items.owner_slot == 0 && items.identity_slot == 1);
    assert(items.batch_sql(2) == "SELECT r0.`InvoiceId`, r0.`Id`, r0.`Description` FROM `InvoiceItems` r0 WHERE r0.`InvoiceId` IN (?,?) ORDER BY r0.`Id`");
    assert(!items.batch_sql(0) && items.batch_sql(1) == items.sql);
    assert(!items.projects_identity && items.on_success == read::Membership::complete);
    assert(items.collection->field == &App::selected::reflect<model::Invoice>().property_Items);

    using Invoice = decltype(model::App{}.Invoices.at(0));
    using Item = decltype(model::Invoice{}.Items.at(0));
    read::RowDecoder<Invoice> invoice_decoder(invoices);
    read::RowDecoder<Item> item_decoder(items);
    const char* first_values[]{"4294967295","A",nullptr};
    const char* second_values[]{"2","B","2026-01-03"};
    const unsigned long first_lengths[]{10,1,0}, second_lengths[]{1,1,10};
    read::TextRow first{first_values, first_lengths}, second{second_values, second_lengths};
    auto one = invoice_decoder.decode(first);
    auto two = invoice_decoder.decode(second);
    assert(one->Id.value() == UINT32_MAX && two->Id.value() == 2);
    assert(one->Number == scpp::string("A") && !one->IssueDate.has_value());
    assert(two->Number == scpp::string("B") && two->IssueDate.value() == scpp::string("2026-01-03"));
    const char* child_values[]{"4294967295","42","Paper"};
    const unsigned long child_lengths[]{10,2,5};
    read::TextRow child{child_values, child_lengths};
    auto item = item_decoder.decode(child);
    assert(one->orm_persisted_id.value() == UINT32_MAX);
    assert(!item->Id.has_value() && item->orm_persisted_id.value() == 42);
    static_assert(std::is_same_v<decltype(item->InvoiceId), uint32_t>);
    assert(item->InvoiceId == UINT32_MAX && item->Description == scpp::string("Paper"));
    assert(child[*items.owner_slot] == first[invoices.identity_slot]);
    one->Items.append(std::move(item));
    assert(one->Items.size() == 1 && two->Items.size() == 0);

    auto parent_filter = prepare("Invoices.{Items.Description,Items.Quantity WHERE Items.Quantity>0}");
    assert(parent_filter.steps[0].sql.find("EXISTS (SELECT 1 FROM `InvoiceItems` r1 WHERE r1.`InvoiceId` = r0.`Id` AND r1.`Quantity` > ?)") != std::string::npos);
    assert(parent_filter.steps[0].predicate_input->literal == "0");
    assert(parent_filter.steps.size() == 2 && parent_filter.steps[1].on_success == read::Membership::complete);
    auto filtered = prepare("Invoices.{Items.{Quantity WHERE Quantity>?} WHERE Id>=?}");
    assert(filtered.steps[0].predicate_input->caller_index == 1);
    assert(filtered.steps[1].predicate_input->caller_index == 0);
    assert(filtered.steps[1].on_success == read::Membership::filtered);
    assert(filtered.steps[1].batch_sql(2)->find("IN (?,?) AND r0.`Quantity` > ?") != std::string::npos);

    auto recipients = prepare("Invoices.{Recipients.{Name WHERE Id>=?} WHERE Recipients.Id=?}");
    const auto& links = recipients.steps.at(1);
    assert(links.on_success == read::Membership::filtered && links.predicate_input->caller_index == 0);
    assert(recipients.steps[0].predicate_input->caller_index == 1);
    assert(links.columns[*links.owner_slot].from_junction && links.columns[*links.owner_slot].destination == nullptr);
    assert(links.sql == "SELECT j0.`InvoiceId`, r0.`Id`, r0.`Name` FROM `InvoiceRecipients` j0 JOIN `Customers` r0 ON j0.`CustomerId` = r0.`Id` WHERE j0.`InvoiceId` IN (?) AND r0.`Id` >= ? ORDER BY r0.`Id`");
    assert(recipients.steps[0].sql.find("EXISTS (SELECT 1 FROM `InvoiceRecipients` j1 JOIN `Customers` r1 ON j1.`CustomerId` = r1.`Id` WHERE j1.`InvoiceId` = r0.`Id` AND r1.`Id` = ?)") != std::string::npos);

    auto with_note = prepare("Invoices.{Number,DeliveryNote.Text}");
    const auto& note = with_note.steps.at(1);
    assert(note.parent == 0 && note.owner_slot == note.identity_slot);
    assert(note.batch_sql(2) == "SELECT r0.`Id`, r0.`Text` FROM `InvoiceDeliveryNotes` r0 WHERE r0.`Id` IN (?,?) ORDER BY r0.`Id`");

    if (argc == 2 && std::string_view(argv[1]) == "--sql") {
        std::cout << invoices.sql << '\n' << *items.batch_sql(2) << '\n' << parent_filter.steps[0].sql << '\n';
        return 0;
    }
    if (argc == 2 && std::string_view(argv[1]) == "--bench") {
        using clock = std::chrono::steady_clock;
        constexpr int rounds = 100000;
        auto tree = App::parse_query_(scpp::string("Invoices.{Number,IssueDate,Items.Description WHERE Id>=?}"));
        size_t checksum = 0;
        auto start = clock::now();
        for (int i = 0; i < rounds; ++i)
            checksum += read::prepare(*tree.operator->()).steps.size();
        auto middle = clock::now();
        for (int i = 0; i < rounds; ++i)
            checksum += invoice_decoder.decode(i % 2 ? first : second)->Number.size();
        auto end = clock::now();
        assert(checksum == rounds * 3);
        std::cout << std::chrono::duration<double, std::nano>(middle - start).count() / rounds
                  << " ns/prepare, " << std::chrono::duration<double, std::nano>(end - middle).count() / rounds
                  << " ns/invoice decode (100000 operations each)\n";
        return 0;
    }
    // Text-protocol lengths distinguish embedded NUL, empty text and SQL NULL.
    const char* binary[]{"1","X\0Y",""};
    const unsigned long lengths[]{1,3,0};
    auto bytes = invoice_decoder.decode({binary, lengths});
    assert(bytes->Number.size() == 3 && bytes->IssueDate.has_value() && bytes->IssueDate.value().empty());
    const char* invalid[]{"1",nullptr,nullptr};
    try { invoice_decoder.decode({invalid, first_lengths}); assert(false); }
    catch (const std::invalid_argument&) {}
    const char* fractional[]{"1","42","1.50"};
    const unsigned long sizes[]{1,2,4};
    read::RowDecoder<Item> quantity_decoder(filtered.steps[1]);
    assert(quantity_decoder.decode({fractional, sizes})->Quantity.value() == 1.5);
    for (const char* number : {"-0.0000", "99999999999.9999", "0.00000000000001", "-1.2345",
                               "1234567890123456.7890", "1e-8", ".2", "15."}) {
        assert(std::bit_cast<uint64_t>(read::detail::decimal(number)) ==
               std::bit_cast<uint64_t>(scpp::checked_string_to_float64(scpp::string(number))));
    }
    for (const char* invalid_number : {"", ".", "+1.00", "1..2", "1x"}) {
        try { read::detail::decimal(invalid_number); assert(false); } catch (const std::invalid_argument&) {}
    }
    const int64_t consecutive[]{-1,0,1}, sparse[]{1,3,4}, repeated[]{1,1,3}, extreme[]{INT64_MAX,INT64_MIN,0};
    read::OwnerBatch range(consecutive);
    assert(range.uses_range() && range.parameters().front() == -1 && range.parameters().back() == 1);
    assert(filtered.steps[1].batch_sql(range)->find("BETWEEN ? AND ? AND r0.`Quantity` > ?") != std::string::npos);
    for (std::span<const int64_t> keys : {std::span(sparse), std::span(repeated), std::span(extreme)}) {
        read::OwnerBatch batch(keys);
        assert(!batch.uses_range() && items.batch_sql(batch) == items.batch_sql(3));
    }
    for (auto bad : {"Missing.{Id}", "Invoices.{Typo}", "Invoices.{Number.X}",
                     "Invoices.{Number WHERE Missing=?}"}) {
        try { prepare(bad); assert(false); } catch (const std::invalid_argument&) {}
    }
    try { invoice_decoder.decode({{}, {}}); assert(false); } catch (const std::invalid_argument&) {}
    std::cout << "Verified SQL, input slots, collection bindings, typed row decoding and predicate scope.\n";
}
