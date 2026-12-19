"""One verifier per single-process, single-event-loop example server."""
import hmac
import time
from urllib.parse import urlsplit

import httpx2 as httpx
import jwt
from pydantic import BaseModel, ConfigDict, Field
from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse


class Grant(BaseModel):
    model_config = ConfigDict(strict=True)
    tags: list[str] = Field(min_length=1)
    write: bool


class Identity(BaseModel):
    model_config = ConfigDict(strict=True)
    sub: str = Field(min_length=1)
    unit: str
    iat: int
    exp: int
    jti: str = Field(min_length=1)
    permissions: list[str]
    tags: list[str]
    write_tags: list[str]
    grants: list[Grant]

    def allows(self, tags: set[str], *, write=False) -> bool:
        if not tags or "gateway:probe" in self.permissions:
            return False
        if ("write" if write else "read") not in self.permissions:
            return False
        return any(tags.issubset(grant.tags) and (not write or grant.write)
                   for grant in self.grants)


class IdentityGate:
    def __init__(self, app, *, audience, unit, origin, credential=None, transport=None):
        url = urlsplit(origin)
        if (url.scheme != "https" or not url.hostname or url.username is not None
                or url.path not in ("", "/") or url.query or url.fragment or not unit):
            raise ValueError("Set GATEWAY_ORIGIN to an HTTPS origin and WIKI_UNIT to the wiki ID")
        if credential is not None and (not credential or any(not 33 <= ord(c) <= 126 for c in credential)):
            raise ValueError("Invalid upstream credential")
        self.app = app
        self.audience = audience
        self.unit = unit
        self.credential = credential
        self.jwks_url = origin.rstrip("/") + "/llmwiki/gw/.well-known/jwks.json"
        self.transport = transport
        self.keys = {}
        self.refresh_at = 0
        self.seen = {}

    async def public_key(self, kid):
        if kid not in self.keys or time.monotonic() >= self.refresh_at:
            async with httpx.AsyncClient(transport=self.transport, timeout=5, trust_env=False) as client:
                response = await client.get(self.jwks_url)
                response.raise_for_status()
            keys = {}
            for item in response.json()["keys"]:
                if (item["kty"] != "OKP" or item["crv"] != "Ed25519" or "d" in item
                        or item.get("use", "sig") != "sig" or item.get("alg", "EdDSA") != "EdDSA"
                        or item["kid"] in keys):
                    raise ValueError("Invalid public key set")
                keys[item["kid"]] = jwt.PyJWK.from_dict(item, algorithm="EdDSA").key
            self.keys = keys
            self.refresh_at = time.monotonic() + 30
        return self.keys[kid]

    async def verify(self, token):
        header = jwt.get_unverified_header(token)
        if (header["alg"] != "EdDSA" or header["typ"] != "llmwiki-gateway+jwt"
                or not isinstance(header["kid"], str) or not header["kid"]):
            raise ValueError("Invalid JWT header")
        key = await self.public_key(header["kid"])
        claims = jwt.decode(
            token, key, algorithms=["EdDSA"], issuer="llmwiki-gateway", audience=self.audience,
            options={"strict_aud": True, "require": ["iss", "aud", "exp", "iat", "jti"]},
        )
        identity = Identity.model_validate(claims)
        if identity.unit != self.unit or not 0 < identity.exp - identity.iat <= 60:
            raise ValueError("Invalid wiki or lifetime")

        # No await between checking and reserving a jti. Only safe on one event loop.
        now = time.time()
        self.seen = {j: exp for j, exp in self.seen.items() if exp > now}
        if identity.jti in self.seen:
            raise ValueError("Replayed identity")
        self.seen[identity.jti] = identity.exp
        return identity

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = Headers(scope=scope)
            try:
                if self.credential is not None:
                    auth, = headers.getlist("authorization")
                    if not hmac.compare_digest(auth.encode("latin1"), f"Bearer {self.credential}".encode()):
                        raise ValueError("Invalid credential")
                token, = headers.getlist("x-llmwiki-identity")
                scope.setdefault("state", {})["identity"] = await self.verify(token)
            except (jwt.PyJWTError, ValueError, KeyError, TypeError, OverflowError, httpx.HTTPError):
                return await PlainTextResponse("Unauthorized", status_code=401)(scope, receive, send)
        await self.app(scope, receive, send)
