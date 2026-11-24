# Frontend GUI conventions

Preserve the shared editor layout and styling across PDF, 2D FEA and 3D FEA.

- The left panel displays and edits selected-entity properties and contains modeling input/workflow controls.
- The right Structure tab lists entities through the shared TreeView components.
- The right Properties tab contains only the material and section library. Never put selected-entity property editors there.
- Selecting an entity in the canvas or tree updates the left panel and opens it when collapsed. Inspect and double-click target the left panel without switching the right tab to Properties.
- Vary module tools, object categories and property fields within this common layout. Reuse the existing panels, TreeView, viewport and statusbar conventions.

- FEA menus and the toolbar must use the shared FEAChrome/menuConfig components, driven by the module flag and workspace command adapters. Extend this configuration instead of duplicating module toolbars.
- Draw menus contain only geometry tools. Closing/finishing/cancelling a drawing sequence belongs to canvas events, not menu commands.
- Keep Select, Undo, Redo, Check model, left/right panel visibility, Import JSON and Export JSON in the modeling-tools group. Place Preprocessing, Postprocessing and the displayed load-pattern selector in this same shared toolbar row. Use English UI labels and tooltips. On smaller screens keep a single horizontally scrollable row, with compact icon buttons and accessible names; put other commands in menus or left inputs.
- Keep a visible Back to Start button in the shared FEA header for both 2D and 3D, wired to file.back. Keep the File menu entry as well; menu access must not replace the visible button.
- Keep a visible English Back to Projects button in the project launcher, PDF header and shared 2D/3D header. Navigate directly to /projects without reloading the app so the session list cache is preserved; respect unapplied object-edit navigation guards in FEA. Back to Start still returns to the module launcher within the current project.
- Entering a project from its directory always starts at the PDF / 2D FEA / 3D FEA launcher. Scope its mounted editor to identity, tenant, provider and project; never mount a previous project's active workspace before resetting the global module state.
- Offer Open Server Model in both FEA File menus and on cloud module entry. Read models in manual pages of 25, then the chosen branch/head revision; never poll, auto-submit or auto-save on load. Validate source hash and project/model/branch/dimension binding. Explicitly confirm replacing the workspace and keep one bounded local backup, including the 3D property library. Retain the loaded branch ETag for subsequent Save revision, and block replacement while an operation/task or batch recovery is unresolved.
- New model data must remain compatible with older geometry-only projects; validate references and include additions in save, import/export and undo/redo.

- Frame and area/shell drawing must only consume existing node IDs, never create nodes on blank canvas clicks. Among Draw commands, only Node creates nodes; explicit Edit Multiple/Split Frame operations may create nodes from validated parameters.
- Share Edit Move, Multiple (translated additional copies), Split Frame and Combine Frame between 2D/3D through geometryEditing and GeometryEditPanel. Select targets first, enter parameters on the left, validate atomically and commit one undo step. Explicit new entity selection cancels the edit and restores inspection; Escape/Cancel discards inputs.
- Preserve material/section references and load intensity through geometry edits. Split preserves outer end releases and expands frame group membership. Combine requires one compatible collinear chain and must reject loss of intermediate restraints, loads, releases, attachments or explicit references. Multiple reuses coincident nodes, offers optional load/restraint copying, and does not duplicate groups or named constraints.
- Frames draw continuously: retain each completed member's end node as the next start. Right-click terminates the active Draw command.
- Enter closes a valid area/shell with its first node and exits Draw. Right-click cancels an unfinished area/shell; it must not commit it. Share these event rules across 2D and 3D.

- Remember the last Draw tool in each FEA workspace. A stationary right-click exits an active Draw command; another right-click while idle repeats the last Draw tool with an empty node sequence. Right-drag panning must not repeat a command.

- In 3D Draw Node, show coordinate entry without the selected-entity inspector. Creating a node does not select it. Explicitly picking an existing entity exits Draw Node and shows its properties in the left panel.

- Use the shared EntityProperties layout for 2D and 3D selected nodes, frames and area/shell elements: entity label first, compact endpoint rows, object-owned restraints/releases, material/section assignments and direct loads (omit inapplicable groups). Show summaries by default and enter one explicit edit at a time. Frame endpoints never list node restraints. Library constants are read-only in object inspectors; only type assignments may change there. Shell section edits belong in the library. Keep editable fields and Apply Properties consistent.
- Keep a single destructive Delete selected action at the bottom of the whole object inspector. Field editors contain only their apply/cancel controls. Show brief material and section values directly beneath their names, without disclosure controls.
- FEA coordinate-unit and general drawing settings belong in menus, not the entity panel. Geometry remains stored in canonical metres; changing display units must not alter the model.
- The 3D left panel uses a single continuous scroll area. Do not cap the inspector at a percentage height or reserve an empty lower workflow pane. Keep workflow components mounted for command effects, but hide idle Draw controls.

- PDF must retain a visible Back to Start button. Returning hides the PDF workspace without unloading its document; the launcher offers Resume PDF. FEA Back to Start also shows the launcher when a PDF is loaded.
- Keep 2D grid snapping independent of PDF snapping. Draw Node previews and clicks use the same 0.5 m grid/origin; Frame/Area still pick existing nodes only.
- 2D areas use faint grey fill when idle and the previous pale green fill when selected. Single-direction supports use a triangle and two rollers, oriented to the free translation axis.
- Initial 2D/3D module entry buttons have blue hover/focus feedback.

- Explicit canvas/tree entity selection and Inspect exit Assign and show the selected entity's properties (or a multi-selection summary) on the left. Assign applies to the selection that exists when its menu command is opened; it must not latch onto later picks. Return to Assign explicitly after selecting new targets. Preserve node-picking behavior within active Frame/Area/Shell drawing commands.

- If collapsing a panel unmounts workflow controls, consume drawing events once across remounts. Stale cancel/commit events must not clear a newly selected entity or recreate geometry; stale Assign commands must not reopen during inspection.

- 2D Area and 3D Shell surfaces share surfaceStyle: faint grey at 25% opacity by default, pale green at 60% when selected, with grey/green boundaries. Keep both renderers on the same palette.

- 2D/3D Frame styling shares frameStyle (blue, orange when selected, width 3). Section assignment remains visible in properties/tree rather than changing line color.
- 3D supports derive their symbol from actual global DOFs: six restrained DOFs = fixed block/hatching; one restrained translation without rotation restraints = oriented planar slide with rollers; all three translations only = pinned. Keep linear sliding and partial rotational restraints distinct; symbols do not alter data.

- FEA loads display separate nonzero global-axis components, not a normalized resultant. Include signed numeric values and real force/moment/intensity units. Show nodal moments as right-hand-rule arcs. Group component labels with leaders, preserve their legibility in 3D views, and keep the display non-selectable/non-mutating. Arrow length is schematic rather than a magnitude scale.

- Render static result graphs on the original 2D/3D model canvas; result dialogs contain controls, tables and exports only. Default deformation display uses automatic scaling (maximum drawn displacement = 12% of the saved model bounding-box diagonal), with explicit manual and 1:1 options. Display scaling must never modify cached engineering values; show the actual multiplier and refit the canvas when display scale changes.

- Keep the project directory in session memory only, scoped to the active identity and provider/tenant. Reuse it immediately on return, revalidate after 60 seconds only on entry or explicit refresh, and coalesce in-flight requests. Confirmed mutations update the cache; logout/identity changes clear it and fence late responses. Do not add polling, persistence, or cache-based authorization.
