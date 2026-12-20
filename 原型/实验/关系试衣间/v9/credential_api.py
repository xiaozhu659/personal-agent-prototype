"""Controlled loopback API with two-phase capability rotation."""

from __future__ import annotations

from http.server import ThreadingHTTPServer
import sqlite3
import sys
from pathlib import Path
from urllib.parse import urlsplit


HERE = Path(__file__).resolve().parent
V7_ROOT = HERE.parent / "v7"
V8_ROOT = HERE.parent / "v8"
for path in (HERE, V7_ROOT, V8_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from credential_lifecycle import (  # noqa: E402
    CredentialLifecycleError,
    CredentialLifecycleService,
    CredentialRotationConflict,
)
from durable_backend import (  # noqa: E402
    BackendError,
    CapabilityError,
    DurableRelationshipBackend,
    IdempotencyConflict,
    LifecycleError,
    StaleRevisionError,
)
from local_api import (  # noqa: E402
    ApiProblem,
    ApiSettings,
    LocalApiHandler,
    LocalProtocolApplication,
    _strict_object,
)


class CredentialApiApplication(LocalProtocolApplication):
    def __init__(
        self,
        backend: DurableRelationshipBackend,
        provisioning_token: str,
        lifecycle: CredentialLifecycleService,
    ) -> None:
        super().__init__(backend, provisioning_token)
        self.lifecycle = lifecycle

    def prepare_rotation(self, headers) -> dict[str, object]:
        issue = self.lifecycle.prepare(self._capability(headers))
        return {
            "rotation_id": issue.rotation_id,
            "replacement_token": issue.replacement_token,
            "old_token_still_active": True,
        }

    def finalize_rotation(
        self,
        headers,
        rotation_id: str,
    ) -> dict[str, object]:
        outcome = self.lifecycle.finalize(
            rotation_id,
            self._capability(headers),
        )
        return {
            "rotation_id": outcome.rotation_id,
            "status": outcome.status,
            "old_revoked": outcome.old_revoked,
            "superseded_count": outcome.superseded_count,
            "already_completed": outcome.already_completed,
        }

    def abort_rotation(
        self,
        headers,
        rotation_id: str,
    ) -> dict[str, object]:
        outcome = self.lifecycle.abort(
            rotation_id,
            self._capability(headers),
        )
        return {
            "rotation_id": outcome.rotation_id,
            "status": outcome.status,
            "old_revoked": outcome.old_revoked,
            "already_aborted": outcome.already_aborted,
        }

    def rotation_history(self, headers) -> list[dict[str, object]]:
        return self.lifecycle.history(self._capability(headers))


class CredentialApiServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        address: tuple[str, int],
        settings: ApiSettings,
        application: CredentialApiApplication,
    ) -> None:
        settings.validate()
        if address[0] != settings.bind_host:
            raise ValueError("监听地址与受控设置不一致")
        self.settings = settings
        self.application = application
        ThreadingHTTPServer.__init__(self, address, CredentialApiHandler)


class CredentialApiHandler(LocalApiHandler):
    server: CredentialApiServer
    server_version = "DormAgentRelationshipAPI/9"

    def _guard(self, callback) -> None:
        try:
            if not self._host_is_allowed():
                raise ApiProblem(421, "host_not_allowed", "请求 Host 不是本机回环地址")
            if not self._origin_is_allowed():
                raise ApiProblem(403, "origin_not_allowed", "请求来源不是本机同源页面")
            callback()
        except ApiProblem as problem:
            self._send_problem(problem)
        except CredentialRotationConflict as error:
            self._send_problem(ApiProblem(409, "rotation_conflict", str(error)))
        except StaleRevisionError as error:
            self._send_problem(
                ApiProblem(
                    412,
                    "stale_revision",
                    str(error),
                    details={
                        "expected_revision": error.expected,
                        "current_revision": error.current,
                    },
                )
            )
        except IdempotencyConflict as error:
            self._send_problem(ApiProblem(409, "idempotency_conflict", str(error)))
        except LifecycleError as error:
            self._send_problem(ApiProblem(409, "lifecycle_conflict", str(error)))
        except CapabilityError:
            self._send_problem(
                ApiProblem(403, "capability_invalid", "能力凭据无效、越权或已经撤销")
            )
        except CredentialLifecycleError as error:
            self._send_problem(ApiProblem(400, "rotation_rejected", str(error)))
        except BackendError as error:
            self._send_problem(ApiProblem(400, "request_rejected", str(error)))
        except sqlite3.Error:
            self._send_problem(
                ApiProblem(503, "storage_unavailable", "持久化存储暂时不可用")
            )
        except Exception:
            self._send_problem(
                ApiProblem(500, "internal_error", "服务处理请求失败")
            )

    @staticmethod
    def _path_only(raw_path: str) -> str:
        return urlsplit(raw_path).path

    def do_GET(self) -> None:
        if self._path_only(self.path) != "/v1/capability/rotations":
            super().do_GET()
            return

        def handle() -> None:
            self._path()
            events = self.server.application.rotation_history(self.headers)
            self._send_json(
                200,
                {"ok": True, "credential_events": events},
            )

        self._guard(handle)

    def do_POST(self) -> None:
        path = self._path_only(self.path)
        rotation_paths = {
            "/v1/capability/rotations/prepare",
            "/v1/capability/rotations/finalize",
            "/v1/capability/rotations/abort",
        }
        if path not in rotation_paths:
            super().do_POST()
            return

        def handle() -> None:
            self._path()
            is_prepare = path == "/v1/capability/rotations/prepare"
            body = _strict_object(
                self._read_json(),
                allowed=set() if is_prepare else {"rotation_id"},
                required=set() if is_prepare else {"rotation_id"},
            )
            if is_prepare:
                prepared = self.server.application.prepare_rotation(self.headers)
                self._send_json(201, {"ok": True, "rotation": prepared})
                return
            rotation_id = body["rotation_id"]
            if path == "/v1/capability/rotations/finalize":
                result = self.server.application.finalize_rotation(
                    self.headers,
                    rotation_id,
                )
                self._send_json(200, {"ok": True, "rotation": result})
                return
            result = self.server.application.abort_rotation(
                self.headers,
                rotation_id,
            )
            self._send_json(200, {"ok": True, "rotation": result})

        self._guard(handle)


def make_server(
    backend: DurableRelationshipBackend,
    provisioning_token: str,
    *,
    settings: ApiSettings | None = None,
) -> CredentialApiServer:
    actual = settings or ApiSettings()
    actual.validate()
    lifecycle = CredentialLifecycleService(backend)
    application = CredentialApiApplication(
        backend,
        provisioning_token,
        lifecycle,
    )
    return CredentialApiServer(
        (actual.bind_host, actual.port),
        actual,
        application,
    )


__all__ = [
    "CredentialApiApplication",
    "CredentialApiServer",
    "make_server",
]
