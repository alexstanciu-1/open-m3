# Omi Frame Reference Index

Date: 2026-06-28

This file is a quick pointer to the Omi Frame analysis notes captured for the Open M3 descriptive UI/materialization work. Use these notes instead of re-inspecting Omi Frame unless implementation details need to be verified again.

## Saved Notes

- [Omi Frame Grid Capability Inventory](./omi_grid_capability_inventory_2026_06_28.md)
  - Detailed inventory of the Omi grid generator and runtime capabilities.
  - Covers generator modes, templates, selectors, search, lists, forms, references, collections, runtime PHP, runtime JS, exports/imports, routing, and Open M3 implications.

- [Omi Backend Config, Class, and Template System Notes](./omi_backend_config_class_template_notes_2026_06_28.md)
  - Notes on the complementary Omi backend-config and class/template compilation system.
  - Covers boot wiring, backend config, sync flow, incremental behavior, logical class composition, template patching, URL compilation, and how this maps to Open M3.

- [Omi Frame ORM Bridge](./omi_frame_orm_bridge_2026_06_28.md)
  - Current bridge plan for using Omi Frame as the temporary ORM adapter while Open M3 ORM matures.
  - Covers generated Omi-compatible models, PHP endpoint materialization, sync behavior, and local DB-to-UI proof points.

- [Open M3 UI Generation Pipeline](./openm3_ui_generation_pipeline_2026_06_28.md)
  - Defines the corrected UI-generation path: data model -> component generator element + runtime contract -> Open M3 UI model -> target materialization.
  - Notes that the first two stages are optional because an Open M3 UI model may be authored directly.

## Main Architecture Conclusion

Omi Frame has a powerful but implicit middle layer spread across model annotations, selectors, backend config, generated files, and template patches. Open M3 should make that layer explicit:

```text
data model -> component generator element + runtime contract -> Open M3 UI model -> target materialization
```

The first two stages are optional: a hand-authored Open M3 UI model may go directly to target materialization. This preserves useful Omi capabilities while keeping the Open M3 generator controllable, target-neutral, and easier for AI agents to edit safely.
