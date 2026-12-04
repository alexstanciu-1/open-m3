-- Apply once to fresh occurrence DDL. Keep these workload-specific keys visible
-- until the model language can declare ordered composite and unique indexes.
ALTER TABLE Customers
    ADD UNIQUE KEY uq_customer_account (SellerId, AccountCode);
ALTER TABLE Contracts
    ADD UNIQUE KEY uq_contract_number (SellerId, Number),
    ADD KEY ix_contract_renewals (SellerId, Status, EndDate, Id);
ALTER TABLE Invoices
    ADD UNIQUE KEY uq_invoice_number (SellerId, Number),
    ADD KEY ix_customer_statement (SellerId, CustomerId, IssueDate, Id),
    ADD KEY ix_invoice_due (SellerId, Status, DueDate, Id);
ALTER TABLE Invoices_Lines
    ADD UNIQUE KEY uq_invoice_position (InvoiceId, Position);
ALTER TABLE Payments_Allocations
    ADD UNIQUE KEY uq_payment_invoice (PaymentId, InvoiceId);
ALTER TABLE Opportunities
    ADD KEY ix_pipeline (SellerId, OwnerId, Stage, TargetClose, Id);
