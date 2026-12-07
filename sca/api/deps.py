"""Authentication for the approvals API (Phase 6 pilot blocker).

``get_current_approver`` resolves the caller of ``/approvals/*``:

- ``SCA_ENV=development``: additionally accepts the local-testing header
  ``X-Dev-Approver: <email>:<role>`` (useful for curl/tests; never trust it in
  any other environment).
- otherwise (and as fallback): the ``Authorization: Bearer <token>`` JWT is
  validated against the OIDC provider's JWKS (``SCA_OIDC_JWKS_URI``, audience
  ``SCA_OIDC_AUDIENCE``, issuer ``SCA_OIDC_ISSUER``); the identity is the
  ``sub`` claim plus the role claim (``SCA_OIDC_ROLE_CLAIM``, default
  ``role``).

Missing or invalid credentials raise HTTP 401. The returned
:class:`Approver` is the ONLY identity source downstream: ``decided_by`` is
stamped from the token, never from the request body or ``user_context``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import jwt
from fastapi import HTTPException, Request, status
from jwt import PyJWKClient

from sca.config import Settings, get_settings

__all__ = ["Approver", "get_current_approver", "verify_oidc_token"]

DEV_APPROVER_HEADER = "X-Dev-Approver"


@dataclass(frozen=True)
class Approver:
    """Authenticated approver; ``email`` becomes ``decided_by`` on execution."""

    email: str
    role: str


def verify_oidc_token(token: str, settings: Settings) -> dict[str, Any]:
    """Validate ``token`` against the configured OIDC JWKS and return its claims.

    Raises HTTP 401 on any failure: OIDC not configured, unreachable JWKS,
    bad signature, wrong audience/issuer, or expiry.
    """
    if not (settings.sca_oidc_jwks_uri and settings.sca_oidc_audience and settings.sca_oidc_issuer):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=(
                "OIDC is not configured: set SCA_OIDC_JWKS_URI, SCA_OIDC_AUDIENCE "
                "and SCA_OIDC_ISSUER (required when SCA_ENV != 'development')"
            ),
        )
    try:
        signing_key = PyJWKClient(settings.sca_oidc_jwks_uri).get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=settings.sca_oidc_audience,
            issuer=settings.sca_oidc_issuer,
        )
    except Exception as exc:  # jwt.PyJWTError + JWKS fetch errors -> all 401
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"invalid token: {exc}",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    return dict(claims)


async def get_current_approver(request: Request) -> Approver:
    """FastAPI dependency: resolve the caller's identity (dev header or OIDC bearer)."""
    settings = get_settings()
    if settings.sca_env == "development":
        dev_header = request.headers.get(DEV_APPROVER_HEADER)
        if dev_header:
            email, sep, dev_role = dev_header.partition(":")
            if sep and email.strip() and dev_role.strip():
                return Approver(email=email.strip(), role=dev_role.strip())
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"malformed {DEV_APPROVER_HEADER} header (expected '<email>:<role>')",
            )
    authorization = request.headers.get("Authorization", "")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    claims = verify_oidc_token(token.strip(), settings)
    sub = claims.get("sub")
    claim_role = claims.get(settings.sca_oidc_role_claim)
    if not sub or not claim_role:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"token is missing 'sub' or the '{settings.sca_oidc_role_claim}' claim",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return Approver(email=str(sub), role=str(claim_role))
