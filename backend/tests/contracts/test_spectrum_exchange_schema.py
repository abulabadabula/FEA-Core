"""The streamed JSON file advertises its real object schema and statistical semantics."""

from fea_backend.api.app import create_app


def test_exchange_openapi_resolves_to_typed_statistical_object():
    schema = create_app().openapi()
    response = schema["paths"]["/api/v1/projects/{project_id}/spectrum-jobs/{job_id}/exchange"][
        "get"
    ]["responses"]["200"]["content"]["application/json"]["schema"]
    assert response["$ref"] == "#/components/schemas/SpectrumExchange"
    definitions = schema["components"]["schemas"]
    assert set(definitions["SpectrumExchange"]["properties"]) == {
        "schema_version",
        "metadata",
        "receipt",
    }
    assert (
        definitions["SpectrumExportMetadata"]["properties"]["simultaneous_signed_vector"]["const"]
        is False
    )
