"""Real signatures; only remote key/binding retrieval is explicitly test-only."""

from datetime import UTC, datetime
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from fea_backend.errors import BackendError
from fea_backend.infrastructure.identity.oidc import OIDCProvider

ISSUER, AUDIENCE = "https://identity.example", "fea-tests"


@pytest.fixture(scope="module")
def keys():
    return [rsa.generate_private_key(public_exponent=65537, key_size=2048) for _ in range(2)]


def jwk(key, kid="key-1", alg="RS256"):
    cls = jwt.algorithms.RSAAlgorithm if alg == "RS256" else jwt.algorithms.ECAlgorithm
    return {**cls.to_jwk(key.public_key(), as_dict=True), "kid": kid, "alg": alg, "use": "sig"}


def claims(**changes):
    now = int(datetime.now(UTC).timestamp())
    return {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": "external-user",
        "iat": now - 1,
        "exp": now + 60,
        **changes,
    }


class BindingFixture:
    def __init__(self):
        self.user, self.binding = uuid4(), uuid4()

    def resolve(self, issuer, subject):
        return (self.user, self.binding) if (issuer, subject) == (ISSUER, "external-user") else None


def provider(key, alg="RS256"):
    bindings = BindingFixture()
    return OIDCProvider(
        ISSUER,
        AUDIENCE,
        ISSUER + "/jwks",
        bindings,
        fetch=lambda url: {"keys": [jwk(key, alg=alg)]},
    ), bindings


def sign(key, payload=None, **headers):
    return jwt.encode(
        payload or claims(), key, algorithm="RS256", headers={"kid": "key-1", **headers}
    )


def test_real_signature_and_untrusted_identity_claims(keys):
    auth, binding = provider(keys[0])
    result = auth.authenticate(sign(keys[0], claims(user_id=str(uuid4()), tenant_id=str(uuid4()))))
    assert result.principal_id == binding.user
    assert result.identity_binding_id == binding.binding
    assert result.tenant_id is None


@pytest.mark.parametrize(
    "changes",
    [
        {"exp": 1},
        {"iss": "https://other.example"},
        {"aud": "wrong"},
        {"aud": [AUDIENCE]},
        {"sub": "unprovisioned"},
        {"iat": 9999999999},
        {"nbf": 9999999999},
        {"exp": True},
    ],
)
def test_wrong_claims(keys, changes):
    auth, _ = provider(keys[0])
    token = sign(keys[0], claims(**changes))
    with pytest.raises(BackendError) as failure:
        auth.authenticate(token)
    assert failure.value.code == "AUTH_INVALID"
    assert token not in str(failure.value)


@pytest.mark.parametrize("required", ["exp", "iat", "iss", "aud", "sub"])
def test_required_claims(keys, required):
    auth, _ = provider(keys[0])
    payload = claims()
    del payload[required]
    with pytest.raises(BackendError):
        auth.authenticate(sign(keys[0], payload))


def test_wrong_signature_and_none_hmac_algorithms(keys):
    auth, _ = provider(keys[0])
    for token in [
        sign(keys[1]),
        jwt.encode(claims(), "", algorithm="none", headers={"kid": "key-1"}),
        jwt.encode(
            claims(), "test-only-hmac-value" * 4, algorithm="HS256", headers={"kid": "key-1"}
        ),
    ]:
        with pytest.raises(BackendError):
            auth.authenticate(token)


def test_real_es256():
    key = ec.generate_private_key(ec.SECP256R1())
    auth, _ = provider(key, "ES256")
    assert (
        auth.authenticate(
            jwt.encode(claims(), key, algorithm="ES256", headers={"kid": "key-1"})
        ).kind
        == "oidc"
    )


@pytest.mark.parametrize("same_kid", [False, True])
def test_key_rotation(keys, monkeypatch, same_kid):
    import fea_backend.infrastructure.identity.oidc as module

    clock, selected = [0], [0]
    monkeypatch.setattr(module.time, "monotonic", lambda: clock[0])

    def fetch(url):
        assert url == ISSUER + "/jwks"
        kid = "key-1" if same_kid or selected[0] == 0 else "key-2"
        return {"keys": [jwk(keys[selected[0]], kid)]}

    auth = OIDCProvider(ISSUER, AUDIENCE, ISSUER + "/jwks", BindingFixture(), fetch=fetch)
    auth.authenticate(sign(keys[0]))
    selected[0], clock[0] = 1, 2
    auth.authenticate(sign(keys[1], kid="key-1" if same_kid else "key-2"))


@pytest.mark.parametrize(
    "header",
    [
        {"jku": "https://attacker.example"},
        {"x5u": "https://attacker.example"},
        {"crit": ["unknown"]},
    ],
)
def test_token_cannot_select_key_url(keys, header):
    auth, _ = provider(keys[0])
    with pytest.raises(BackendError):
        auth.authenticate(sign(keys[0], **header))


def test_malformed_jwks_and_untrusted_configuration(keys):
    auth = OIDCProvider(
        ISSUER, AUDIENCE, ISSUER + "/jwks", BindingFixture(), fetch=lambda url: {"keys": [None]}
    )
    with pytest.raises(BackendError) as failure:
        auth.authenticate(sign(keys[0]))
    assert failure.value.code == "IDENTITY_UNAVAILABLE"
    with pytest.raises(BackendError):
        OIDCProvider(ISSUER, AUDIENCE, "http://insecure.example/jwks", BindingFixture())
