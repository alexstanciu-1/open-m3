namespace Omi.OpenM3.InvoiceProject {
function om3_rule_7_Invoice_Number_readonly_if(invoice: Invoice): bool {
        return invoice.IssueDate !== null;
      }
}
