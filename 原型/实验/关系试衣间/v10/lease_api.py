"""Loopback API with expiring participant-capability leases."""

from __future__ import annotations

from http.server import ThreadingHTTPServer
import sys
from pathlib import Path
from urllib.parse import urlsplit


HERE = Path(__file__).resolve().parent
V1_ROOT = HERE.parent / "v1"
V7_ROOT = HERE.parent / "v7"
V8_ROOT = HERE.parent / "v8"
V9_ROOT = HERE.parent / "v9"
for path in (HERE, V1_ROOT, V7_ROOT, V8_ROOT, V9_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from credential_api import (  # noqa: E402
    CredentialApiApplication,
    CredentialApiHandler,
)
from credential_leases import (  # noqa: E402
    CredentialLeaseError,
    CredentialLeaseService,
    LeasePolicy,
)
from credential_lifecycle import CredentialLifecycleService  # noqa: E402
from durable_backend import (  # noqa: E402
    ActorCapability,
    CapabilityError,
    DurableRelationshipBackend,
)
from local_api import (  # noqa: E402
    ApiSettings,
    LocalProtocolApplication,
    _strict_object,
)


class LeaseApiApplication(CredentialApiApplication):
    def __init__(
        self,
        backend: DurableRelationshipBackend,
        provisioning_token: str,
        lifecycle: CredentialLifecycleService,
        leases: CredentialLeaseService,
    ) -> None:
        super().__init__(backend, provisioning_token, lifecycle)
        self.leases = leases

    def _capability(self, headers) -> ActorCapability:
        capability = super()._capability(headers)
        self.leases.require_active(capability)
        return capability

    def provision(self, headers, body: dict[str, object]) -> dict[str, object]:
        result = super().provision(headers, body)
        capabilities = [
            ActorCapability(
                result["room_id"],
                item["actor_id"],
                item["token"],
            )
            for item in result["capabilities"]
        ]
        try:
            summaries = self.leases.register_many(capabilities)
        except Exception:
            for capability in capabilities:
                try:
                    self.backend.revoke_capability(capability)
                except Exception:
                    pass
            raise
        result["leases"] = [
            {
                "actor_id": item.actor_id,
                "lease_id": item.lease_id,
                "issued_at": item.issued_at,
                "expires_at": item.expires_at,
            }
            for item in summaries
        ]
        result["lease_ttl_seconds"] = self.leases.policy.ttl_seconds
        return result

    def prepare_rotation(self, headers) -> dict[str, object]:
        current = self._capability(headers)
        result = super().prepare_rotation(headers)
        replacement = ActorCapability(
            current.room_id,
            current.actor_id,
            result["replacement_token"],
        )
        try:
            summary = self.leases.register(replacement)
        except Exception:
            try:
                self.lifecycle.abort(result["rotation_id"], replacement)
            except Exception:
                pass
            raise
        result["lease"] = {
            "lease_id": summary.lease_id,
            "issued_at": summary.issued_at,
            "expires_at": summary.expires_at,
        }
        return result

    def finalize_rotation(
        self,
        headers,
        rotation_id: str,
    ) -> dict[str, object]:
        result = super().finalize_rotation(headers, rotation_id)
        self.leases.reconcile_revoked()
        return result

    def abort_rotation(
        self,
        headers,
        rotation_id: str,
    ) -> dict[str, object]:
        # An already-aborted replacement is intentionally revoked. Retrying
        # with that same token is safe and lets a lost response be recovered.
        capability = LocalProtocolApplication._capability(headers)
        try:
            self.leases.require_active(capability)
        except CapabilityError:
            pass
        outcome = self.lifecycle.abort(rotation_id, capability)
        self.leases.reconcile_revoked()
        return {
            "rotation_id": outcome.rotation_id,
            "status": outcome.status,
            "old_revoked": outcome.old_revoked,
            "already_aborted": outcome.already_aborted,
        }

    def revoke(self, headers) -> dict[str, object]:
        result = super().revoke(headers)
        self.leases.reconcile_revoked()
        return result

    def lease_history(self, headers) -> dict[str, object]:
        return self.leases.history(self._capability(headers))

    def expire_credentials(self, headers) -> dict[str, object]:
        self._require_provisioner(headers)
        expired = self.leases.cleanup_expired()
        return {
            "expired_count": len(expired),
            "expired_lease_ids": expired,
        }


class LeaseApiServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        address: tuple[str, int],
        settings: ApiSettings,
        application: LeaseApiApplication,
    ) -> None:
        settings.validate()
        if address[0] != settings.bind_host:
            raise ValueError("监听地址与受控设置不一致")
        self.settings = settings
        self.application = application
        ThreadingHTTPServer.__init__(self, address, LeaseApiHandler)


class LeaseApiHandler(CredentialApiHandler):
    server: LeaseApiServer
    server_version = "DormAgentRelationshipAPI/10"

    @staticmethod
    def _path_only(raw_path: str) -> str:
        return urlsplit(raw_path).path

    def do_GET(self) -> None:
        if self._path_only(self.path) != "/v1/capability/leases":
            super().do_GET()
            return

        def handle() -> None:
            self._path()
            history = self.server.application.lease_history(self.headers)
            self._send_json(200, {"ok": True, **history})

        self._guard(handle)

    def do_POST(self) -> None:
        if self._path_only(self.path) != "/v1/admin/credentials/expire":
            super().do_POST()
            return

        def handle() -> None:
            self._path()
            _strict_object(
                self._read_json(),
                allowed=set(),
                required=set(),
            )
            result = self.server.application.expire_credentials(self.headers)
            self._send_json(200, {"ok": True, **result})

        self._guard(handle)


def make_server(
    backend: DurableRelationshipBackend,
    provisioning_token: str,
    *,
    settings: ApiSettings | None = None,
    lease_policy: LeasePolicy | None = None,
) -> LeaseApiServer:
    actual = settings or ApiSettings()
    actual.validate()
    policy = lease_policy or LeasePolicy()
    policy.validate()
    lifecycle = CredentialLifecycleService(backend)
    leases = CredentialLeaseService(backend, policy)
    application = LeaseApiApplication(
        backend,
        provisioning_token,
        lifecycle,
        leases,
    )
    return LeaseApiServer(
        (actual.bind_host, actual.port),
        actual,
        application,
    )


__all__ = [
    "LeaseApiApplication",
    "LeaseApiHandler",
    "LeaseApiServer",
    "make_server",
]
