# Hotel selector read parity

The selected path comes from TravelFuse revision `c1290bbf5` in
`travelfuse/model/patches/merchandise/Hotel.patch.php`. Its Hotel search selects
`FacilitiesLinks.{Facility.{Name}}`. The model declares the one-to-many owner
column `Hotels`. The link model in `travelfuse/model/merchandise/HotelFacilityLink.php`
maps to `Hotels_Facilities` and stores its Facility reference in `Facilities`.
The [shared selector](selector.qquery) adds explicit IDs, an independent Popular
filter and a three-hotel page to this production path.

Run from the OpenM3 root with the model reader and query provider built from
the current sources and a Simple C++ toolchain configured for mysqli.

```sh
python3 -B samples/hotel/tests/read/check.py "$SCPP_ROOT" "$MODEL_READER" "$QUERY_PROVIDER"
```

The runner generates model classes, typed read adapters and model metadata in
a temporary directory. Reflection metadata generation uses the explicit
reflection command. It builds the ordinary PHP-flavor query and seeds an
isolated MariaDB instance. Archived QQuery and the native executable each read
the same physical rows over the local socket. The PHP fixture supplies the
model setters, concrete type IDs and storage metadata normally supplied by
the legacy application. The archive performs the SQL planning, row decoding,
identity lookup and attachment.

| Hotel in page order | Selected link IDs | Selected facilities |
|---|---|---|
| 20 | 201, 202 | Pool (1), Spa (2) |
| 30 | 301 | Pool (1), identical object to link 201's target |
| 40 | none | Its only link has Popular = 0 |

Hotels 10 and 50 have matching links outside the page. Link 203 is excluded
from hotel 20. Both engines must match the independent expected rows as well
as each other. Child membership is compared by link ID. An unallocated legacy
collection represents zero memberships. OpenM3 additionally checks its
`filtered` state. This fixture covers this selector slice using synthetic rows.
