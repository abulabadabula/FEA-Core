# Static result viewer (R09)

The existing 2D and 3D workspaces show native static results through the shared
Save & Analyze panel. Restore a server job or use a completed analysis, then choose
the visualization mode, frozen case, field and component. The source model can
continue to have a different geometry: the view always uses the selected job's
immutable revision and the returned source/FE identifiers and coordinates.

## Values and display

Deformation uses actual nodal translations and returned member-displacement
samples. Member-local translations are transformed through their frozen local
axes. Select the full translation vector or one global component. A vector is
unavailable if a required component is missing; an unavailable direction is never
manufactured as a solved zero. The 2D canvas projects XY; the 3D viewport uses the
existing camera and orbit controls. Display scale changes drawing coordinates only.

Member diagrams retain the original component sign and units. The user explicitly
selects frozen local y or z as the positive diagram ordinate. The automatic
ordinate factor is `0.15 * source_span / max_abs_loaded_value * display_scale / 100`,
in metres per field unit. Straight segments join returned stations within the
same case/source/analysis-element/subsegment. They do not bridge FE subdivisions
or recover a new continuous polynomial. Both sides of a discontinuity remain
separate probe targets.

Surface visualization is an unsmoothed integration-point color cloud on the frozen
source wireframe. It uses returned coordinates, local tensor components and the
explicit top/bottom stress side. It does not average across elements or materials,
extrude a guessed stress-layer coordinate, or create a nodal stress contour.
Probe-local x/y/z-or-normal axes can be inspected numerically and are drawn in
red/green/blue. The color range describes the loaded case/component/side/subset.

The gray source wireframe, deformation points, sampled curves and surface points
have distinct roles. Missing coordinates do not become an origin point. Legacy
rows lacking usable geometry remain readable in the existing table/probe path.
Source-entity selection narrows nodal queries to the selected node or the frozen
element's endpoint/boundary nodes and narrows member/surface queries to its source ID.
This is a sample viewer, not a reconstructed deformed shell/solid mesh.

## Exact probes and controls

Picking or keyboard-activating a sample issues a fresh authorized query for its
case, field, source/analysis/mesh identity and station or integration point. The
result is matched to the complete returned sampling identity, including side and
subsegment. Probes show round-trip float64 precision, explicit n/a values, SI
coordinates, units, source/FE mapping, local axes and frozen result provenance.
The existing result table also provides an exact-probe action.

The server's frozen min/max controls retain their controlling case and location.
The panel states their `extrema_basis`: member polynomial candidates, sampled
values and raw integration points have different scopes. Selecting a control
requeries its actual row. A display polyline or point color is not a design-code
check or a new global extremum calculation.

All engineering values remain JavaScript float64 numbers from the existing bounded
JSON/binary query. Three.js float32 buffers are disposable display copies; probes
never read those buffers. The binary codec, private authorization, immutable
checksums and conditional-cache validation remain the R08 protocol.

## Loading and lifecycle

The view clears before a new case, field, entity, side or job is loaded. Identity,
project, job, result and frozen revision bind each load. AbortControllers and
generation checks prevent late responses from restoring a cancelled or older view.
Display-only scale/ordinate changes reuse the original float64 samples.

Unauthorized or tombstoned results clear the scene and exact probe and show the
actual error code. There is no persistent result cache or new server artifact:
the existing result/fields ownership, tombstone, GC and backup graph is unchanged.

Each page uses the existing 512 KiB/1000-row server ceiling; the viewer requests
200 rows and caps each complete load at 4000 rows, 2 MiB of decoded page wire
weight and 32 pages. Source display geometry is limited to 10000 nodes and 20000
elements; a selected boundary-node query is limited to 256 IDs. There is a 15-second
page/scan-start policy and a 20-second overall viewer deadline. Invalid scales or
unrepresentable display coordinates are rejected. These are functional bounds,
not an engineering-scale performance promise.

Receipts record received/decoded bytes, decode-plus-validation time, initial
geometry-build time and total loading time on actual local static models. Browser
tests use real PostgreSQL, native worker CLI and isolated numerical processes,
SDK float64 comparisons, and delayed genuine responses for cancellation races.
Screenshots provide visual QA only.

Modal, spectrum and time-history visualization, cross-element smoothing, filled
stress contours, asynchronous exports and large engineering-model performance
are outside this step. R02 reliability limitations and untested Linux/cloud
runtime boundaries remain open.
