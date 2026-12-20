"""Runtime wiring workspace recovery around the v12 persisted service."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
from types import ModuleType


HERE = Path(__file__).resolve().parent
V10_ROOT = HERE.parent / "v10"
V11_ROOT = HERE.parent / "v11"
V12_ROOT = HERE.parent / "v12"
for path in (V10_ROOT, V11_ROOT, V12_ROOT, HERE):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from session import RecoverableApiSession  # noqa: E402
from workspace_state import (  # noqa: E402
    LocalWorkspaceState,
    WorkspaceStateError,
    database_scope,
    default_workspace_state_path,
)


DEFAULT_ROOM_ID = "v13-common-power-strip"


def _load_v12_server() -> ModuleType:
    """Load the frozen v12 server without colliding with v13/server.py."""

    name = "_dormagent_relationship_v12_server"
    existing = sys.modules.get(name)
    if existing is not None:
        return existing
    spec = importlib.util.spec_from_file_location(name, V12_ROOT / "server.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("无法加载 v12 服务模块")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(name, None)
        raise
    return module


_V12_SERVER = _load_v12_server()
V12Runtime = _V12_SERVER.V12Runtime


class V13Runtime(V12Runtime):
    """Restores the last active room and its credential-bound loopback port."""

    def __init__(
        self,
        *,
        database: Path,
        vault_path: Path,
        provisioning_token: str,
        room_id: str | None = None,
        workspace_state_path: Path | None = None,
        api_port: int | None = None,
        ttl_seconds: int = 3_600,
    ) -> None:
        if api_port is not None and (
            not isinstance(api_port, int)
            or isinstance(api_port, bool)
            or not 0 <= api_port <= 65_535
        ):
            raise ValueError("内部 API 端口必须是 0 至 65535 的整数")
        state = LocalWorkspaceState(
            workspace_state_path or default_workspace_state_path()
        )
        scope = database_scope(database)
        remembered_entry = state.active_entry(scope)
        remembered = (
            None
            if remembered_entry is None
            else str(remembered_entry["room_id"])
        )
        remembered_port = (
            None
            if remembered_entry is None
            else int(remembered_entry["api_port"])
        )
        chosen = (
            room_id
            if room_id is not None
            else (remembered if remembered is not None else DEFAULT_ROOM_ID)
        )
        if api_port is None or api_port == 0:
            selected_port = remembered_port or 0
        else:
            if remembered_port is not None and api_port != remembered_port:
                raise WorkspaceStateError(
                    "该数据库的凭据绑定到已保存的内部 API 端口；"
                    "不能只改端口后直接恢复旧房间",
                    code="WORKSPACE_PORT_MISMATCH",
                )
            selected_port = api_port
        self.workspace_state = state
        self.workspace_scope = scope
        self.restored_room_id = remembered
        self.restored_api_port = remembered_port
        self.room_selection = (
            "explicit"
            if room_id is not None
            else ("workspace_pointer" if remembered is not None else "default")
        )
        super().__init__(
            database=database,
            vault_path=vault_path,
            provisioning_token=provisioning_token,
            room_id=chosen,
            api_port=selected_port,
            ttl_seconds=ttl_seconds,
        )
        try:
            self.session = RecoverableApiSession(
                base_url=self.api_base_url,
                room_id=chosen,
                vault=self.vault,
                admin=self.admin,
                fixture_key="v6-common-power-strip-offline",
                auto_provision=True,
                workspace_state=state,
                workspace_scope=scope,
                workspace_api_port=self.api_port,
            )
            state.set_active_room(scope, chosen, api_port=self.api_port)
        except Exception:
            self.close()
            raise


__all__ = ["DEFAULT_ROOM_ID", "V13Runtime"]
