"""A4 point permissions and the non-networked model adapter boundary."""

from typing import Protocol

from model_rules import ModelValidationError, check_model_input, has_commitment, validate_proposal_text
from profile_fields import CATEGORIES, CONFIDENCES, SCENE, Entry, check_material
from storage import Storage


class ModelAdapter(Protocol):
    def call(self, point: int, payload: dict) -> object: ...


class FakeAdapter:
    """A test fixture. Input is held in memory for assertions and never sent."""

    def __init__(self, response: object = None):
        self.response = response
        self.calls: list[tuple[int, dict]] = []

    def call(self, point: int, payload: dict) -> object:
        self.calls.append((point, payload))
        return self.response


class ModelNotRun(Exception):
    """The adapter's call method was not entered."""


class AdapterCallError(RuntimeError):
    """A stage-specific adapter failure that must not be treated as bad model text."""

    def __init__(self, message: str, *, code: str = "ADAPTER_FAILURE"):
        super().__init__(message)
        self.code = code


def gated_call(
    store: Storage, adapter: ModelAdapter | None, point: int, payload: dict, *, require_call: bool = False,
    propagate_adapter_errors: bool = False,
) -> object:
    if not store.can_call(point):
        if require_call:
            raise ModelNotRun("外部点未授权")
        return None
    if adapter is None:
        if require_call:
            raise ModelNotRun("未配置适配器")
        return None
    try:
        return adapter.call(point, payload)
    except AdapterCallError:
        if propagate_adapter_errors:
            raise
        raise ModelValidationError("适配器响应异常") from None
    except Exception:
        if propagate_adapter_errors:
            raise AdapterCallError("阶段 C 点 4 运行失败；停止本轮") from None
        raise ModelValidationError("适配器响应异常") from None


def _checked_evidence(entries: list[Entry]) -> list[dict]:
    evidence = []
    for entry in entries:
        if entry.sensitivity == "高":
            raise ModelValidationError("高敏感条目仅留本机")
        try:
            check_material(entry.material_kind, entry.source_type, entry.content)
        except ValueError:
            raise ModelValidationError("涉及他人的材料须先询问并去识别") from None
        check_model_input(entry.content + " " + entry.condition)
        evidence.append({"id": entry.id, "status": entry.status, "content": entry.content,
                         "condition": entry.condition, "valid_until": entry.valid_until})
    return evidence


def point4_payload(question: str, scene: str, entries: list[Entry]) -> dict:
    check_model_input(question)
    return {"scene": scene, "question": question, "entries": _checked_evidence(entries),
            "rules": (
                '只返回 {"evidence_ids":["依据编号"],"style":"简洁"}。'
                "evidence_ids 必须是 1 至 3 个互不重复的字符串，且都来自本次 entries 的 id。"
                'style 只可为"简洁"或"协商提纲"。不得返回其他字段、自由文字、事实、承诺、'
                "状态描述、适用条件或身份信息。答复内容、依据顺序、状态、条件和拟话标注均由本机生成。"
            )}


def validate_citations(citations: object, entries: list[Entry]) -> list[Entry]:
    if not isinstance(citations, list):
        raise ModelValidationError("模型依据格式无效")
    by_id = {item.id: item for item in entries}
    used = []
    for citation in citations:
        if not isinstance(citation, dict) or set(citation) != {"id", "status"}:
            raise ModelValidationError("模型依据格式无效")
        key = citation["id"]
        if not isinstance(key, str) or key not in by_id or by_id[key] in used:
            raise ModelValidationError("模型引用了不存在、重复或未检索到的依据")
        actual = by_id[key]
        if citation["status"] != actual.status:
            raise ModelValidationError("模型误述了依据状态")
        used.append(actual)
    return used


def create_model_proposal(
    store: Storage, correction: str, source_ref: str, adapter: ModelAdapter | None = None,
    *, target_id: str = "", material_kind: str = "本人资料",
) -> str | None:
    """Exercise point 5 with fictional inputs. None leaves the manual form available."""
    if adapter is None or not store.can_call(5):
        return None
    if not correction.strip() or not source_ref.strip():
        return None
    try:
        check_material(material_kind, "更正摘要", correction, source_ref)
        check_model_input(correction)
        if has_commitment(correction):
            return None
        target = store.get_entry(target_id) if target_id else None
        if target_id and (target is None or target.sensitivity == "高"):
            return None
        allowed = [target] if target else []
        payload = {
            "scene": target.scene if target else SCENE,
            "correction": correction,
            "entries": _checked_evidence(allowed),
            "rules": (
                "只用获准的更正摘要改写一条待复核提议，保留原有条件和事实。"
                "目标条目仅供引用，不能补充摘要。禁止代本人承诺或加入未经允许的他人及身份信息。"
            ),
        }
        response = gated_call(store, adapter, 5, payload)
        if not isinstance(response, dict) or set(response) != {"content", "category", "confidence", "evidence"}:
            return None
        used = validate_citations(response["evidence"], allowed)
        if used != allowed:
            return None
        validate_proposal_text(response["content"], correction)
        category = target.category if target else response["category"]
        if category not in CATEGORIES or response["category"] != category:
            return None
        confidence = response["confidence"]
        if confidence not in CONFIDENCES:
            return None
        if confidence == "高":
            confidence = "中"
        source_scope = f"本次更正摘要；参照 {target.id} 的范围" if target else "仅本次更正摘要"
        candidate = Entry(
            "", response["content"].strip(), category, "模型推断", "本人更正摘要", source_ref, "",
            target.scene if target else SCENE, target.condition if target else "",
            confidence, target.sensitivity if target else "中", "未确认",
            "整理者概括" if category == "表达示例" else "不适用",
            source_scope=source_scope, valid_until=target.valid_until if target else "",
            material_kind=material_kind, one_off=bool(target and target.one_off),
        )
        # Point 5 can only create a pending proposal. confirm_entry and approve_proposal are user operations.
        return store.create_proposal(candidate, target_id, actor="模型（测试适配器）")
    except ValueError:
        return None
