#include "application.hpp"
#include "../../app/invoice_reader.hpp"
#include <cassert>
#include <iostream>

using namespace openm3::invoice;
using namespace openm3::read;

int main(int argc, char** argv) {
    assert(argc == 2 || argc == 3);
    std::unique_ptr<MYSQL, decltype(&mysql_close)> db(mysql_init(nullptr), mysql_close);
    if (!mysql_real_connect(db.get(), nullptr, "root", "", "sample", 0, argv[1], 0))
        throw std::runtime_error(mysql_error(db.get()));
    if (argc == 3 && std::string_view(argv[2]) == "--literals") {
        for (auto offset : {0, 1}) {
            if (offset > 0) std::cout << "--\n";
            auto query = "Invoices.{Number WHERE Number='A' OR Number='can''t' LIMIT " + std::to_string(offset) + ",1}";
            auto result = InvoiceReader(db.get(), query).run();
            for (size_t i = 0; i < result.graph.Invoices.size(); ++i) {
                auto invoice = result.graph.Invoices.at(i);
                std::cout << invoice->Id.value() << ' ';
                std::cout.write(invoice->Number.data(), invoice->Number.size()) << '\n';
            }
        }
        return 0;
    }
    if (argc == 3 && std::string_view(argv[2]) == "--notes") {
        for (auto selector : {"Invoices.{Id,DeliveryNote.Text ORDER BY Id}",
                              "Invoices.{Id,DeliveryNote.{Text WHERE Id>0} ORDER BY Id}",
                              "Invoices.{Id,DeliveryNote.{Text WHERE Id>5} ORDER BY Id}",
                              "Invoices.{Id WHERE DeliveryNote IS NULL ORDER BY Id}",
                              "Invoices.{Id,DeliveryNote.{Text WHERE Id>5} WHERE DeliveryNote IS NOT NULL ORDER BY Id}"}) {
            auto result = InvoiceReader(db.get(), selector).run();
            auto membership = result.selected(App::selected::reflect<model::Invoice>().property_DeliveryNote);
            for (size_t i = 0; i < result.graph.Invoices.size(); ++i) {
                auto invoice = result.graph.Invoices.at(i);
                auto note = invoice->DeliveryNote;
                std::cout << invoice->Id.value() << ' '
                          << (!membership ? "unloaded" : *membership == Membership::complete ? "complete" : "filtered")
                          << ' ' << (note ? note->Id.value() : 0) << ' ' << (note ? note->Text.size() : 0) << '\n';
            }
            std::cout << "--\n";
        }
        return 0;
    }
    if (argc == 3 && std::string_view(argv[2]) == "--mixed") {
        InvoiceReader page(db.get(), "Invoices.{Number,DeliveryNote.Text,Items.{Description WHERE Id=? OR Id=?} "
                           "WHERE (Number LIKE ? OR IssueDate IS NOT NULL) AND Id IN (?) ORDER BY IssueDate DESC LIMIT ? OFFSET ?}");
        const auto& fields = App::selected::reflect<model::Invoice>();
        for (int pass = 0; pass < 4; ++pass) {
            std::vector<Scalar> ids{1,2,3};
            if (pass == 2) ids.clear();
            std::vector<Argument> inputs{Scalar(42),Scalar(43),Scalar(std::string("%")),ids,Scalar(pass == 3 ? 0 : 2),Scalar(pass == 1 ? 2 : 0)};
            auto result = page.run(inputs);
            assert(result.selected(fields.property_Items) == Membership::filtered);
            assert(result.selected(fields.property_DeliveryNote) == Membership::complete);
            for (size_t i = 0; i < result.graph.Invoices.size(); ++i) {
                auto invoice = result.graph.Invoices.at(i);
                std::cout << invoice->Id.value() << ' ' << std::string_view(invoice->Number.data(), invoice->Number.size())
                          << " filtered complete " << (invoice->DeliveryNote ? invoice->DeliveryNote->Id.value() : 0);
                for (size_t j = 0; j < invoice->Items.size(); ++j) {
                    auto item = invoice->Items.at(j);
                    std::cout << ' ' << item->Id.value() << ' ' << std::string_view(item->Description.data(), item->Description.size());
                }
                std::cout << '\n';
            }
            std::cout << "--\n";
        }
        return 0;
    }
    if (argc == 3) {
        auto result = InvoiceReader(db.get(), "Invoices.{Recipients.Name,DeliveryNote.Text ORDER BY Id DESC}").run();
        assert(result.graph.Invoices.size() == 1000);
        // IDs 901 and 401, in different owner batches, have the same four recipients.
        auto first = result.graph.Invoices.at(99), later = result.graph.Invoices.at(599);
        assert(first->Recipients.size() == 4 && later->Recipients.size() == 4);
        for (int i = 0; i < 4; ++i)
            assert(first->Recipients.at(i).operator->() == later->Recipients.at(i).operator->());
        return 0;
    }
    const auto& fields = App::selected::reflect<model::Invoice>();
    InvoiceReader full(db.get(), "Invoices.{Number,Items.Description,Recipients.Name,DeliveryNote.Text}");
    auto read = full.run();
    auto& invoices = read.graph.Invoices;
    assert(invoices.size() == 3 && invoices.at(0)->Items.size() == 2);
    assert(invoices.at(0)->Recipients.at(0).operator->() == invoices.at(1)->Recipients.at(0).operator->());
    assert(invoices.at(2)->Recipients.size() == 0 && read.selected(fields.property_Recipients) == Membership::complete);
    assert(read.selected(fields.property_DeliveryNote) == Membership::complete);
    assert(invoices.at(0)->DeliveryNote && invoices.at(0)->DeliveryNote->Id.value() == 1);
    assert(invoices.at(0)->DeliveryNote->Text.size() == 600 && !invoices.at(1)->DeliveryNote);
    assert(read.delivery_note_state(0) == NoteState::present && read.delivery_note_state(1) == NoteState::absent);
    assert(!(db->server_status & SERVER_STATUS_IN_TRANS));
    assert(!mysql_query(db.get(), "START TRANSACTION"));
    auto partial_note = InvoiceReader(db.get(), "Invoices.{DeliveryNote.{Text WHERE Id>5}}").run();
    assert(partial_note.delivery_note_state(0) == NoteState::filtered_out);
    assert(db->server_status & SERVER_STATUS_IN_TRANS);
    assert(!mysql_rollback(db.get()));
    auto omitted = InvoiceReader(db.get(), "Invoices.{Number WHERE DeliveryNote IS NULL}").run();
    assert(omitted.delivery_note_state(0) == NoteState::unloaded);
    assert(!omitted.selected(fields.property_DeliveryNote) && omitted.graph.Invoices.size() == 2);
    assert(omitted.graph.Invoices.at(0)->Id.value() == 2);
    InvoiceReader page(db.get(), "Invoices.{Number,DeliveryNote.Text,Items.{Description WHERE Id=? OR Id=?} "
                      "WHERE (Number LIKE ? OR IssueDate IS NOT NULL) AND Id IN (?) ORDER BY IssueDate DESC LIMIT ? OFFSET ?}");
    std::vector<Argument> args{Scalar(42),Scalar(43),Scalar(std::string("%")),std::vector<Scalar>{1,2,3},Scalar(2),Scalar(0)};
    auto first = page.run(args);
    assert(first.graph.Invoices.size() == 2 && first.graph.Invoices.at(0)->Id.value() == 2);
    assert(first.graph.Invoices.at(1)->Id.value() == 1 && first.graph.Invoices.at(1)->Items.size() == 2);
    assert(first.graph.Invoices.at(0)->Items.size() == 0 && first.selected(fields.property_Items) == Membership::filtered);
    args[5] = Scalar(2);
    auto last = page.run(args);
    assert(last.graph.Invoices.size() == 1 && last.graph.Invoices.at(0)->Id.value() == 3);
    args[3] = std::vector<Scalar>{};
    assert(page.run(args).graph.Invoices.size() == 0);
    args[4] = Scalar(-1);
    try { page.run(args); assert(false); } catch (const std::invalid_argument&) {}
    args[3] = std::vector<Scalar>{1};
    args[4] = Scalar(2);
    args[5] = Scalar(0);
    assert(page.run(args).graph.Invoices.size() == 1);
    InvoiceReader exclude(db.get(), "Invoices.{Id WHERE Number NOT LIKE ? AND Id NOT IN (?) LIMIT ?,?}");
    std::vector<Argument> none{Scalar(std::string("x' OR 1=1 --")), std::vector<Scalar>{}, Scalar(1), Scalar(1)};
    auto middle = exclude.run(none);
    assert(middle.graph.Invoices.size() == 1 && middle.graph.Invoices.at(0)->Id.value() == 2);
    // A row-decoding failure leaves the caller's transaction and the prepared reader reusable.
    assert(!mysql_query(db.get(), "START TRANSACTION"));
    assert(!mysql_query(db.get(), "UPDATE Invoices SET Number=NULL WHERE Id=3"));
    try { full.run(); assert(false); } catch (const std::invalid_argument&) {}
    assert(db->server_status & SERVER_STATUS_IN_TRANS);
    assert(!mysql_rollback(db.get()));
    assert(full.run().graph.Invoices.size() == 3);
    auto literal = InvoiceReader(db.get(), "Invoices.{Number WHERE Number='A' OR Number='can''t' LIMIT 0,1}").run();
    assert(literal.graph.Invoices.size() == 1 && literal.graph.Invoices.at(0)->Id.value() == 1);
    std::cout << "Verified shared-key notes, whole-invoice execution, scoped binds and paginated roots.\n";
}
