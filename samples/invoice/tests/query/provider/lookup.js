function jsLookup(id:int):string {
	let rows = query { Invoices.{Number WHERE Id=id} };
	return rows[0].Number;
}

function jsCustomerName(ids:vector<int>):string {
	let rows = query { Customers.{* WHERE Id IN (ids)} };
	return rows[0].Name;
}

function jsMatchesCrossedPairs(floor:int, number:string, customer:string):bool {
	let rows = query { Invoices.{Id WHERE Id>=floor AND (CustomerName, Number) NOT IN (('Acme',number),(customer,'B')) ORDER BY Id} };
	return count(rows) === 2 && rows[0].Id === 202 && rows[1].Id === 203;
}

function jsExcludesInvoiceKeys(floor:int, keys:vector<InvoicePairKey>):bool {
	let rows = query { Invoices.{Id WHERE Id>=floor AND (CustomerName, Number) NOT IN (keys) ORDER BY Id} };
	return count(rows) === 2 && rows[0].Id === 202 && rows[1].Id === 203;
}
