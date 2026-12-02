function jsLookup(id:int):string {
	let rows = query { Invoices.{Number WHERE Id=id} };
	return rows[0].Number;
}
