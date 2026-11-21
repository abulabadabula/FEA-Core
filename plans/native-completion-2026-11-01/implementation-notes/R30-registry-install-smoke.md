# R30 fresh public-registry installation smoke

2026-11-16. **PASSED on the existing Windows host. A clean OS/VM was not tested.**

The new runtime is `backend/.tools/registry-smoke-2026-11-16-a/runtime`. Python3.12
created it without pip or system site-packages. The existing host's pip was used
only as an installer targeting that new interpreter. It installed all33 released
base+SDK pins from explicit public PyPI with cache disabled, hashes required and
binary wheels only, followed by the reviewed noneditable application wheel with
dependency resolution disabled. No dependency site-packages were copied. All
reported dependency downloads identify `files.pythonhosted.org` with SHA256.
The release wheel, requirements and frontend ZIP retained their reviewed hashes.

The installed-only audit verified34 distributions,386 application sources,
416 packaged resources, head `0027_material_static_diagnostics` and4,981 installed
RECORD-hashed files. No editable/source overlay, extra dev/vendor distribution or
vendor import was accepted. The shared audit's compatibility metadata filename
`dependency-seed.json` describes fresh registry downloads; it does not indicate
dependency copying in this run.

One actual installed services case passed **82.49s**:
`test_r22_runtime.py::test_installed_native_init_doctor_services_and_restart[3]`.
It initialized a new temporary database with packaged migrations/restricted roles,
ran actual installed API/worker/two scheduler processes, completed native3D jobs
through the SDK, observed unavailable/ready states across worker restart, and
passed service-aware doctor checks. The independent cantilever UY expectation is
−0.005625m; actual value is −0.005625000000000001m. Logs exclude bearer/DB secrets.
Services stopped and the owned disposable PostgreSQL database data was removed.

The frontend ZIP safely extracted to a new directory; all nine files match the
current reviewed local dist byte-for-byte. No new browser/full native/frontend
suite was run. Existing component/browser evidence retains its original scope.

The UTF-8 PyPI metadata initially failed an auxiliary Windows-default-codec read;
the audit consequently refused a missing wheel input. The audit helper now reads
UTF-8 and prepares its compatibility metadata itself. An initial receipt copy also
used a duplicated backend path; it was corrected before sealing. Neither setup
error was an application defect or required repeating installation/runtime tests.
Original setup code and correction history remain alongside the receipts.

The sealed result is
`backend/examples/native-completion/R30/registry-smoke-2026-11-16-a/smoke.json`.
It hashes installation commands/logs/PyPI reports, installed audit, frontend
extraction, actual service evidence, native/JUnit/runner and relevant audit tools.
Service receipts are in the adjacent `registry-services-2026-11-16-a` directory.

No application/numerical/schema/lock/frontend change, main-runtime update, user DB
migration, deployment, commit or push occurred. Earlier S2/S3/spectrum declarations
and review packages are unchanged. Full G1 and overall R30 remain PARTIAL.

This is a fresh dependency installation on an existing host using its Python,
Windows prerequisites and PostgreSQL17 binaries. It does not establish clean-OS
prerequisite provisioning, a clean VM, another machine, Linux/cloud or user cutover.
The next dependent step requires an identified Windows VM/separate test machine
and its connection/prerequisite details; no target is guessed or created.

## User-confirmed closeout

The user confirmed that no separate VM/test machine is available and requested
wrap-up. Clean-OS qualification is **BLOCKED / NOT_RUN** for that reason; it is
excluded from passing evidence. No target selection or connection details are
pending in this task. The Windows-host fresh-registry installation, installed
byte/RECORD audit, dependency check, frontend extraction and real services/restart
smoke passed. Full G1 remains closed. Resume clean-OS work only when a separate
target becomes available. Machine-readable status: `clean-os-status.json` beside
the current-host `smoke.json`.
