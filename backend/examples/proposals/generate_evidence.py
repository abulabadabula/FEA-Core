"""Aggregate executed M19 evidence; never copy credentials, configurations or raw logs."""

import argparse
import hashlib
import json
import platform
import runpy
import subprocess
from pathlib import Path
from xml.etree import ElementTree

from pydantic import TypeAdapter

from fea_backend.application.model_commands.commands import changes, execute
from fea_backend.application.model_commands.templates import geometry
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.proposals import FrameTemplate, ModelCommand, ProposalRequest
from fea_backend.domain.serialization import content_hash
from fea_backend.postprocessing.version import implementation_hash

ROOT = Path(__file__).resolve().parents[2]


def digest(path):
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--pytest-dir", type=Path, required=True)
    parser.add_argument("--runtime-python", type=Path, required=True)
    args = parser.parse_args()
    directory = args.run_dir.resolve()
    assert directory.is_relative_to(ROOT / ".pg-test")
    runtime = json.loads((directory / "result.json").read_text("utf-8"))
    assert runtime["exit_code"] == 0 and not runtime["timed_out"]
    assert runtime["stopped_after_tests"]
    gate = runpy.run_path(str(ROOT / "scripts/check_release.py"))
    ordinary, database = ROOT / ".pytest_cache/m19-ordinary.xml", directory / "pytest.xml"
    value = gate["build_report"](ordinary, database, windows=True, browser=True)
    assert value["checks"]["ordinary"]["tests"] == 666
    assert value["checks"]["database"]["tests"] == 238
    value["m19_checks"] = {
        "ordinary": gate["check_junit"](
            ordinary,
            {
                "typed_commands_and_geometry": {
                    "test_two_storey_three_span_template_has_independent_counts_axes_and_units[2-12-14]",
                    "test_two_storey_three_span_template_has_independent_counts_axes_and_units[3-24-36]",
                    "test_typed_commands_reject_code_system_fields_and_missing_preconditions",
                    "test_moving_supported_node_requires_protected_domain_and_precondition",
                    "test_section_reassignment_cannot_bypass_protected_materials",
                    "test_self_weight_review_does_not_silently_remove_contributions",
                }
            },
        ),
        "database": gate["check_junit"](
            database,
            {
                "proposal_transactions": {
                    "test_model_command_caps_fail_closed_without_required_grants",
                    "test_proposal_preview_is_immutable_and_apply_replay_preserves_source_refs",
                    "test_proposal_cross_tenant_project_and_missing_etag_are_rejected",
                    "test_proposal_concurrent_duplicate_commits_one_revision",
                    "test_different_proposals_cannot_overwrite_concurrent_head",
                    "test_failed_apply_rolls_back_revision_head_and_receipt",
                    "test_invalid_batch_never_publishes_partial_commands",
                    "test_protected_edits_require_current_manage_authority",
                    "test_revision_undo_redo_creates_history_and_never_loses_loads",
                    "test_membership_revocation_after_preview_prevents_application",
                    "test_proposal_database_rows_are_append_only",
                    "test_parameter_template_updates_real_revision_and_preserves_library[2]",
                    "test_parameter_template_updates_real_revision_and_preserves_library[3]",
                    "test_legacy_0010_backup_upgrades_only_isolated_target_and_accepts_proposals",
                }
            },
        ),
    }
    for name, path in (("ordinary", ordinary), ("database", database)):
        value["checks"][name]["elapsed_seconds"] = sum(
            float(item.attrib["time"]) for item in ElementTree.parse(path).iter("testsuite")
        )
        value["checks"][name]["elapsed_seconds_source"] = "JUnit testsuite.time"
    assert all(
        runtime["test_totals"][key] == value["checks"]["database"][key]
        for key in ("tests", "failures", "errors", "skipped")
    )
    installed = {
        name: json.loads((ROOT / f".pytest_cache/m19-installed-{name}.json").read_text("utf-8-sig"))
        for name in ("base", "full")
    }
    for receipt in installed.values():
        assert receipt["installed_sources_equal"] == 156
        assert receipt["packaged_migration_head"] == "0011_model_proposals"
        assert receipt["packaged_migrations_without_checkout"] and receipt["isolated_native_child"]
    metadata = json.loads(
        subprocess.check_output(
            [
                str(args.runtime_python),
                "-c",
                "import json,sys; from pathlib import Path; "
                "from importlib.metadata import distribution; "
                "d=distribution('fea-backend'); f=list(d.files); s=Path(sys.argv[1]); "
                "installed=d.locate_file('fea_backend'); "
                "print(json.dumps(dict(editable=json.loads(d.read_text('direct_url.json'))"
                "['dir_info'].get('editable',False), "
                "source_files_equal=sum(p.read_bytes()==(installed/p.relative_to(s)).read_bytes() "
                "for p in s.rglob('*.py')), "
                "test_files=sum(str(p).startswith('tests/') for p in f), "
                "bytecode_files=sum(str(p).endswith('.pyc') for p in f), "
                "pynite=distribution('pynitefea').version)))",
                str(ROOT / "src/fea_backend"),
            ],
            text=True,
        )
    )
    assert metadata == dict(
        editable=False, source_files_equal=156, test_files=0, bytecode_files=0, pynite="3.2.0"
    )
    historical = json.loads((ROOT / "examples/recovery/acceptance.json").read_text("utf-8"))
    kernel = digest(ROOT / "src/fea_backend/solvers/pynite_adapter/engine.py")
    postprocessor = implementation_hash()
    assert kernel == historical["pynite_kernel_hash"]
    assert postprocessor == historical["postprocessor_implementation_hash"]
    source = ROOT / "src/fea_backend"
    baseline = ROOT / ".venv-m36-installed/Lib/site-packages/fea_backend"
    numerical = [
        p
        for folder in ("solvers", "preprocessing", "postprocessing")
        for p in (source / folder).rglob("*.py")
    ]
    assert len(numerical) == 27 and all(
        p.read_bytes() == (baseline / p.relative_to(source)).read_bytes() for p in numerical
    )
    proposals = [
        json.loads(p.read_text("utf-8")) for p in args.pytest_dir.rglob("proposal-acceptance.json")
    ]
    templates = [
        json.loads(p.read_text("utf-8"))
        for p in args.pytest_dir.rglob("template-acceptance-*.json")
    ]
    legacy = [
        json.loads(p.read_text("utf-8"))
        for p in args.pytest_dir.rglob("legacy-proposal-recovery.json")
    ]
    assert len(proposals) == len(legacy) == 1
    assert sorted(p["dimension"] for p in templates) == [2, 3]
    assert proposals[0]["idempotent_replay"] and proposals[0]["preview_head_unchanged"]
    assert all(p["library_preserved"] and p["source_revision_unchanged"] for p in templates)
    assert (
        legacy[0]["source_schema"] == "0010_lifecycle"
        and legacy[0]["target_schema"] == "0011_model_proposals"
    )
    assert legacy[0]["source_and_archive_unchanged"] and legacy[0]["proposal_applied"]
    observations = []
    for dimension, expected_nodes, expected_frames in ((2, 12, 14), (3, 24, 36)):
        spec = FrameTemplate(
            joint_policy="shared-node-rigid",
            dimension=dimension,
            prefix="grid",
            length_unit="m",
            spans_x=(4.0, 5.0, 6.0),
            spans_y=(7.0,) if dimension == 3 else (),
            storey_heights=(3.0, 4.0),
            origin=(10.0, 20.0, 0.0),
            beam_section_id="sec:1",
            column_section_id="sec:1",
            parameter_source="Explicit synthetic geometry fixture",
        )
        nodes, frames = geometry(spec)
        mm = spec.model_copy(
            update={
                "length_unit": "mm",
                "spans_x": (4000.0, 5000.0, 6000.0),
                "spans_y": (7000.0,) if dimension == 3 else (),
                "storey_heights": (3000.0, 4000.0),
                "origin": (10000.0, 20000.0, 0.0),
            }
        )
        assert geometry(mm) == (nodes, frames)
        assert len(nodes) == expected_nodes and len(frames) == expected_frames
        observations.append(
            dict(
                parameters=spec.model_dump(mode="json"),
                nodes=len(nodes),
                frames=len(frames),
                mm_geometry_equal=True,
            )
        )
    base = CanonicalModel.model_validate_json(
        (ROOT / "examples/canonical/cantilever.json").read_bytes()
    )
    command = TypeAdapter(ModelCommand).validate_python(
        {
            "op": "MoveNode",
            "node_id": "node:2",
            "expected_coordinates": [3.0, 0.0, 0.0],
            "coordinates": [4.0, 0.0, 0.0],
        }
    )
    candidate = execute(base, (command,))
    assert content_hash(candidate) == proposals[0]["candidate_hash"]
    request = ProposalRequest(
        base_revision_id="00000000-0000-0000-0000-000000000008",
        expected_head_etag='"branch:00000000-0000-0000-0000-000000000009:1"',
        commands=(command,),
    )
    output = ROOT / "examples/proposals"
    (output / "move-node.request.json").write_text(
        request.model_dump_json(indent=2) + "\n", "utf-8"
    )
    (output / "move-node.diff.json").write_text(
        json.dumps([v.model_dump(mode="json") for v in changes(base, candidate)], indent=2) + "\n",
        "utf-8",
    )
    (output / "geometry.json").write_text(json.dumps(observations, indent=2) + "\n", "utf-8")
    previous_helpers = runpy.run_path(str(ROOT / "examples/recovery/generate_evidence.py"))
    value.update(
        module="M19",
        module_status="READY_FOR_REVIEW",
        platform=platform.system(),
        python=platform.python_version(),
        postgres=runtime["runtime"],
        source_file_count=156,
        schema_count=124,
        http_path_count=40,
        web_type_count=159,
        database_stopped_after_tests=True,
        installed_wheel_checks=installed,
        installed_runtime_metadata=metadata,
        unchanged_numerical_sources=27,
        pynite_kernel_hash=kernel,
        postprocessor_implementation_hash=postprocessor,
        proposal_cases=proposals,
        template_cases=templates,
        legacy_recovery=legacy,
        geometry_observations=observations,
        frontend_checks=previous_helpers["node_receipt"](
            ROOT / ".pytest_cache/m19-frontend.log", 70
        ),
        api_example_checks=previous_helpers["node_receipt"](
            ROOT / ".pytest_cache/m19-api-example.log", 5
        ),
        migration_hash=digest(ROOT / "migrations/versions/0011_model_proposals.py"),
        openapi_hash=digest(ROOT / "contracts/openapi.json"),
        lock_hash=digest(ROOT / "uv.lock"),
        test_harness_hash=digest(ROOT / "scripts/run_postgres_tests.py"),
        frontend_build_hashes={
            p.relative_to(ROOT.parent / "frontend/dist").as_posix(): digest(p)
            for p in sorted((ROOT.parent / "frontend/dist").rglob("*"))
            if p.is_file()
        },
        local_database_receipt=(directory / "result.json").relative_to(ROOT).as_posix(),
        ci_remote_run=False,
        evidence_uploaded=False,
        g2_release_allowed=False,
        scope=(
            "Windows local finite commands, orthogonal frames, "
            "deterministic rule review and version-based restore"
        ),
        unverified=[
            "Linux/cloud runtime",
            "M29/M30 integration",
            "broader commands/templates/automatic engineering repair",
            "large-data performance",
            "remaining G1/G2 project gates",
        ],
        known_runtime_observation=(
            "Prior M36 Windows native access violation remains unconfirmed; "
            "no claim that successful acceptance fixes it."
        ),
    )
    assert len(list((ROOT / "contracts").glob("*.schema.json"))) == 124
    assert len(json.loads((ROOT / "contracts/openapi.json").read_text())["paths"]) == 40
    (output / "acceptance.json").write_text(json.dumps(value, indent=2) + "\n", "utf-8")
    print(
        json.dumps(
            {
                "checks": value["checks"],
                "module_status": value["module_status"],
                "source_tree_hash": value["source_tree_hash"],
            }
        )
    )


if __name__ == "__main__":
    main()
