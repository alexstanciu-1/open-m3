CREATE DATABASE invoice_read;
USE invoice_read;
CREATE TABLE Application (Id INT PRIMARY KEY);
CREATE TABLE Invoices (Id INT PRIMARY KEY, AppId INT NOT NULL, Number VARCHAR(30) NOT NULL);
CREATE TABLE InvoiceItems (Id INT PRIMARY KEY, InvoiceId INT NOT NULL, Description VARCHAR(80) NOT NULL,
    UnitPrice DECIMAL(20,4), INDEX (InvoiceId));
INSERT INTO Application VALUES (1);
INSERT INTO Invoices VALUES (7,1,'INV-007'),(11,1,'INV-011'),(20,1,'OFF-PAGE');
INSERT INTO InvoiceItems VALUES (71,7,'paper',20),(72,7,'ink',30),(73,7,'clip',2),(111,11,'pin',1),(201,20,'folder',15);
