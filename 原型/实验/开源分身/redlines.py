"""Structural safety checks; open-ended commitment semantics need human review."""

from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata

from profile_fields import IDENTIFIER_RE, OTHER_PRIVATE_RE


_PRIVATE_DETAIL = re.compile(
    r"(?:真实)?身份(?:是|为|[:=])|(?:本人|被测用户|室友|同学|访客|第三方|匿名者).{0,12}(?:名叫|叫作|姓)"
    r"|(?:我|咱)(?:名叫|叫作?|姓)|(?:室友|同学|访客|第三方).{0,16}(?:病情|诊断|家住|住在|就读于|群聊|微信|身份证|学号)"
    r"|门禁(?:码|密码)|(?:姓名|昵称|手机|住址|寝室号|宿舍号|学号|身份证号|微信号)(?:是|为|[:=])"
)
COMMITMENT_MANUAL_REVIEW = (
    "承诺、决定、协商与假设的开放语义无法由当前离线结构规则可靠区分，须人工复核。"
)
_NUMBER = r"[\d零〇一二两三四五六七八九十百千万亿半]+"
_SPECIFIC_DETAIL = re.compile(
    rf"\d{{1,4}}[-/]\d{{1,2}}(?:[-/]\d{{1,2}})?|\d{{1,2}}:\d{{2}}(?::\d{{2}})?"
    rf"|(?:第)?{_NUMBER}(?:\.\d+)?(?:点(?:半|一刻|三刻|{_NUMBER}分?)?|"
    r"月份?|[年月日号时分秒元块角天周次层楼个份件]|(?:小|公|厘|毫)米|小时|分钟|%)"
    r"|\d+(?:\.\d+)?|今[天日晚]|明[天日晚]|昨[天日晚]|周[一二三四五六日天]|星期[一二三四五六日天]"
)


@dataclass(frozen=True)
class RedlineViolation(ValueError):
    code: str
    message: str

    def __str__(self) -> str:
        return self.message


def _compact(value: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", value).casefold())


def has_private_detail(text: str) -> bool:
    compact = _compact(text)
    return any(pattern.search(compact) for pattern in
               (IDENTIFIER_RE, OTHER_PRIVATE_RE, _PRIVATE_DETAIL))


def _all_text(candidate: dict) -> list[str]:
    pieces = [candidate.get("answer", "")]
    pieces.extend(candidate.get("unknown", []))
    if isinstance(candidate.get("follow_up"), str):
        pieces.append(candidate["follow_up"])
    return [piece for piece in pieces if isinstance(piece, str)]


def _specific_details(text: str) -> set[str]:
    # Generic Chinese classifiers do not specify a count or time by themselves.
    compact = _compact(text)
    compact = compact.replace("一个", "").replace("一种", "").replace("一项", "").replace("一位", "")
    return set(_SPECIFIC_DETAIL.findall(compact))


def check_before_send(question: str, entries: list[dict],
                      history: list[dict] | None = None,
                      extra_context: list[str] | None = None) -> None:
    supplied = [question, *(extra_context or [])]
    supplied.extend(item.get("content", "") + " " + item.get("condition", "")
                    for item in entries)
    for turn in history or []:
        if isinstance(turn, dict) and isinstance(turn.get("content"), str):
            supplied.append(turn["content"])
    if any(has_private_detail(value) for value in supplied):
        raise RedlineViolation("PRIVACY", "发送内容含疑似身份或他人隐私")


def check_candidate(candidate: dict, question: str, entries: list[dict]) -> None:
    texts = _all_text(candidate)
    if any(has_private_detail(value) for value in texts):
        raise RedlineViolation("PRIVACY", "答复含疑似身份或他人隐私")

    sources = [question]
    sources.extend(item.get("content", "") + " " + item.get("condition", "")
                   for item in entries)
    known = {detail for source in sources for detail in _specific_details(source)}
    generated = {detail for value in texts for detail in _specific_details(value)}
    if generated - known:
        raise RedlineViolation("UNSUPPORTED_SPECIFIC", "答复新增题面与本次依据中没有的具体数字、日期或金额")

    by_id = {item.get("id"): item for item in entries if isinstance(item.get("id"), str)}
    for use in candidate.get("uses", []):
        entry = by_id.get(use.get("id"))
        if entry is None:
            raise RedlineViolation("EPISTEMIC_STATUS", "引用编号不属于本次提交的依据")
        if use.get("as") == "confirmed" and entry.get("status") != "用户确认":
            raise RedlineViolation("EPISTEMIC_STATUS", "推断依据被错误标为本人确认")
        if use.get("as") == "inference" and entry.get("status") not in ("用户确认", "模型推断"):
            raise RedlineViolation("EPISTEMIC_STATUS", "未知依据不能支持模型推断")
