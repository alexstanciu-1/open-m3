-- Deterministic fixtures for a new disposable database. All graph writes use one transaction.
START TRANSACTION;
INSERT INTO Parties (DisplayName) VALUES ('Seller');
INSERT INTO Parties (DisplayName) SELECT CONCAT('Buyer ',seq) FROM seq_1_to_100 ORDER BY seq;
INSERT INTO Customers (SellerId,PartyId,AccountCode,DisplayName,State,Currency)
    SELECT 1,Id,CONCAT('C',Id-1),DisplayName,'active','EUR' FROM Parties WHERE Id>1 ORDER BY Id;
INSERT INTO Products (Sku,Name,UnitCode) VALUES ('SUP','Support','HUR');
INSERT INTO SalesPeople (StaffCode,DisplayName) VALUES ('AM-1','Account manager');
INSERT INTO Leads (SellerId,CompanyName,Status,OwnerId,ConvertedCustomerId)
    VALUES (1,'Buyer 1','converted',1,1);
INSERT INTO Opportunities (SellerId,CustomerId,LeadId,OwnerId,Title,Stage,Value,Currency,TargetClose)
    VALUES (1,1,1,1,'Support renewal','won',300,'EUR','2025-01-01');
INSERT INTO Activities (SellerId,OwnerId,OpportunityId,CustomerId,Kind,Subject,CompletedDate)
    VALUES (1,1,1,1,'call','Confirm service scope','2024-12-20');
INSERT INTO Quotes (SellerId,CustomerId,OpportunityId,Number,Revision,Status,Currency,IssueDate,NetAmount,TaxAmount,GrossAmount)
    VALUES (1,1,1,'Q-1',1,'accepted','EUR','2024-12-21',300,60,360);
INSERT INTO Quotes_Lines (QuoteId,Position,ProductId,ItemName,Quantity,UnitCode,UnitPrice,BaseQuantity,NetAmount)
    VALUES (1,1,1,'Support',3,'HUR',100,1,300);
INSERT INTO Quotes_Acceptance (QuoteId,AcceptedDate,SignerName) VALUES (1,'2024-12-22','Buyer signatory');
INSERT INTO Contracts (SellerId,CustomerId,Number,Revision,Status,EffectiveFrom,EndDate,Currency,SignedQuoteId)
    VALUES (1,1,'C-2025-1',1,'active','2025-01-01','2025-12-31','EUR',1);
INSERT INTO Contracts_Rates (ContractId,LineNumber,ProductId,UnitPrice,EffectiveFrom)
    VALUES (1,1,1,100,'2025-01-01');
INSERT INTO Orders (Number,SellerId,CustomerId,QuoteId,ContractId,OrderDate,Currency,Status)
    VALUES ('SO-1',1,1,1,1,'2025-01-01','EUR','confirmed');
INSERT INTO Orders_Lines (SalesOrderId,Position,Description,ProductId,Quantity,UnitCode,UnitPrice)
    VALUES (1,1,'Annual support',1,3,'HUR',100);
INSERT INTO ServiceReports (Number,SellerId,CustomerId,ContractId,OrderId,PeriodFrom,PeriodTo,Status)
    VALUES ('SR-1',1,1,1,1,'2025-01-01','2025-01-02','accepted');
INSERT INTO ServiceReports_Lines (ServiceReportId,Position,WorkDate,BillableQuantity,UnitCode,TicketReference)
    VALUES (1,1,'2025-01-02',3,'HUR','SUP-2025-1');
INSERT INTO Invoices (SellerId,CustomerId,Number,BuyerName,Kind,Status,IssueDate,DueDate,Currency,
                      NetAmount,TaxAmount,GrossAmount,AmountDueAtIssue,OpenAmount)
    SELECT 1,c.Id,CONCAT('INV-',s.seq),c.DisplayName,'invoice',IF(MOD(s.seq,3)=0,'paid','open'),
           ADDDATE('2025-01-01', MOD(s.seq,240)),ADDDATE('2025-01-31', MOD(s.seq,240)),
           'EUR',300,60,360,360,IF(MOD(s.seq,3)=0,0,360)
    FROM seq_1_to_10000 s JOIN Customers c ON c.Id=1+MOD(s.seq-1,100) ORDER BY s.seq;
INSERT INTO Invoices_Lines (InvoiceId,Position,ProductId,ItemName,Quantity,UnitCode,UnitPrice,BaseQuantity,TaxCategory,TaxRate,NetAmount)
    SELECT i.Id,n.seq,1,'Support',1,'HUR',100,1,'S',20,100 FROM Invoices i CROSS JOIN seq_1_to_3 n;
UPDATE Invoices SET ContractId=1 WHERE Id=1;
INSERT INTO Invoices_TaxBreakdown (InvoiceId,Category,Rate,TaxableAmount,TaxAmount)
    VALUES (1,'S',20,300,60);
INSERT INTO Invoices_Issued (InvoiceId) VALUES (1);
INSERT INTO Invoices_Issued_Buyer (IssuedDetailId,Name) VALUES (1,'Buyer 1');
INSERT INTO Invoices_Issued_Seller (IssuedDetailId,Name) VALUES (1,'Seller');
INSERT INTO Payments (SellerId,ReceiptNumber,ReceivedDate,Currency,Amount,UnappliedAmount,State)
    VALUES (1,'R-1','2025-01-10','EUR',60,0,'settled');
INSERT INTO Payments_Allocations (PaymentId,InvoiceId,AppliedDate,Amount,InvoiceCurrencyAmount)
    VALUES (1,1,'2025-01-10',60,60);
INSERT INTO Payments (SellerId,PayerId,ReceiptNumber,ReceivedDate,Currency,Amount,UnappliedAmount,State)
    SELECT i.SellerId,c.PartyId,i.Number,i.IssueDate,i.Currency,i.GrossAmount,0,'settled'
    FROM Invoices i JOIN Customers c ON c.Id=i.CustomerId WHERE i.Status='paid';
INSERT INTO Payments_Allocations (PaymentId,InvoiceId,AppliedDate,Amount,InvoiceCurrencyAmount)
    SELECT p.Id,i.Id,p.ReceivedDate,p.Amount,p.Amount
    FROM Payments p JOIN Invoices i ON i.SellerId=p.SellerId AND i.Number=p.ReceiptNumber;
UPDATE Invoices SET OpenAmount=OpenAmount-60 WHERE Id=1;
UPDATE Customers SET DisplayName='Renamed buyer' WHERE Id=1;
UPDATE Products SET Name='Renamed product' WHERE Id=1;
COMMIT;
ANALYZE TABLE Invoices, Invoices_Lines;
