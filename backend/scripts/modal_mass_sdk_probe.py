"""Installed SDK read used by the real browser acceptance, before tombstoning."""

import json
import os
import sys
from pathlib import Path
from uuid import UUID

import fea_backend
from fea_backend.domain.modal import ModalContributionQuery, ModalShapeQuery
from fea_backend.sdk import FEAClient

origin, project, result, mode = sys.argv[1:]
package = Path(fea_backend.__file__).resolve()
assert "site-packages" in package.parts
with FEAClient(origin, os.environ["FEA_BROWSER_TOKEN"]) as sdk:
    overview = sdk.modal_summary(UUID(project), UUID(result))
    rows, offset = [], 0
    for _ in range(6):
        page = sdk.modal_shapes(
            UUID(project), UUID(result), ModalShapeQuery(mode_id=mode, offset=offset, limit=1000)
        )
        assert not page.shape_is_physical_displacement
        rows.extend(row.model_dump(mode="json") for row in page.rows)
        offset = page.next_offset
        if offset is None:
            break
    assert offset is None and len(rows) == overview.provenance.summary.physical_dofs
    context = sdk.modal_context(UUID(project), UUID(result))
    contributions, offset = [], 0
    for _ in range(10):
        trace = sdk.modal_contributions(
            UUID(project), UUID(result), ModalContributionQuery(offset=offset, limit=100)
        )
        assert trace.context == context
        contributions.extend(row.model_dump(mode="json") for row in trace.rows)
        offset = trace.next_offset
        if offset is None:
            break
    assert offset is None and len(contributions) == context.mass.contribution_count
    print(
        json.dumps(
            dict(
                result_id=result,
                mode_id=mode,
                rows=rows,
                package=str(package),
                geometry=sdk.modal_geometry(UUID(project), UUID(result)).model_dump(mode="json"),
                context=context.model_dump(mode="json"),
                contributions=contributions,
            )
        )
    )
