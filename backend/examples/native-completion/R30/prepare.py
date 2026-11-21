"""Declare the S1 scope and bounded executions before optional integration runs."""
import json
from pathlib import Path

backend = Path(__file__).resolve().parents[3]
root = backend.parent
out = Path(__file__).parent

def module(name):
    return "tests/integration/db/" + name + ".py"

profiles = {}
def add(name, targets, *, browser=False, timeout=300, receipts=()):
    profiles[name] = dict(targets=targets, browser=browser, timeout_seconds=timeout,
                          receipts=list(receipts))

add("core_long", [module(name) for name in (
    "test_http_jobs", "test_workers", "test_sdk", "test_deployment", "test_recovery",
    "test_web_workspace", "test_r22_runtime", "test_runtime_health")], browser=True, timeout=1800)
add("access_queue", [module(name) for name in ("test_security", "test_jobs", "test_artifacts", "test_storage")])
add("lifecycle_publication", [module(name) for name in ("test_publication", "test_lifecycle", "test_r24_lifecycle", "test_r23_scopes")])
add("indexed_results", [module("test_r08_results")])
add("exports_faults", [module("test_r21_exports"), module("test_observability")])
add("extra_recovery", [module("test_r24_recovery"), module("test_proposal_recovery")])
add("validation", [module("test_r06_surface_production")+"::test_r06_unverified_surface_request_never_publishes_success",
                   module("test_r07_production")+"::test_r07_invalid_spatial_and_building_plans_are_located_without_job"])
add("sections_ui", [module("test_r03_sections_browser")], browser=True, receipts=["r03-replay/browser.json"])
add("frames_ui", [module("test_r05_frames_browser")], browser=True,
    receipts=[f"r05-replay/browser-{dimension}d.json" for dimension in (2,3)])
surface = module("test_r06_surfaces_browser")+"::test_r06_real_surface_ui_loads_sampling_refresh_and_frozen_result"
surface_kinds = ("plane-stress", "plane-strain", "membrane", "plate-thin", "shell-thin", "shell-thick", "mixed")
for label, kinds in (("surface_membrane_ui", surface_kinds[:4]), ("surface_bending_ui", surface_kinds[4:])):
    add(label, [surface+f"[{kind}]" for kind in kinds], browser=True,
        receipts=[f"r06-replay/browser-{kind}.json" for kind in kinds])
add("connected_ui", [module("test_r07_connected_browser")], browser=True,
    receipts=[f"r07-replay/browser-{kind}.json" for kind in ("floor", "body", "building")])
add("viewer_ui", [module("test_r09_browser")], browser=True,
    receipts=[f"r09-replay/browser-{kind}-round1.json" for kind in ("beam2d", "building", "plane-stress")])
add("mesh_ui", [module("test_r10_browser")], browser=True,
    receipts=[f"r10-replay/browser-{kind}-round1.json" for kind in ("plane-stress", "shell-thick")])
add("export_ui", [module("test_r21_browser")], browser=True, receipts=["r21-replay/browser-round1.json"])
add("runtime_ui", [module("test_r22_browser")], browser=True, receipts=["r22-replay/browser-round1.json"])
add("restored_ui", [module("test_r24_browser")], browser=True, receipts=["r24-replay/restored-browser.json"])

selected = json.loads((out / "collection-native.json").read_text())["selected"]
def pick(fragment):
    result = [node for node in selected if fragment in node]
    assert result, fragment
    return result

required = {
    "G1-N": [node for node in selected if node.startswith("tests/numerical/") and any(
        word in node for word in ("/frame2d/", "/native3d/", "/shells/", "/plane2d/", "/postprocessing/"))],
    "G1-D": [module("test_storage")+"::test_concurrent_head_cas_has_one_winner_and_no_orphan_revision",
             module("test_jobs")+"::test_real_concurrent_duplicate_submission_has_one_reservation"],
    "G1-S": [module("test_r23_scopes")+"::test_two_tenants_four_projects_native_indexed_export_and_revoked_cache"],
    "G1-L": pick("test_memory_limit_rejects_real_allocation") + pick("test_parent_death_closes_job_and_kills_tree") +
             [module("test_r22_runtime")+"::test_forced_worker_death_two_scheduler_recovery_and_stale_fence"],
    "G1-U": [module("test_r05_frames_browser")+f"::test_r05_frame_ui_parameters_refresh_retry_history_and_cancel[{d}]" for d in (2,3)] +
             [surface+f"[{kind}]" for kind in surface_kinds] +
             [module("test_r07_connected_browser")+f"::test_r07_real_connected_building_ui_and_frozen_result[{kind}]" for kind in ("floor", "body", "building")],
    "G1-R": [module("test_r24_lifecycle")+"::test_gc_preserves_corrupt_durable_export_even_after_source_tombstone",
             module("test_r24_recovery")+"::test_reference_digest_mismatch_preserves_failed_target_and_source",
             module("test_observability")+"::test_trace_joins_real_http_job_and_isolated_worker_without_secrets"],
    "G2-static": [module("test_r10_browser")+f"::test_real_mesh_edit_preview_history_approval_worker_and_probe[{kind}]" for kind in ("plane-stress", "shell-thick")],
}
receipts = {name+":"+str(i):"backend/examples/native-completion/R30/"+receipt
            for name, spec in profiles.items() for i, receipt in enumerate(spec["receipts"])}
profile = dict(
    version="fea-milestone-profile/1", milestone="S1-Windows-local-static", platform="win32", deployment="local",
    engines=["native-2d", "native-3d", "native-plane-2d", "native-shell-3d", "native-connected-3d"],
    analyses=["linear_static"], required_nodes=required, required_profiles=["ordinary", *profiles], browser_receipts=receipts,
    wheel="backend/.tools/native-completion-r24/fea_backend-0.1.0-py3-none-any.whl",
    capabilities=dict(
        frames="2D/3D EB; explicit sourced 3D Timoshenko shear areas, axes, releases, offsets, rigid ends and stiffness bases",
        surfaces="matching Cartesian plane stress/strain, membrane, Adini thin plate/shell, MITC4 thick shell and selected frame/shell mixes",
        connections="explicit supported spatial Equal/XY diaphragm/rigid Body and selected story/pier definitions",
        meshes="bounded Cartesian plate/wall/boundary-member and rectangular-opening preview/approval in the selected 2D/3D UI drills",
        materials="linear elastic isotropic; supplied section properties, no guessed J or shear area",
        loads="selected nodal/member loads, selfweight/prescribed support displacement, surface traction/normal pressure; linear combinations/envelopes",
        outputs="frozen SI float64 fields, indexed NPY packs, scoped binary/JSON slices, exact probes and durable CSV/JSON",
    ),
    limits=dict(qualification="small synthetic software verification only; no engineering-scale or throughput SLA",
                admission_default_dofs=50000, admission_default_wall_seconds=120, admission_default_memory_mib=2048,
                worker_processes=1, blas_threads=1, query_rows=1000, binary_page_bytes=524288,
                report_rows=100000, report_bytes=16777216, backup_objects=10000, backup_combined_bytes=17179869184,
                policy="existing server/adapter limits remain authoritative; admission caps are not validated scale claims"),
    step_traceability={"R01":"M00-M03", "R02":"M01/M08-M11/M14/M18", "R03":"M03/M24",
        "R04":"M02/M07/M08/M16", "R05":"M08-M11/M14-M16", "R06":"M20/M23", "R07":"M22-M24",
        "R08":"M12/M15/M35", "R09":"M16/M35", "R10":"M21/M23", "R21":"M13/M35",
        "R22":"M14/M17", "R23":"M18", "R24":"M36"},
    excluded=["vendor execution/comparison", "actual Linux isolation/install/recovery", "clean VM/remote CI",
              "cloud/TLS/OIDC/S3 deployment and real Supabase/user-data cutover", "engineering-scale/SLA/indefinite soak",
              "production modal/spectrum/history/second-order/nonlinear", "agent/study/optimization/design-code/drawing domains",
              "unselected geometry/material/constraint combinations and target-specific deployment", "full G1 and user acceptance"],
)
for filename,value in (("profile.json",profile),("profiles-config.json",profiles)):
    path=out/filename
    assert not path.exists(), path
    path.write_text(json.dumps(value,indent=2)+"\n",encoding="utf-8")
print(json.dumps(dict(profiles=len(profiles),browser_receipts=len(receipts),engines=len(profile["engines"]))))
