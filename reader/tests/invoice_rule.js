namespace Omi.OpenM3.InvoiceProject {
let invoice = new Invoice();
if (Invoice.Number_readonly_if(invoice)) { return 1; }
invoice.IssueDate = "2026-11-29";
if (!Invoice.Number_readonly_if(invoice)) { return 2; }
return 0;
}
