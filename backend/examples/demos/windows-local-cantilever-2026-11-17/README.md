# Synthetic Windows/local cantilever demo

**Software demonstration only.** These inputs reuse the verified R05/R14 fixtures;
they are not a real engineering project or engineering defaults. Files are prepared
and importer-validated. This handoff starts no services and performs no new solve.
Real-model acceptance remains pending; clean-OS testing remains blocked as agreed.

## Files

- `SYNTHETIC-cantilever-fea3d.json`: importable 3D project, including saved modal
  inputs and the saved `EQ:1` spectrum definition. It contains no trusted results,
  account credentials or saved server job IDs.
- `modal-input.json`: the explicit typed modal inputs, in SI units.
- `spectrum-settings.json`: the response-spectrum settings for the workflow editor.
- `analytical-reference.json`: elementary analytical references, not a result receipt.
- `manifest.json`: input/reference provenance and SHA256 values.

## Synthetic inputs and references

The model is a fully fixed 3m prismatic cantilever with a 1000kg concentrated tip
mass, no element self-mass for modal analysis, E=200GPa, A=.01m²,
Iy=4e-6m⁴, Iz=8e-6m⁴ and an explicitly sourced synthetic torsion constant.
The existing project's library/load display conventions remain unchanged; the
modal mass and spectrum scale are SI. Its static BEND_Y case uses−1kN at the tip.

| Quantity | Analytical reference |
| --- | ---: |
| Modal frequencies, ascending | 1.500527193595177, 2.122065907891938, 129.94946687227934 Hz |
| Static case2 tip UY, if selected separately | −0.005625m |
| Spectrum UY translation peak | 0.01125m |
| Spectrum base FY peak magnitude | 2000N |
| Spectrum base MZ peak magnitude | 6000Nm |

The spectrum is constant dimensionless pseudo-acceleration 1 for periods 0–100s,
scaled by 2m/s², damping 5%, UY excitation, CQC modal combination and SRSS direction
combination. Do not multiply by gravity again. These simple references follow
k=3EI/L³ or EA/L, f=sqrt(k/m)/(2π), F=m×scale×Sa, u=F/k and M=FL.
Uncoupled axes and a translation-only tip mass are essential assumptions.

Spectrum peaks are unsigned and nonsimultaneous. They are not a signed equilibrium
vector or a deformed shape, and nodal peaks cannot be subtracted for story drift.
A modal shape is normalized modal data, not an actual displacement response.

## Short manual walkthrough

Use a reviewed, isolated local test installation with an empty test project and
the native modal worker enabled. The existing
[runtime runbook](../../../docs/runtime.md) describes setup; this demo does not
create an installation or change the user's main database/runtime.

1. Open the 3D FEA workspace and import `SYNTHETIC-cantilever-fea3d.json` through
   Import JSON. Inspect the 3m member, fixed root, tip node and section properties.
2. Open Tools → Save & Analyze. Select Modal and confirm the saved 1000kg mass at
   `node:2` and three requested modes. Save the revision, review the analysis plan
   and submit it. Confirm the published frequency table against the references.
3. In the response-spectrum workflow, load the saved `EQ:1` definition or paste
   `spectrum-settings.json`. Review its dependency against the published modal
   result, then submit the spectrum job. No modal/job result is preloaded here.
4. Inspect the statistical peak table and UY nodal-sample map. Check the tip 0.01125m
   peak and base FY 2000N/MZ 6000Nm magnitudes, respecting displayed units
   (2kN = 2000N, 6kNm = 6000Nm). Download the spectrum CSV and inspect
   its frozen source, direction, scale, CQC/SRSS and nonsimultaneous metadata.
5. Edit the tip mass to confirm the old reviewed plan/results become stale; undo
   the edit or restore 1000kg before using the original references again. Save,
   reload and export the project to inspect retained inputs.

Compare full values using the analytical reference file, not rounded map colors.
Existing reference evidence uses the original fixture's comparison criteria; this
demo supplies no acceptance tolerance for a future real engineering model.

## Verification and next input

The production importer accepted this project and retained its explicit modal and
spectrum inputs. Derived frequency/base-FY/tip-peak references match the existing
[qualified browser receipt](../../native-completion/R14/browser-map-2026-11-16-a/browser-spectrum.json).
No new numerical, PostgreSQL, frontend or browser suite was run. Import validation
and reference comparison do not claim that this newly packaged file was manually
run in the UI or that user acceptance has occurred.

Record any feedback separately, then use the
[acceptance worksheet](../../../docs/release/user-acceptance-handoff.md) when a real
model is available. Provide its workspace file path, intended analysis and expected
or reference results. Full G1, deployment and clean-OS status remain unchanged.
