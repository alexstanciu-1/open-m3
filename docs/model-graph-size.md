# App model graph sizes

The invoice sample has 7 reachable record types and 27 declared properties. The three application profiles measured here have 109–252 reachable types and 1,081–4,852 properties. Their App definitions expose many collections of the same or related types. Counting distinct types alone hides how many different property paths can reach them.

| Source profile | Reachable types, including App | Properties across reachable types | App properties | App collections with resolved record targets | Record lists across all types | Two-hop routes | Three-hop routes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Invoice at `5081de9` | 6 | 23 | 3 | 2 | 4 | 6 | 2 |
| Invoice with AddressNote | 7 | 27 | 3 | 2 | 5 | 6 | 4 |
| H2B | 109 | 1,081 | 57 | 56 | 139 | 200 | 1,309 |
| TF-ecomm, shared layers | 252 | 4,852 | 337 | 298 | 644 | 3,271 | 33,192 |
| VoIP-Fuse, fuse2 | 236 | 3,896 | 212 | 199 | 539 | 1,587 | 23,168 |

## Routes by exact depth from App

| Relationship hops | Invoice with AddressNote | H2B | TF-ecomm, shared layers | VoIP-Fuse, fuse2 |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 2 | 56 | 337 | 211 |
| 2 | 6 | 200 | 3,271 | 1,587 |
| 3 | 4 | 1,309 | 33,192 | 23,168 |
| 4 | 2 | 5,582 | 312,556 | 256,570 |
| 5 | 0 | 19,931 | 2,892,907 | 2,633,340 |
| 6 | 0 | 59,095 | 25,688,107 | 24,418,166 |
| 7 | 0 | 147,209 | 216,222,185 | 206,359,485 |
| 8 | 0 | 322,190 | 1,715,918,052 | 1,595,349,186 |

Four-hop routes start at 43 of 56 H2B root relationship properties, 301 of 337 TF-ecomm properties and 181 of 211 fuse2 properties. The denominators include singular and collection properties with a resolved target other than App. In the invoice sample, only Invoices reaches four hops, through Customer.Address.Notes or Recipients.Address.Notes.

The TF-ecomm declarations resolve the exact path `App.Hotels.Content.ImageGallery.Items` through Hotel, Content, Gallery and GalleryItem. There are 4,191 four-hop routes beginning with Hotels. The trailing selector wildcard adds no relationship hop. Counts include references as well as owned records and measure possible selector paths. They do not measure workload frequency or the number of tables.

## Routes with weak references as endpoints

For estimating graph traversal, count reaching a weak reference as one hop and stop that branch there. The table above measures unrestricted navigation. Using the same source profiles and cycle rule gives the following endpoint-inclusive counts.

| Exact hops | Invoice | H2B | TF-ecomm | VoIP-Fuse, fuse2 |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 2 | 56 | 337 | 211 |
| 2 | 6 | 200 | 3,121 | 1,587 |
| 3 | 2 | 56 | 4,523 | 2,254 |
| 4 | 0 | 4 | 3,030 | 2,619 |
| 5 | 0 | 2 | 1,692 | 2,659 |
| 6 | 0 | 0 | 903 | 1,972 |
| 7 | 0 | 0 | 307 | 1,293 |
| 8 | 0 | 0 | 76 | 1,129 |

OpenM3 uses its declared weak-reference flag. For Omi the estimate treats struct.ref, struct.weakref, dependency individual and optionsPool as terminal. Other App entry edges can expand. Below App, subpart and struct.sub allow descent. Otherwise a target type appearing in an App collection is treated as independently owned and terminal, including when a oneToMany annotation supplies an inverse key. Other edges can expand. These are estimates because a root collection can also index subparts.

In TF-ecomm, Hotels.Address.ChartersFrom stops at hop three. Its elements have the same CharterTransport type as App.ChartersTransports. Hotels.Content.ImageGallery.Items still traverses four hops because Items explicitly declares subpart. Its TourOperator is a fifth, terminal hop to App.Storages.

A fourth hop is reachable from 1 of 56 root relationships in H2B, 136 of 337 in TF-ecomm and 86 of 211 in fuse2. Starting at Hotels yields 49 four-hop routes. Of TF-ecomm's 3,030 four-hop routes, 2,116 end on references and 914 reach targets classified as owned. At depth eight, the previous rule that followed oneToMany by itself produced 93,188 TF-ecomm routes. The revised estimate gives 70 terminal references and six targets classified as owned.

### Manual review of the depth-eight candidates

In TF-ecomm, the search-session boundary is `Search_Sessions.Requests.Offers.Merch.DB_Merch`. The session writer stores the ID and type of existing merchandise, such as a hotel or tour. All six candidates classified as owned at depth eight cross this property. None gives eight consecutive owned relationships.

In VoIP-Fuse (fuse2), all 320 candidates classified as owned at depth eight traverse `Pricing.Option` earlier in the path. The reciprocal declaration is `Option.Pricing[]` with `oneToMany Option`. A pricing row can identify the option it prices; that relationship does not make the option part of the pricing row. Reviewing all 1,129 candidates also identified the corresponding back-references `Option.OfferItem` and `Pricing.OrderItem`. Stopping at those three relationships eliminates 1,123 candidates before depth eight. The other six end at a reference at hop eight. They share the suffix `OrderActions.Discussions.FileGallery.Items.Content.Seo`, start at Orders or QuotesHistory, and finish at Owner, CreatedBy or SuppliedBy. Treating Discussions as comments belonging to the action is a domain inference. These are corrections to the table's depth-eight interpretation; shallower counts in the table still use the stated mechanical rule.

## Counting rules and source scope

These are static measurements of the authored model on the local WSL source trees on December 4, 2026. Start at the logical App, follow declared model-valued properties and count each reachable qualified record type once. A property counts once per effective type, including inherited properties and excluding `Id`. For Omi, the scan tokenizes PHP and reads annotated instance members, combines the selected class patches by logical class name, and includes resolvable base-class and trait members. For the invoice sample the input is the JSON generated from the authored models. Dynamic extensions and implicit framework fields are outside the count.

A route is a sequence of named relationship hops from App. For example, `Invoices.Customer.Address` and `Invoices.Recipients.Address` are different three-hop routes. Singular references and collections both count. Each resolvable union alternative counts as a possible target. A route ends before it revisits a type already on that route. These counts describe the choices available to a selector. A row count, join count, owned-table count or runtime memory estimate needs a specific storage mapping or workload.

| Profile | Included source layers |
| --- | --- |
| H2B `b283291` | Bundled `~includes/omi-frame/common-app/model`, followed by `TFH/model` and its patches. |
| TF-ecomm `e8705a561` | `omi-mods/{common,cms,commerce,travel}/model`, `travelfuse/model` and `travelfuse-api`. Tenant overlays and optional Disney and Enel layers are outside this baseline. |
| VoIP-Fuse | Bundled common, CMS and commerce model layers, common EchoSign integration, `code/model`, provisioning, Genband Nuvia and SBC, then one instance's `code_inst/model`. The WSL source snapshot had no Git revision available. |

The scan followed concrete annotated targets. Ten reachable TF-ecomm properties and fourteen fuse2 properties mention interface targets without a concrete expansion in the traversal. Their declarations count as properties. Additional runtime implementations could expose more routes.

Across the eleven VoIP-Fuse instance overlays whose App explicitly extends `App_vf_sbc_`, the range was **219–236 types, 3,695–3,948 properties and 21,491–23,168 three-hop routes**. Each instance was measured separately. For example, `trust` had 219 types and 3,695 properties, `6deg` had 234 and 3,948, and `fuse2` had 236 and 3,896.

## First sample expansion

Address now declares City, PostalCode and an owned Notes collection. Each AddressNote has Text. The same declaration produces `Customers_Address_Notes` and `Invoices_Address_Notes` on a fresh occurrence schema. The MariaDB writer regression exercises both branches, selective merge, matched replacement, owner-scoped deletion and rollback. The sample's default writer layout is still legacy. [Address model](../samples/invoice/src/model/address.model) · [Nested writer regression](../samples/invoice/tests/nested_owned.phs)

The sample now exercises a genuinely nested owned collection, but still has only two root collections. A useful next increment would be a root Products collection referenced by invoice items. That would exercise a third root, a shared catalog record and a reference below a collection in a single business operation.
