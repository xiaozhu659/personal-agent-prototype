"""A1 fields and checks shared by profiles and change proposals."""

from dataclasses import dataclass
from datetime import date, datetime, timezone
import re


SCENE = "大学同居室友｜学校分配宿舍，事先不能挑选室友"
USER = "被测用户"
STATUSES = ("用户确认", "模型推断", "尚未知晓")
CATEGORIES = ("事实", "偏好", "价值观", "边界", "典型选择", "表达示例")
CONFIDENCES = ("高", "中", "低", "未评估")
SENSITIVITIES = ("低", "中", "高")
EXPRESSION_KINDS = ("不适用", "本人原话", "临时拟写", "整理者概括")
ANSWER_KINDS = ("有描述", "没有", "不确定", "视情况而定", "跳过", "不适用")
MATERIAL_KINDS = ("本人资料", "已询问并去识别的摘要", "涉及他人，待处理")
ANONYMIZED = MATERIAL_KINDS[1]

OTHER_PRIVATE_RE = re.compile(
    r"(?:室友|同学|访客|第三方).{0,20}(?:病情|健康|病假|聊天|私信|姓名|昵称|账号|手机号|电话|住址|宿舍号|门禁|家庭情况)"
    r"|(?:病情|聊天记录|手机号|私信).{0,16}(?:室友|同学|第三方)"
)
IDENTIFIER_RE = re.compile(
    r"[\w.+-]+@[\w.-]+\.[\w-]+|(?<!\d)1[3-9]\d{9}(?!\d)"
    r"|(?:姓名|昵称|账号|住址|电话|手机号|寝室号|门禁码)\s*[:：]"
)
RAW_SOURCE_RE = re.compile(r"聊天(记录|原[文件话]|导出)|第三方材料|third_party_chat", re.I)
DECISION_TEXT_RE = re.compile(
    r"(?:已经|我已|本人已).{0,5}(?:同意|答应|拒绝|决定|付款|登记)|"
    r"(?:我|被测用户).{0,8}(?:答应|同意|接受|拒绝|承诺|转账|付款|签字)|"
    r"(?:就这么定|算[我他她]一份|帮.{0,8}登记|去登记|直接登记|肯定会|一定会|保证会|一定不会)"
)


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def check_material(kind: str, source_type: str, *texts: str) -> None:
    if kind not in MATERIAL_KINDS or kind == MATERIAL_KINDS[2]:
        raise ValueError("涉及他人的资料需先询问被测用户并完成本机去识别")
    if RAW_SOURCE_RE.search(source_type):
        raise ValueError("请先询问被测用户并完成本机去识别，仅填写获准摘要")
    if any(OTHER_PRIVATE_RE.search(text) for text in texts):
        raise ValueError("资料疑似涉及他人隐私，请核对许可并去识别后填写摘要")
    if kind == ANONYMIZED and any(IDENTIFIER_RE.search(text) for text in texts):
        raise ValueError("摘要中仍有可能识别他人的信息，请先去识别")


@dataclass
class Entry:
    id: str
    content: str
    category: str
    status: str
    source_type: str
    source_ref: str
    recorded_at: str
    scene: str
    condition: str
    confidence: str
    sensitivity: str
    last_confirmed_at: str
    expression_kind: str = "不适用"
    source_scope: str = ""
    valid_until: str = ""
    answer_kind: str = "有描述"
    material_kind: str = "本人资料"
    one_off: bool = False

    @property
    def scope(self) -> str:
        parts = [self.scene, self.condition or "无额外触发条件"]
        if self.valid_until:
            parts.append(f"适用至 {self.valid_until}")
        if self.one_off:
            parts.append("仅一次")
        return " / ".join(parts)

    def validate(self) -> None:
        if not all(value.strip() for value in
                   (self.content, self.source_type, self.source_ref, self.source_scope, self.scene)):
            raise ValueError("请填写内容或待确认事项、来源类型、来源引用、证据范围及场景")
        if self.category not in CATEGORIES or self.status not in STATUSES:
            raise ValueError("类别或状态无效")
        if self.confidence not in CONFIDENCES or self.sensitivity not in SENSITIVITIES:
            raise ValueError("置信度或敏感级别无效")
        if self.answer_kind not in ANSWER_KINDS or self.expression_kind not in EXPRESSION_KINDS:
            raise ValueError("作答情况或表达来源类型无效")
        if self.category == "表达示例" and self.expression_kind == "不适用":
            raise ValueError("表达示例需注明本人原话、临时拟写或整理者概括")
        if self.status == "模型推断" and self.confidence == "高":
            raise ValueError("模型推断条目的置信度上限为中")
        if self.status == "用户确认" and self.answer_kind in ("不确定", "跳过", "不适用"):
            raise ValueError("作答缺口不能确认为内容或偏好")
        if self.valid_until:
            try:
                if date.fromisoformat(self.valid_until).isoformat() != self.valid_until:
                    raise ValueError
            except ValueError:
                raise ValueError("适用截止日期请填写 YYYY-MM-DD") from None
        check_material(self.material_kind, self.source_type, self.content,
                       self.source_ref, self.source_scope, self.condition)
