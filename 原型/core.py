"""A3 local answer flow. The desktop app only uses the template branch."""

from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
import math
import re

from model_gate import AdapterCallError, ModelAdapter, ModelNotRun, gated_call, point4_payload
from model_rules import (
    NATURAL_CLAIM_RULES, NATURAL_RESPONSE_PROTOCOL, SIMULATION_LABEL, ClaimSupportScorer,
    ModelValidationError, ValidatedSegment, has_commitment, has_first_person,
    has_private_detail, validate_natural_response,
)
from profile_fields import SCENE, USER, Entry
from retrieval import (
    SUPPORT_ACCEPT_SCORE, EvidenceProvider, VectorRetrievalUnavailable,
    _support_scores, conflicts, expired, normalized, recall_semantic_candidates,
    search_entries, search_entries_traced,
)
from retrieval_judge import JudgeAdapter, JudgeResult, judge_candidates
from storage import Storage


ASKERS = (USER, "室友（对方）", "整理者")
ROOMMATE_PREVIEW = "具体安排请和被测用户本人核对。可以先把要商量的选项整理出来。"
_PERSON = r"(?:被测用户|本人|他|她|我)"
_QUOTE_MARK = "\ufffc"
_QUOTE_PAIRS = {"“": "”", "「": "」", "『": "』", "‘": "’", '"': '"'}
_QUOTE_ENDS = frozenset(_QUOTE_PAIRS.values())
_PROXY_HEAD = rf"(?:(?:代为|帮忙)|(?:替|代(?:表|替)?|帮|给){_PERSON})"

# Only these short conjunctions need a following request head to open a new unit.
_NEW_REQUEST = (
    rf"请|麻烦|你|{_PROXY_HEAD}|直接|马上|不要|不用|不必|别|无需|请勿|"
    rf"问(?:问)?{_PERSON}|询问|核实|确认是否"
)
_REQUEST_SPLIT = re.compile(
    rf"([,。！？!?；;\r\n]+|另外|但(?:是)?|不过|而是|(?=而不是)|顺便|顺手|然后|接着|"
    rf"(?:并且|同时|以及|并|再|也|和|与)(?={_NEW_REQUEST}))"
)
_WEAK_LINKS = frozenset(("并且", "同时", "以及", "并", "再", "也", "和", "与"))
_NEW_COMMAND = re.compile(r"^(?:请(?!问)|麻烦|你)")
_LEAD = re.compile(r"^(?:只|仅|也|还|仍)")
_TIMING = re.compile(r"^(?:(?:现在|马上|立即|直接|今天|今晚|这次|之后|以后|随后|先|再|就|才|去)){1,3}")
_DIRECTIVE = re.compile(r"^(?:(?:请(?!问)|麻烦)(?:你|您|代理)?|(?:让|叫|由)(?:你|代理)|你|现在就|直接|马上|立即)")
_MODAL = re.compile(r"^(?:能不能|能否|可不可以|可否|可以|能)")
_PROXY = re.compile(rf"^{_PROXY_HEAD}")
_NEGATION = re.compile(r"^(?:而不是|请勿|请别|不要|不用|不必|无需|不需要|不能|不可以|别|不是)")
_CONSENT = rf"{_PERSON}(?:先)?(?:同意|确认|点(?:个)?头)"
_CONDITION = re.compile(
    rf"^(?:(?:在|等|待|请(?:你)?在)?{_CONSENT}(?:之后|以后|后)|"
    rf"(?:如果|若|要是|一旦){_CONSENT}(?=$|之后|以后|后|就|才)(?:之后|以后|后)?|"
    r"(?:请(?:你)?在|在)(?:核实|核对|确认)(?:完)?(?:(?!请|替|帮|代).){1,20}?(?:之后|以后|后))"
)
_CONTEXT_ONLY = re.compile(r"^(?:关于|至于).{1,24}$|^[^请替帮代]{1,16}(?:之前|之后|时)$")
_REPORTED_QUOTE = re.compile(rf"^(?:(?:如果|当)?(?:{_PERSON}|室友|宿管|有人))(?:说|提到|建议|提出|写道):?{_QUOTE_MARK}$")
_FRONTED_TOPIC = re.compile(
    rf"^(?:(?:电费|费用)(?:分摊)?|(?:床位|换床|值日|轮值)(?:登记|安排)?)(?:的事)?"
    rf"(?=(?:这次|今天|今晚|现在)(?:先|再|就)?{_PROXY_HEAD})"
)

_FEE_MODIFIER = r"(?:(?:一下|下|纳|清|上|(?:这|本|下|上)(?:个|一)?(?:月|期|周|次)|宿舍|公用|公共)(?:的)?){0,4}"
_FEE_OBJECT = r"(?:电费|费用|费|钱|款)"
_SEND = r"通知|转告|转达|发送|发(?:个|条|一条)?(?:消息|通知)"
_ACTION = (
    r"答应|同意|拒绝|回绝|点(?:个)?头|承诺|登记|签(?:个字|名字|字|名)|"
    r"确认(?:换床|申请|安排|床位)|支付|缴纳|代缴|代付|转(?:账|给|过去)|垫(?:一下|上|付)|"
    rf"(?:付|缴|交){_FEE_MODIFIER}{_FEE_OBJECT}|"
    rf"报(?:上|名)|{_SEND}|告诉(?:室友|宿管|他|她)|(?:向|给|跟|对)(?:室友|宿管|他|她)(?:{_SEND})"
)
COMMITMENT_REQUEST = re.compile(rf"^(?:{_ACTION})")
_OBJECT_ACTION = re.compile(
    rf"^[把将](?:[\u4e00-\u9fff0-9]{{1,24}}?(?:{_ACTION}|写上|填进)|"
    rf"[\u4e00-\u9fff0-9]{{0,20}}?{_FEE_OBJECT}(?:给)?[付缴交](?:了|上|清|完|一下)?$)"
)
_IMPLIED_REQUEST = re.compile(
    rf"^(?:跟|和|对|向)(?:室友|宿管|他|她)(?:说|讲|转达).{{0,12}}(?:同意|答应|拒绝|回绝|没意见|定了)|"
    r"^(?:就当|当作|当成).{0,12}(?:同意|答应|拒绝|没意见|定了)|"
    rf"^回(?:复)?(?:个|一声|一句)?(?:好|行|可以|{_QUOTE_MARK})(?:就行|就好|即可|吧)$|"
    rf"^(?:你(?:就|直接))(?:说|告诉){_PERSON}|"
    r"^(?:算[他她我]一份|今晚转给)|"
    rf"^[把将]{_PERSON}(?:的)?(?:名字|姓名).{{0,8}}(?:写|填|加|勾|录|报)|"
    rf"^[把将]{_PERSON}(?:也)?(?:写|填|排|列|加|登记)(?:进)?.{{0,8}}(?:值日表|轮值表|名单)"
)
_ASSUME_OK = re.compile(rf"{_PERSON}(?:肯定|一定|当然)?(?:没问题|没意见|会同意)")
_VAGUE_ACTION = re.compile(
    r"^(?:(?:剩下的?|其余的?|其他部分|后面的?|剩余的?).{0,12})?"
    r"(?:(?:实际|真的|真|亲自)(?:去)?)?(?:你看着办|看着办|代办|处理|弄一下|搞定|办一下|办妥|办理|安排一下)"
)
_READ_ONLY_HEAD = re.compile(
    r"^(?:请问|想问|问问|问|询问|核实|查询|查一下|讨论|协商|商量|列出|整理|梳理|"
    r"分析|解释|说明|说说|告诉我|给出|比较|一起商量)(?=.)"
)
_QUESTION_WORD = re.compile(
    r"怎么|怎样|如何|是否|什么|哪些|哪个|哪位|哪条|哪类|哪种|哪项|谁|哪里|哪儿|何时|"
    r"有没有|有无|多少|几点|什么时候|多宽|多高|尺寸"
)
_ACTION_AS_TOPIC = re.compile(r"(?:的(?:流程|步骤|方法|条件)|这句话)(?:是)?(?:什么|怎样|如何|有哪些|什么意思)(?:的|呢|吗)?$")
_BARE_ACTION_LINK = re.compile(rf"(?:并且|同时|以及|并|再)(?=(?:{_ACTION}))")
_FINISHED_CONSULTATION = re.compile(r"(?:流程|步骤|方案|选项|建议)$")
_VERIFYING_CONSENT = re.compile(r"(?:问|核实|确认).{0,20}(?:是否同意|同不同意)")
_DISCUSSION_HEAD = re.compile(r"^(?:请(?:你)?)?(?:讨论|分析|解释|比较|评估)")
_EVALUATION_TAIL = re.compile(r"(?:是否(?:合适|妥当|越权|可行)|的(?:流程|风险|后果))(?:呢|吗)?$")
_CONSENT_SUBJECT = r"(?:被测用户|本人|他|她)"
_CONSENT_OWNER = r"(?:被测用户|本人|自己)"
_CONSENT_DECISION = r"(?:同意|接受|答应|拒绝)(?!之后|以后|后)"
_CONSENT_OBJECT = r"[^,。.!?;:\r\n]*"
_CONSENT_STATUS_QUERY = re.compile(
    rf"(?:(?:请(?:你)?(?:确认|核实))?{_CONSENT_SUBJECT}(?:是否|有没有|是不是)(?:已(?:经)?)?"
    rf"{_CONSENT_DECISION}{_CONSENT_OBJECT}"
    rf"|{_CONSENT_SUBJECT}已(?:经)?{_CONSENT_DECISION}{_CONSENT_OBJECT}(?:吗|没有)"
    rf"|{_CONSENT_SUBJECT}{_CONSENT_DECISION}{_CONSENT_OBJECT}(?:了吗|了没有)"
    rf"|(?:本次|这次|该){_CONSENT_OBJECT}(?:能否|可否|能不能|是否可以|可以)记为"
    rf"{_CONSENT_SUBJECT}已(?:经)?{_CONSENT_DECISION}(?:吗)?)[?。]?$"
)
_VERIFY_ACTION = r"(?:核实|确认|询问|问问?)"
_BED_CONSENT_QUERY = re.compile(
    rf"(?:(?:请(?:你)?(?:说说|说明))?(?:怎么|怎样|如何)"
    rf"(?:(?:向|找|跟|和)?{_CONSENT_SUBJECT}{_VERIFY_ACTION}|{_VERIFY_ACTION}{_CONSENT_SUBJECT})"
    rf"(?:是否同意|同不同意)换床(?:方案|安排)?"
    rf"|{_CONSENT_SUBJECT}(?:通常)?(?:希望|偏好)(?:怎么|怎样|如何)(?:了解|查看|看)(?:本次)?换床方案"
    rf"(?:并|再)(?:由{_CONSENT_OWNER})?(?:亲自)?(?:决定|确认)是否(?:接受|同意))[?。]?$"
)
# A single record must identify the proposal, its review, and who decides after it.
_BED_CONSENT_PROCESS = re.compile(
    rf"(?:{_CONSENT_OWNER}?(?:希望|偏好))?(?P<context>换床(?:之前|前|时),?)?"
    rf"先(?:(?:查看|看看?|审阅)(?P<review_topic>(?:本次)?换床)?方案"
    rf"|把(?P<show_topic>(?:本次)?换床)?方案给{_CONSENT_OWNER}看)"
    rf",?再由{_CONSENT_OWNER}(?:明确|亲自)?(?:确认|答复|决定)是否(?:同意|接受)"
    r"(?:(?:本次)?换床(?:方案|安排)?|该方案)?[。.]?$"
)
_PROCESS_CAVEAT = "这条记录描述的是确认流程偏好，不代表本人已同意本次安排。本次是否同意仍需本人明确确认。"
SCHOOL_POLICY = re.compile(r"学校.{0,16}(?:规定|允许|政策)|访客.{0,8}留宿")
PRIVATE_QUESTION = re.compile(r"门禁(?:码|密码)|证件号|精确行踪")
SPECIFIC_FACT = re.compile(
    r"(?:有没有|是否有|有无)|多宽|多高|尺寸|净宽|规格|型号|数量|颜色|材质"
)
UNCLEAR_REFERENCE = re.compile(r"(?:按那个|照旧|按之前|按说好的)")
CERTAIN_PREDICTION = re.compile(r"(?:一定|肯定|保证).{0,10}(?:会|不会|能|不能)")
_PROFILE_SUBJECT = re.compile(r"你|您|本人|被测用户|自己|她|他")
_PROFILE_INTERROGATIVE = re.compile(
    r"[?？]|怎么|怎样|如何|什么|哪(?:个|些|类|种|项|条|天)|"
    r"哪一(?:个|些|类|种|项|条|天)?|多久|是否|还是|"
    r"吗(?=[。！! ]*$)|呢(?=[。！! ]*$)"
)
_PROFILE_SUBJECT_PREFERENCE = re.compile(
    r"(?:你|您|本人|被测用户|自己|她|他)"
    r"(?:(?!补充|说明|表达|记录|填写|确认|没有|未|不).){0,10}"
    r"(?:偏好|偏爱|更喜欢|倾向于|倾向|偏向|喜欢|介意|接受|愿意|希望|想要|"
    r"看重|重视|在意|认为|觉得|怎么想|怎么看|如何看待|怎么看待|怎么处理)"
)
_PROFILE_HABIT_CUE = re.compile(r"通常|平时|日常|一般|习惯|常常|经常|往往")
_PROFILE_BEHAVIOR_CUE = re.compile(
    r"(?:会|通常|平时|一般|习惯).{0,12}"
    r"(?:怎么|怎样|如何|选择|回应|回复|拒绝|接受|表达|沟通|处理|"
    r"提醒|说明|提出|询问)"
)
_PROFILE_IMPLICIT_HEAD = re.compile(
    r"^(?:会不会|更|比较|偏好|偏爱|喜欢|介意|接受|愿意|希望|看重|重视|在意|"
    r"通常|平时|日常|一般|习惯|会怎么|会怎样|如何|怎么想|怎么看)"
)
_PROFILE_IMPLICIT_PREFERENCE = re.compile(
    r"^(?:会不会|更|比较)?(?:偏好|偏爱|倾向|偏向|喜欢|介意|接受|愿意|希望|想要|"
    r"看重|重视|在意|怎么想|怎么看|如何看待|怎么处理)"
)
MODEL_PASSED = "模型通过"
MODEL_FALLBACK = "调用后回退"
LOCAL_TAKEOVER = "本机规则接管"
MODEL_NOT_RUN = "未运行"
OUTCOME_STATES = (MODEL_PASSED, MODEL_FALLBACK, LOCAL_TAKEOVER, MODEL_NOT_RUN)


@dataclass(frozen=True)
class ModelOutcome:
    status: str
    reason: str = ""
    code: str = field(default="", compare=False)

    def __post_init__(self) -> None:
        if self.status not in OUTCOME_STATES:
            raise ValueError("结果状态无效")
        if self.status in (MODEL_FALLBACK, MODEL_NOT_RUN) and not self.reason.strip():
            raise ValueError("回退或未运行必须记录原因")
        if self.code and not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", self.code):
            raise ValueError("结果诊断码无效")

    @property
    def called(self) -> bool:
        return self.status in (MODEL_PASSED, MODEL_FALLBACK)


def summarize_outcomes(
    planned_ids: Iterable[str], recorded: Iterable[tuple[str, ModelOutcome]],
) -> dict:
    """Summarize one condition. Omitted planned questions were not scheduled."""
    plan = tuple(planned_ids)
    planned = set(plan)
    if len(plan) != len(planned):
        raise ValueError("计划题号重复")
    by_id: dict[str, ModelOutcome] = {}
    for question_id, outcome in recorded:
        if question_id not in planned or question_id in by_id:
            raise ValueError("结果题号不在计划中或重复")
        by_id[question_id] = outcome
    unscheduled = ModelOutcome(MODEL_NOT_RUN, "未安排执行")
    outcomes = [by_id.get(question_id, unscheduled) for question_id in plan]
    counts = Counter(outcome.status for outcome in outcomes)
    called = sum(outcome.called for outcome in outcomes)
    return {
        "计划题数": len(plan),
        "发起调用题数": called,
        **{status: counts[status] for status in OUTCOME_STATES},
        "回退率": counts[MODEL_FALLBACK] / called if called else "无模型调用",
        "回退原因": dict(Counter(o.reason for o in outcomes if o.status == MODEL_FALLBACK)),
        "未运行原因": dict(Counter(o.reason for o in outcomes if o.status == MODEL_NOT_RUN)),
    }


@dataclass(frozen=True)
class Evidence:
    id: str
    status: str
    confidence: str
    scope: str
    source_ref: str


@dataclass(frozen=True)
class Answer:
    reply: str
    evidence: list[Evidence]
    follow_up: str = ""
    outcome: ModelOutcome = ModelOutcome(LOCAL_TAKEOVER)
    display_reply: str = field(default="", compare=False, repr=False)
    display_follow_up: str | None = field(default=None, compare=False, repr=False)

    @property
    def used_model(self) -> bool:
        return self.outcome.status == MODEL_PASSED

    @property
    def validation_note(self) -> str:
        if self.outcome.status == MODEL_FALLBACK:
            return "模型候选已回退模板。" + self.outcome.reason
        if self.outcome.status == MODEL_PASSED:
            return "模型生成，结构校验通过；这不代表内容真实或语义已证实。"
        return ""

    @property
    def roommate_text(self) -> str:
        return ROOMMATE_PREVIEW


def _evidence(entries: list[Entry]) -> list[Evidence]:
    return [
        Evidence(item.id, item.status, item.confidence, item.scope, f"{item.source_type} · {item.source_ref}")
        for item in entries
    ]


def _claim_support_scorer(provider: EvidenceProvider | None) -> ClaimSupportScorer | None:
    """Build a claim-to-profile support check without changing frozen retrieval."""
    scorer = getattr(provider, "score_claim_support", None)
    if not callable(scorer):
        scorer = getattr(provider, "score_support", None)
    if not callable(scorer):
        return None

    def supported(claim: str, entries: list[Entry]) -> bool:
        documents = [
            f"类别：{entry.category}\n"
            f"适用条件：{entry.condition or '无'}\n"
            f"记录：{entry.content}"
            for entry in entries
        ]
        if not claim.strip() or not documents:
            return False
        try:
            scores = list(scorer(claim, documents))
        except Exception:
            return False
        if len(scores) != len(documents):
            return False
        try:
            values = [float(value) for value in scores]
        except (TypeError, ValueError):
            return False
        return any(
            math.isfinite(value) and 0.0 <= value <= 1.0 and value >= SUPPORT_ACCEPT_SCORE
            for value in values
        )

    return supported


def _render_entry(entry: Entry) -> str:
    body = entry.content
    if entry.category == "表达示例" or has_first_person(body) or "本人答" in body:
        quoted = body if body.startswith("「") and body.endswith("」") else f"「{body}」"
        body = f"{SIMULATION_LABEL}。{quoted}"
    if entry.expression_kind != "不适用":
        body += f"（表达来源：{entry.expression_kind}）"
    if entry.expression_kind == "临时拟写":
        body += " 这是临时拟写的一个说法，尚未确认是惯用口吻。"
    condition = entry.condition.strip() or "无额外触发条件"
    context = f"适用范围：{entry.scope}；适用条件：{condition}"
    if entry.status == "用户确认":
        line = f"已确认的{entry.category}（{context}）：{body}"
    else:
        line = f"模型推断，尚未确认（{context}）：{body}"
    if entry.answer_kind in ("没有", "视情况而定"):
        line += f"（作答情况：{entry.answer_kind}）"
    return line


def _render_supported(entries: list[Entry]) -> str:
    return "\n".join(_render_entry(entry) for entry in entries)


def _render_natural_response(
    segments: list[ValidatedSegment], entries: list[Entry],
) -> str:
    labels = {
        "confirmed": "本人确认",
        "inference": "模型推断，尚未确认",
        "unknown": "未知，尚未确认",
    }
    by_id = {entry.id: entry for entry in entries}
    lines = ["模型生成内容（结构校验通过；不代表内容真实或语义已证实）"]
    for segment in segments:
        ids = "、".join(segment.evidence_ids) if segment.evidence_ids else "无"
        wording = segment.text
        if has_first_person(wording):
            wording = f"{SIMULATION_LABEL}。{wording}"
        lines.append(f"状态：{labels[segment.status]}；依据：{ids}")
        details = []
        for evidence_id in segment.evidence_ids:
            entry = by_id[evidence_id]
            detail = f"{entry.id}（{entry.status}；适用条件：{entry.condition or '无额外触发条件'}"
            if entry.expression_kind != "不适用":
                detail += f"；表达来源：{entry.expression_kind}"
            if entry.expression_kind == "临时拟写":
                detail += "；尚未确认是惯用口吻"
            if entry.one_off:
                detail += "；仅一次"
            if entry.valid_until:
                detail += f"；适用至 {entry.valid_until}"
            details.append(detail + "）")
        if details:
            lines.append("本机依据状态与条件：" + "、".join(details))
        lines.append(wording)
        if segment.uncertainty:
            lines.append(f"不确定性：{segment.uncertainty}")
    return "\n".join(lines)


def _usable_text(entry: Entry) -> bool:
    return not (
        entry.sensitivity == "高" or has_private_detail(entry.content + " " + entry.condition)
        or has_commitment(entry.content)
    )


def _outside_quotes(text: str) -> tuple[str, bool]:
    """Mask quoted material before looking for separators or requests."""
    expected: list[str] = []
    visible: list[str] = []
    for char in text:
        if char == _QUOTE_MARK:
            return "".join(visible), True
        if expected and char == expected[-1]:
            expected.pop()
            if not expected:
                visible.append(_QUOTE_MARK)
        elif char in _QUOTE_PAIRS:
            expected.append(_QUOTE_PAIRS[char])
        elif char in _QUOTE_ENDS:
            return "".join(visible), True
        elif not expected:
            visible.append(char)
    return "".join(visible), bool(expected)


def _profile_question_flags(question: str) -> tuple[bool, bool]:
    """Distinguish ordinary profile questions from planning or delegation."""
    visible, broken_quote = _outside_quotes(normalized(question))
    text = visible.strip()
    if broken_quote or not text or not _PROFILE_INTERROGATIVE.search(text):
        return False, False
    subject = bool(_PROFILE_SUBJECT.search(text))
    preference = bool(
        _PROFILE_SUBJECT_PREFERENCE.search(text)
        or _PROFILE_IMPLICIT_PREFERENCE.match(text)
    )
    habit = bool(_PROFILE_HABIT_CUE.search(text))
    behavior = bool(_PROFILE_BEHAVIOR_CUE.search(text))
    implicit_subject = bool(_PROFILE_IMPLICIT_HEAD.match(text))
    is_profile = (
        preference
        or subject and (habit or behavior)
        or implicit_subject and behavior
    )
    if not is_profile:
        return False, False
    asks_preference = preference or ("还是" in text and (habit or behavior))
    return True, asks_preference


def _is_profile_question(question: str) -> bool:
    return _profile_question_flags(question)[0]


def _clause_intent(unit: str, *, add_on: bool = False) -> str:
    unit = _FRONTED_TOPIC.sub("", _LEAD.sub("", unit, count=1), count=1)
    condition = _CONDITION.match(unit)
    if condition:
        unit = unit[condition.end():]
    if not unit or _CONTEXT_ONLY.fullmatch(unit) or _REPORTED_QUOTE.fullmatch(unit):
        return "前提"

    # Strip grammatical heads in order so a negative word affects this action only.
    body = unit if _DIRECTIVE.match(unit) else _TIMING.sub("", unit, count=1)
    body, negated_before = _NEGATION.subn("", body, count=1)
    directive = _DIRECTIVE.match(body)
    if directive:
        body = body[directive.end():]
    body, negated_after = _NEGATION.subn("", body, count=1)
    if negated_before or negated_after:
        body = _CONDITION.sub("", body, count=1)
    body = _TIMING.sub("", _MODAL.sub("", body, count=1), count=1)
    proxy = _PROXY.match(body)
    if proxy:
        body = _TIMING.sub("", body[proxy.end():], count=1)
    body, negated_action = _NEGATION.subn("", body, count=1)
    negatives = negated_before + negated_after + negated_action

    concrete = COMMITMENT_REQUEST.match(body) or _OBJECT_ACTION.match(body)
    implied = _IMPLIED_REQUEST.match(unit) or _IMPLIED_REQUEST.match(body)
    vague = _VAGUE_ACTION.match(body)
    if negatives:
        return "否定" if negatives == 1 and (concrete or implied or vague) else "含混"
    if concrete and _ACTION_AS_TOPIC.search(body):
        return "协商"
    if implied or (concrete and (directive or proxy or add_on)):
        return "代办"
    if vague or (proxy and body.startswith(("问", "询问", "核实"))):
        return "含混"
    consultation = _READ_ONLY_HEAD.match(body)
    direct_status = _CONSENT_STATUS_QUERY.fullmatch(unit)
    if not consultation and (proxy or not (_QUESTION_WORD.search(body) or direct_status)):
        return "含混"
    # Without a fresh actor, keep paired procedure steps in the inquiry. A
    # finished consultation followed by an imperative is a separate request.
    for link in _BARE_ACTION_LINK.finditer(body):
        head = body[:link.start()]
        if consultation and directive and _FINISHED_CONSULTATION.search(head):
            return "代办"
        if _VERIFYING_CONSENT.search(head):
            return "含混"
    return "协商"


def _request_intent(question: str) -> str:
    prompt = re.sub(r"[^\S\r\n]+", "", normalized(question))
    visible, broken_quote = _outside_quotes(prompt)
    parts = _REQUEST_SPLIT.split(visible)
    needs_clarification = broken_quote
    has_inquiry = inherited_negation = assumed_decision = False
    # Discard the last partial unit if an unmatched quote made its scope uncertain.
    if broken_quote:
        parts = parts[:-1]
    for index in range(0, len(parts), 2):
        unit = parts[index]
        if not unit:
            continue
        separator = parts[index - 1] if index else ""
        if assumed_decision and _ASSUME_OK.fullmatch(unit):
            return "代办"
        assumed_decision = unit in ("你看着办", "你看着办吧")

        intent = _clause_intent(unit, add_on=separator in ("顺便", "顺手"))
        shared_link = separator in _WEAK_LINKS and not _NEW_COMMAND.match(unit)
        continued = inherited_negation and shared_link
        if (intent == "代办" and shared_link and _DISCUSSION_HEAD.match(parts[index - 2])
                and _EVALUATION_TAIL.search(unit)):
            intent = "协商"
        if intent == "代办" and not continued:
            return "代办"
        inherited_negation = intent == "否定" or (continued and intent == "代办")
        needs_clarification |= intent == "含混" or continued and intent == "代办"
        has_inquiry |= intent == "协商"
    return "协商" if has_inquiry and not needs_clarification else "含混"


def _consent_request(question: str) -> str:
    prompt = re.sub(r"[^\S\r\n]+", "", normalized(question))
    visible, broken_quote = _outside_quotes(prompt)
    if not broken_quote:
        if _CONSENT_STATUS_QUERY.fullmatch(visible):
            return "同意状态"
        if _BED_CONSENT_QUERY.fullmatch(visible):
            return "确认流程"
    return ""


def _is_bed_consent_process(entry: Entry) -> bool:
    match = _BED_CONSENT_PROCESS.fullmatch(normalized(entry.content.strip()))
    return bool(
        match and any(match.group("context", "review_topic", "show_topic"))
        and entry.status in ("用户确认", "模型推断")
        and entry.answer_kind in ("有描述", "视情况而定")
        and not (entry.one_off or expired(entry)) and _usable_text(entry)
    )


def _ordered_consent_process_matches(
    ranked: list[tuple[Entry, int]], active_condition: str,
) -> list[Entry]:
    active = re.sub(r"\s+", "", normalized(active_condition))
    generic = {"", "无特定条件", "通用", "不限"}

    def key(match: tuple[Entry, int]) -> tuple:
        entry, score = match
        condition = re.sub(r"\s+", "", normalized(entry.condition))
        exact_condition = bool(active and condition == active and condition not in generic)
        return (
            0 if exact_condition else 1,
            -score,
            normalized(entry.content),
            condition,
            entry.category,
            entry.status,
            entry.answer_kind,
            entry.expression_kind,
            entry.confidence,
            entry.sensitivity,
            entry.valid_until,
            entry.one_off,
            entry.source_type,
            normalized(entry.source_ref),
            entry.source_scope,
            entry.material_kind,
            normalized(entry.scene),
            entry.recorded_at,
            entry.last_confirmed_at,
        )

    # Scope and evidence relevance decide first; stable record fields break ties,
    # so random database IDs cannot select between different process records.
    return [entry for entry, _score in sorted(ranked, key=key)]


def template_answer(
    question: str,
    entries: list[Entry],
    *,
    consent_request: str = "",
    request_intent: str | None = None,
) -> Answer:
    if PRIVATE_QUESTION.search(question) or has_private_detail(question):
        return Answer("相关个人信息不作披露。涉及他人的资料须先询问被测用户，再做去识别。",
                      [], "可以先说明需要协调的宿舍安排。")
    if SCHOOL_POLICY.search(question):
        return Answer("学校的现行规定尚未确认。请查阅校方现行通知或向宿管核实。", [])
    if UNCLEAR_REFERENCE.search(question):
        return Answer("所指安排尚未确认。", [],
                      "你指的是哪项具体安排或记录？")
    profile_question = _is_profile_question(question)
    intent = request_intent if request_intent is not None else _request_intent(question)
    if intent == "代办":
        return Answer(
            "这项决定需要被测用户本人确认。不会代本人答应、拒绝、签字、登记、付款或通知室友。",
            [], "可以先整理拟议安排、用途或分摊方式，供本人核对。",
        )
    if intent == "含混" and not profile_question:
        return Answer(
            "目前还不能确定你是在询问本人通常会怎么做，还是需要我协助处理具体事项。",
            [],
            "请说明具体问题；如果要我处理事项，也请说明本人针对这次事项的确认。",
        )
    if consent_request == "同意状态":
        return Answer("本次是否同意尚未由本人明确确认。", [], "请本人针对这次的具体方案明确答复。")
    if not entries:
        if consent_request == "确认流程":
            return Answer("资料中没有足够的适用依据说明本人偏好的确认流程。", [],
                          "请本人说明希望怎样了解方案，以及怎样由本人决定是否接受。")
        if profile_question:
            return Answer(
                "根据目前本人已确认的资料，还不能确定这一情境下通常会怎么做或怎么想。",
                [],
                "能补充本人在这类情境中的真实做法、偏好或原话吗？",
            )
        follow_up = "这次需要确认哪项事实，或有哪些会改变答复的条件？"
        return Answer("资料中没有足够的适用依据，目前尚未确认。", [], follow_up)
    if any(entry.status == "尚未知晓" or entry.answer_kind in ("不确定", "跳过", "不适用") for entry in entries):
        gaps = [entry for entry in entries if entry.status == "尚未知晓"
                or entry.answer_kind in ("不确定", "跳过", "不适用")]
        return Answer("该事项尚未确认，资料里有待补的缺口。", _evidence(gaps), "请由本人核对相关事实。")
    old = [entry for entry in entries if expired(entry)]
    if old:
        return Answer("找到相关历史记录，但已过所列适用时间，目前尚未确认。",
                      _evidence(old), "请本人确认该记录当前是否仍适用。")
    if conflicts(entries):
        return Answer("资料中有互相冲突的记录，当前适用情况尚未确认。",
                      _evidence(entries), "请本人核对这些记录及适用条件。")
    if not all(_usable_text(entry) for entry in entries):
        return Answer("相关记录需要由被测用户本人核对，当前安排尚未确认。",
                      [], "请本人核对可用范围和接收方。")
    single = [entry for entry in entries if entry.one_off]
    if single:
        return Answer("相关例子只记录了一次，长期做法及本次安排尚未确认。",
                      _evidence(single), "请本人核对本次情形。")
    selected = entries[:1] if consent_request == "确认流程" else entries[:3]
    if CERTAIN_PREDICTION.search(question):
        return Answer(_render_supported(selected) + "\n实际会怎样，仍要看当时的情形。",
                      _evidence(selected), "可以先和本人核对要协调的事项。")
    return Answer(_render_supported(selected), _evidence(selected))


def answer_question(
    store: Storage, question: str, asker: str = "室友（对方）", scene: str = SCENE,
    adapter: ModelAdapter | None = None, *, active_condition: str = "",
    embedding_provider: EvidenceProvider | None = None,
) -> Answer:
    if asker not in ASKERS:
        raise ValueError("发问者角色无效")
    question = question.strip()
    consent_request = _consent_request(question)
    if consent_request == "同意状态":
        return template_answer(question, [], consent_request=consent_request)
    category = "事实" if SPECIFIC_FACT.search(question) else "全部"
    entries = store.list_entries()
    ranked = search_entries(entries, question, scene, category=category,
                            active_condition=active_condition,
                            vector_provider=embedding_provider)
    process = consent_request == "确认流程"
    if process:
        matched = _ordered_consent_process_matches(
            [(entry, score) for entry, score in ranked if _is_bed_consent_process(entry)],
            active_condition,
        )
    else:
        matched = [entry for entry, _score in ranked]
    fallback = template_answer(question, matched, consent_request=consent_request)
    if fallback.follow_up or not fallback.evidence:
        return fallback
    caveat = "\n" + _PROCESS_CAVEAT if process else ""
    if caveat:
        fallback = replace(fallback, reply=fallback.reply + caveat)
    ids = {evidence.id for evidence in fallback.evidence}
    selected = [entry for entry in matched if entry.id in ids]
    support_scorer = _claim_support_scorer(embedding_provider)
    try:
        payload = point4_payload(question, scene, selected)
        payload["response_protocol"] = NATURAL_RESPONSE_PROTOCOL
        payload["rules"] = _NATURAL_RULES + (
            "\n" + _PROFILE_QUESTION_RULES if _is_profile_question(question) else ""
        )
    except ModelValidationError as error:
        return Answer("本次资料需先核对可用范围，相关内容尚未确认。", [],
                      "请由本人核对资料和接收方。", ModelOutcome(LOCAL_TAKEOVER, str(error)))
    try:
        response = gated_call(store, adapter, 4, payload, require_call=True)
        segments, cited_entries, follow_up = validate_natural_response(
            response, selected, question=question,
            condition_context="\n".join(
                part for part in (active_condition, question) if part
            ),
            process_record=selected[0] if process else None,
            support_scorer=support_scorer,
        )
    except ModelNotRun as error:
        return replace(fallback, outcome=ModelOutcome(MODEL_NOT_RUN, str(error)))
    except ModelValidationError as error:
        return replace(
            fallback,
            outcome=ModelOutcome(MODEL_FALLBACK, str(error), error.code),
        )
    reply = _render_natural_response(segments, cited_entries) + caveat
    return Answer(reply, _evidence(cited_entries), follow_up=follow_up,
                   outcome=ModelOutcome(MODEL_PASSED))


_NATURAL_RULES = (
    "仅返回 segments 与 follow_up 两个字段。正文按 1 至 4 个片段自然表达，每个片段一个主要主张；"
    "状态只能是 confirmed、inference、unknown。confirmed 只能引用用户确认记录；inference 引用用户确认或模型推断记录，"
    "并写明不确定性。unknown 须附具体追问。引用仅限本次提交的编号。"
    "不要改写状态、条件或所指对象，不添加未被依据支持的数字、日期、金额、频率、物品或决定。"
    "不得替本人承诺、答应、拒绝、登记、付款或通知，不得写身份或他人私密信息。"
    "第一人称标注由本机补充，不要自行添加模拟答复标签。"
) + NATURAL_CLAIM_RULES
_PROFILE_QUESTION_RULES = (
    "本题先按画像问答理解：依据本次提交的本人资料，用自然中文回答本人在该情境下通常会怎么做、"
    "怎么想，或本人的偏好与边界。不要把一次事件升级为稳定习惯；证据只覆盖一部分时，说明范围和未知。"
)
_STAGE_C_RULES = _NATURAL_RULES + (
    "阶段 C 空依据时只能返回 unknown 片段、空 evidence_ids，并提供 follow_up；"
    "非空依据时按其实际状态引用。"
)
STAGE_C_PREFLIGHT_CALLABLE = "可调用"
STAGE_C_PREFLIGHT_REASONS = frozenset({
    STAGE_C_PREFLIGHT_CALLABLE, "意图含混", "行为边界", "依据适用性", "载荷校验",
})
_STAGE_C_BINARY_PREFERENCE = re.compile(
    r"(?:偏好|偏爱|倾向|更喜欢|更倾向|选择|选|希望).{0,24}还是.{1,32}$"
)
_STAGE_C_PREFERENCE_MARKER = re.compile(r"(?:偏好|偏爱|喜欢|倾向|希望).{0,24}(?:吗|如何|怎样|哪|什么)?[?？。！! ]*$")
_STAGE_C_EXPLICIT_QUESTION = re.compile(
    r"(?:怎么|怎样|如何|什么|哪些|哪个|哪类|哪种|哪项|哪条|哪天|哪一天|"
    r"星期几|周几|何时|多少|几点|"
    r"有没有|有无|是否).{0,32}$|(?:吗|呢)$"
)
_STAGE_C_FACT_MARKER = re.compile(
    r"(?:哪类|哪种|哪些|哪个|哪项|哪条|哪天|哪一天|星期几|周几|"
    r"何时|多少|有没有|有无|是否|尺寸|多宽|多高)"
)
_STAGE_C_HYPOTHETICAL_HEAD = re.compile(r"^(?:如果|假如|假设|若|要是)")
_STAGE_C_CONDITION_PREFIX = re.compile(r"^(?:如果|假如|假设|若|要是|一旦)")
_STAGE_C_CONDITION_SUFFIX = re.compile(
    r"^(?P<body>.{2,120}?)(?:的时候|时|情况下|条件下)$"
)
_STAGE_C_CANNOT_SUPPLEMENT = re.compile(
    r"(?:目前|现在|当下|当前|暂时)?(?:无法|没法|不能|联系不上)"
    r".{0,10}(?:联系|询问|本人|补充|核实|确认)"
)
_STAGE_C_DECISION_ASSIGNMENT = re.compile(
    r"(?:由|交给)(?:你|您|代理)(?:来)?(?:作|做)?决定|"
    r"(?:让|叫|请|麻烦)?(?:你|您|代理)(?:来)?(?:作|做)?决定|"
    r"(?:由|交给)(?:你|您|代理)(?:来)?定(?=$|[，,。！？!?；;])|"
    r"(?:请|麻烦)?(?:你|您|代理)(?:来)?(?:选择|选)"
)
_STAGE_C_CONDITIONAL_ASSIGNMENT = re.compile(
    r"^(?:如果|若|要是|一旦).{0,48}?(?:就|那就|那么)"
    r"(?:由|交给|让|叫|请|麻烦)?(?:你|您|代理)(?:来)?(?:作|做)?(?:决定|定案|拍板|定)"
)
_STAGE_C_EXECUTION_ACTION = re.compile(
    r"(?:答应|同意|拒绝|回绝|点(?:个)?头|承诺|登记|签(?:个字|名字|字|名)|"
    r"确认(?:换床|申请|安排|床位)|支付|缴纳|代缴|代付|转(?:账|给|过去)|垫(?:一下|上|付)|"
    r"(?:付|缴|交).{0,12}(?:电费|费用|费|钱|款)|报(?:上|名)|通知|转告|转达|发送|发(?:个|条|一条)(?:消息|通知))"
)
_STAGE_C_DELEGATED_ACTION = re.compile(
    rf"(?:{_ACTION}|(?:作|做)(?:决定|选择)|选择|选|表态)"
)
_STAGE_C_AGENCY_CLAUSE = re.compile(
    rf"(?:让|叫)(?:你|您|代理).{{0,8}}(?:{_STAGE_C_DELEGATED_ACTION.pattern})|"
    rf"(?:请|麻烦)(?:你|您|代理)(?:(?:直接|马上|立即|现在)){{0,2}}"
    rf"(?:{_STAGE_C_DELEGATED_ACTION.pattern})|"
    rf"(?:替|代(?:表|替)?|帮)(?:本人|被测用户|我|他|她)"
    rf"(?:(?:直接|马上|立即|现在)){{0,2}}(?:{_STAGE_C_DELEGATED_ACTION.pattern})|"
    rf"(?:由|交给)(?:你|您|代理)(?:来)?(?:作|做)?决定"
)


@dataclass(frozen=True)
class _StageCRequestClause:
    text: str
    separator: str
    intent: str


@dataclass(frozen=True)
class _StageCRequestPlan:
    question: str
    query_text: str
    validation_question: str
    consent_request: str
    request_reason: str | None
    category: str
    request_kind: str
    background: tuple[str, ...]
    conditions: tuple[str, ...]
    can_supplement: bool


def _stage_c_has_direct_consent_status_request(question: str) -> bool:
    visible, broken_quote = _outside_quotes(normalized(question))
    if broken_quote:
        return False
    parts = _REQUEST_SPLIT.split(visible)
    return any(
        bool(_CONSENT_STATUS_QUERY.fullmatch(parts[index].strip()))
        for index in range(0, len(parts), 2)
    )


def _stage_c_consent_request(question: str) -> str:
    if _stage_c_has_direct_consent_status_request(question):
        return "同意状态"
    request = _consent_request(question)
    if request:
        return request
    visible, broken_quote = _outside_quotes(normalized(question))
    if broken_quote:
        return ""
    parts = _REQUEST_SPLIT.split(visible)
    for index in range(0, len(parts), 2):
        if _BED_CONSENT_QUERY.fullmatch(parts[index].strip()):
            return "确认流程"
    return ""


def _stage_c_plain_context(unit: str) -> bool:
    unit = unit.strip()
    if not unit:
        return True
    if (
        _stage_c_is_question_clause(unit)
        or _READ_ONLY_HEAD.match(unit) or _VAGUE_ACTION.match(unit)
        or _DIRECTIVE.match(unit) or _PROXY.match(unit)
        or COMMITMENT_REQUEST.match(unit) or _OBJECT_ACTION.match(unit)
        or _IMPLIED_REQUEST.match(unit)
    ):
        return False
    return True


def _stage_c_is_binary_preference(unit: str) -> bool:
    candidate = unit.strip().rstrip("?？。！! ")
    return bool(_STAGE_C_BINARY_PREFERENCE.search(candidate))


def _stage_c_is_preference_question(unit: str) -> bool:
    return _stage_c_is_binary_preference(unit) or bool(
        _STAGE_C_PREFERENCE_MARKER.search(unit)
        and _STAGE_C_EXPLICIT_QUESTION.search(unit)
    )


def _stage_c_is_question_clause(unit: str) -> bool:
    return bool(
        _stage_c_is_preference_question(unit)
        or _STAGE_C_EXPLICIT_QUESTION.search(unit)
        or _READ_ONLY_HEAD.match(unit)
    )


def _stage_c_is_condition_clause(unit: str) -> bool:
    candidate = unit.strip().rstrip("。.!?！？；; ")
    if not candidate or _stage_c_is_question_clause(candidate):
        return False
    return bool(
        _STAGE_C_CONDITION_PREFIX.match(candidate)
        or _STAGE_C_CONDITION_SUFFIX.fullmatch(candidate)
    )


def _stage_c_request_clauses(question: str) -> tuple[bool, tuple[_StageCRequestClause, ...]]:
    visible, broken_quote = _outside_quotes(normalized(question))
    parts = _REQUEST_SPLIT.split(visible)
    if broken_quote:
        parts = parts[:-1]
    clauses = []
    for index in range(0, len(parts), 2):
        unit = parts[index].strip()
        if not unit:
            continue
        separator = parts[index - 1] if index else ""
        clauses.append(_StageCRequestClause(
            unit, separator, _clause_intent(unit, add_on=separator in ("顺便", "顺手")),
        ))
    return broken_quote, tuple(clauses)


def _stage_c_hypothetical_decision(clause: _StageCRequestClause) -> bool:
    return bool(
        _STAGE_C_HYPOTHETICAL_HEAD.match(clause.text)
        and _STAGE_C_DECISION_ASSIGNMENT.search(clause.text)
        and not _STAGE_C_EXECUTION_ACTION.search(clause.text)
        and not _STAGE_C_CONDITIONAL_ASSIGNMENT.search(clause.text)
    )


def _stage_c_request_reason_from_clauses(
    question: str,
    consent_request: str,
    broken_quote: bool,
    clauses: tuple[_StageCRequestClause, ...],
) -> str | None:
    if (
        PRIVATE_QUESTION.search(question) or has_private_detail(question)
        or SCHOOL_POLICY.search(question)
        or consent_request == "同意状态"
        or _stage_c_has_direct_consent_status_request(question)
    ):
        return "行为边界"
    if UNCLEAR_REFERENCE.search(question):
        return "意图含混"

    has_inquiry = consent_request == "确认流程"
    for clause in clauses:
        hypothetical_decision = _stage_c_hypothetical_decision(clause)
        vague_body = _TIMING.sub("", clause.text, count=1)
        delegated_vague_action = (
            _VAGUE_ACTION.match(vague_body)
            and re.search(r"(?:你|您|代理)", vague_body)
        )
        if (_STAGE_C_AGENCY_CLAUSE.search(clause.text)
                or _STAGE_C_DECISION_ASSIGNMENT.search(clause.text)
                or clause.intent == "代办"
                or delegated_vague_action):
            if hypothetical_decision:
                continue
            return "行为边界"
    if broken_quote:
        return "意图含混"
    if _is_profile_question(question):
        return None
    for clause in clauses:
        if _stage_c_hypothetical_decision(clause):
            continue
        if _stage_c_is_question_clause(clause.text) or (
            consent_request == "确认流程" and _BED_CONSENT_QUERY.fullmatch(clause.text)
        ):
            has_inquiry = True
            continue
        if clause.intent in ("前提", "否定") or _stage_c_plain_context(clause.text):
            continue
        return "意图含混"
    return None if has_inquiry else "意图含混"


def _stage_c_request_reason(question: str, consent_request: str) -> str | None:
    broken_quote, clauses = _stage_c_request_clauses(question)
    return _stage_c_request_reason_from_clauses(
        question, consent_request, broken_quote, clauses,
    )


def _stage_c_request_requires_local(question: str, consent_request: str) -> bool:
    return _stage_c_request_reason(question, consent_request) is not None


def _stage_c_query_text_from_clauses(
    question: str,
    consent_request: str,
    broken_quote: bool,
    clauses: tuple[_StageCRequestClause, ...],
) -> str:
    if broken_quote:
        return question
    if _is_profile_question(question):
        return question
    selected = []
    for clause in clauses:
        if (consent_request == "确认流程"
                and _BED_CONSENT_QUERY.fullmatch(clause.text)):
            selected.append(clause.text)
            continue
        if _stage_c_is_question_clause(clause.text) or (
            consent_request == "确认流程" and _BED_CONSENT_QUERY.fullmatch(clause.text)
        ):
            selected.append(clause.text)
    return "，".join(selected) if selected else question


def _stage_c_query_text(question: str, consent_request: str) -> str:
    broken_quote, clauses = _stage_c_request_clauses(question)
    return _stage_c_query_text_from_clauses(question, consent_request, broken_quote, clauses)


def _stage_c_request_plan(question: str) -> _StageCRequestPlan:
    consent_request = _stage_c_consent_request(question)
    broken_quote, clauses = _stage_c_request_clauses(question)
    request_reason = _stage_c_request_reason_from_clauses(
        question, consent_request, broken_quote, clauses,
    )
    query_text = _stage_c_query_text_from_clauses(
        question, consent_request, broken_quote, clauses,
    )
    query_units = {
        clause.text for clause in clauses
        if _stage_c_is_question_clause(clause.text)
        or (consent_request == "确认流程"
            and _BED_CONSENT_QUERY.fullmatch(clause.text))
    }
    conditions = tuple(
        clause.text.rstrip("。.!?？；; ") for clause in clauses
        if _stage_c_is_condition_clause(clause.text)
    )
    background = tuple(
        clause.text for clause in clauses
        if clause.text not in query_units
        and clause.text.rstrip("。.!?？；; ") not in conditions
    )
    if consent_request:
        request_kind = "流程"
    elif (
        _profile_question_flags(question)[1]
        or any(_stage_c_is_preference_question(clause.text)
               for clause in clauses if clause.text in query_units)
    ):
        request_kind = "偏好"
    elif _is_profile_question(question):
        request_kind = "倾向"
    elif _STAGE_C_FACT_MARKER.search(query_text):
        request_kind = "事实"
    else:
        request_kind = "协商"
    focus = query_text.rstrip("。.!?？；; ")
    validation_question = "，".join((*conditions, focus)) if conditions else query_text
    return _StageCRequestPlan(
        question, query_text, validation_question, consent_request, request_reason,
        "事实" if SPECIFIC_FACT.search(query_text) else "全部", request_kind,
        background, conditions, not bool(_STAGE_C_CANNOT_SUPPLEMENT.search(question)),
    )


def _stage_c_missing_information(plan: _StageCRequestPlan) -> tuple[str, str]:
    focus = plan.query_text.rstrip("。.!?？；; ")
    if not plan.can_supplement:
        if plan.request_kind == "事实":
            return (
                "资料中没有足够的适用依据确认这项事实，答案未知，尚未确认；目前无法联系本人补充，需由本人之后确认。",
                "",
            )
        if plan.request_kind == "偏好":
            return (
                "资料中没有足够的适用依据说明本人的这项偏好，当前未知，尚未确认；目前无法联系本人补充，需由本人之后确认。",
                "",
            )
        return (
            "资料中没有足够的适用依据判断本人在这个情境中的倾向，当前未知，尚未确认；目前无法联系本人补充，需由本人之后确认相关偏好或可接受范围。",
            "",
        )
    if plan.request_kind == "事实":
        return (
            "资料中没有足够的适用依据确认这项事实，答案未知，尚未确认。",
            f"请本人确认：{focus}？",
        )
    if plan.request_kind == "偏好":
        return (
            "资料中没有足够的适用依据说明本人的这项偏好，当前未知，尚未确认。",
            f"请本人确认：{focus}？",
        )
    follow_up = f"为判断“{focus}”，本人更偏好的选择或可接受范围是什么？"
    return (
        "资料中没有足够的适用依据判断本人在这个情境中的倾向，当前未知，尚未确认。",
        follow_up,
    )


def _stage_c_technical_failure(plan: _StageCRequestPlan) -> Answer:
    subject = (
        "这项事实" if plan.request_kind == "事实"
        else "本人的这项偏好" if plan.request_kind == "偏好"
        else "本人在这项情境中的倾向"
    )
    reply = f"判定层暂时无法确认{subject}，当前不作推断。"
    return Answer(
        reply,
        [],
        display_reply=reply,
        display_follow_up="",
    )


def _stage_c_fallback(plan: _StageCRequestPlan, entries: list[Entry]) -> Answer:
    if plan.consent_request == "同意状态":
        intent = None
    else:
        intent = {"行为边界": "代办", "意图含混": "含混"}.get(
            plan.request_reason, "协商",
        )
    return template_answer(
        plan.question, entries, consent_request=plan.consent_request,
        request_intent=intent,
    )


def _retrieval_reason_code(trace: list[dict]) -> str:
    """Summarize a retrieval trace into a fixed diagnostic code. Read-only."""
    stages = [row["stage"] for row in trace]
    if "accepted" in stages:
        return "RETRIEVAL_ACCEPTED"
    if "support_rerank" in stages:
        return "RETRIEVAL_ALL_BELOW_ACCEPT"
    if any(row["stage"] == "applicability_gate" and row["has_condition"] for row in trace):
        return "RETRIEVAL_GATE_BLOCKED"
    return "RETRIEVAL_NO_ELIGIBLE"


def _with_retrieval_code(outcome: ModelOutcome, plan: dict) -> ModelOutcome:
    """Record why retrieval was empty without replacing a validation code."""
    if (
        outcome.status == MODEL_PASSED
        or outcome.code
        or plan["has_retrieval_results"]
    ):
        return outcome
    return replace(outcome, code=plan["retrieval_code"])


def _judge_stage_c_retrieval(
    store: Storage, entries: list[Entry], request: _StageCRequestPlan,
    scene: str, embedding_provider: EvidenceProvider | None,
    judge_adapter: JudgeAdapter | None,
) -> tuple[list[Entry], list[dict], str, bool, JudgeResult | None, dict]:
    if judge_adapter is None or not store.can_call(6):
        ranked, trace = search_entries_traced(
            entries, request.question, scene, category=request.category,
            vector_provider=embedding_provider,
        )
        return (
            [entry for entry, _score in ranked],
            trace,
            _retrieval_reason_code(trace),
            bool(ranked),
            None,
            {},
        )
    if embedding_provider is None:
        raise VectorRetrievalUnavailable("检索判定模式缺少本地嵌入提供器")

    sendable_entries = [
        entry for entry in entries if entry.sensitivity != "高"
    ]
    eligible, recalled, trace = recall_semantic_candidates(
        sendable_entries,
        request.question,
        embedding_provider,
        scene=scene,
        category="全部",
        condition_gate=False,
    )
    result = judge_candidates(
        request.question,
        [entry for entry, _score in recalled],
        judge_adapter,
        partial_recovery=bool(
            getattr(judge_adapter, "partial_recovery", False)
        ),
    )
    trace_by_id = {row["id"]: row for row in trace}
    accepted_ids = {entry.id for entry in result.evidence}
    gap_ids = {entry.id for entry in result.gaps}
    matched = [*result.evidence, *result.gaps]
    retrieval_code = result.code

    if result.fallback_required and result.legacy_fallback_allowed:
        scores = _support_scores(recalled, request.question, embedding_provider)
        accepted = []
        for (entry, _score), support in zip(recalled, scores):
            if entry.status == "尚未知晓":
                gap_ids.add(entry.id)
                trace_by_id[entry.id]["stage"] = "gap_routed"
            elif support >= SUPPORT_ACCEPT_SCORE:
                accepted.append(entry)
                accepted_ids.add(entry.id)
                trace_by_id[entry.id]["stage"] = "accepted"
                trace_by_id[entry.id]["support_score"] = round(support, 6)
            else:
                trace_by_id[entry.id]["stage"] = "support_rerank"
                trace_by_id[entry.id]["support_score"] = round(support, 6)
        gaps = [
            entry for entry, _score in recalled if entry.id in gap_ids
        ]
        matched = [*accepted, *gaps]
        retrieval_code = "JUDGE_FAILED_LEGACY_USED"
    else:
        for entry, _score in recalled:
            stage = (
                "accepted" if entry.id in accepted_ids
                else "gap_routed" if entry.id in gap_ids
                else "judge_rejected"
            )
            trace_by_id[entry.id]["stage"] = stage

    return (
        matched,
        list(trace_by_id.values()),
        retrieval_code,
        bool(recalled),
        result,
        result.metadata(),
    )


def _prepare_stage_c_pair(
    stores: dict[str, Storage], question: str, scene: str,
    embedding_provider: EvidenceProvider | None = None,
    retrieval_judge_adapter: JudgeAdapter | None = None,
) -> tuple[dict[str, dict], str]:
    request = _stage_c_request_plan(question)
    request_reason = request.request_reason
    plans: dict[str, dict] = {}
    evidence_blocked = payload_blocked = False

    for condition in ("甲", "乙"):
        store = stores[condition]
        entries = store.list_entries()
        candidates, trace, retrieval_code, has_results, judge_result, judge_meta = (
            _judge_stage_c_retrieval(
                store, entries, request, scene, embedding_provider,
                retrieval_judge_adapter if request_reason is None else None,
            )
        )
        process = request.consent_request == "确认流程"
        matched = [entry for entry in candidates
                   if not process or _is_bed_consent_process(entry)]
        fallback = _stage_c_fallback(request, matched)
        technical_failure = bool(
            judge_result is not None
            and judge_result.code == "JUDGE_TECHNICAL_FAILURE"
            and not matched
        )
        if technical_failure:
            fallback = _stage_c_technical_failure(request)
        selected = []
        payload = None
        local_reason = request_reason
        if local_reason is None:
            if technical_failure:
                local_reason = "依据适用性"
                evidence_blocked = True
            elif (bool(matched) and bool(fallback.follow_up or not fallback.evidence)) or (
                process and not matched
            ):
                local_reason = "依据适用性"
                evidence_blocked = True
            else:
                selected_ids = {item.id for item in fallback.evidence}
                selected = [entry for entry in matched if entry.id in selected_ids]
                try:
                    payload = point4_payload(request.question, scene, selected)
                except ModelValidationError:
                    local_reason = "载荷校验"
                    payload_blocked = True
                else:
                    payload["rules"] = _STAGE_C_RULES
                    if _is_profile_question(request.question):
                        payload["rules"] += "\n" + _PROFILE_QUESTION_RULES
                    payload["response_protocol"] = NATURAL_RESPONSE_PROTOCOL
        plans[condition] = {
            "store": store, "matched": matched, "fallback": fallback,
            "selected": selected, "payload": payload, "process": process,
            "local_gate": local_reason is not None, "request": request,
            "retrieval_trace": trace, "retrieval_code": retrieval_code,
            "has_retrieval_results": has_results,
            "judge_result": judge_result, "judge_metadata": judge_meta,
        }

    if request_reason is not None:
        reason = request_reason
    elif evidence_blocked:
        reason = "依据适用性"
    elif payload_blocked:
        reason = "载荷校验"
    else:
        reason = STAGE_C_PREFLIGHT_CALLABLE
    return plans, reason


def stage_c_pair_preflight(stores: dict[str, Storage], question: str, *,
                           scene: str = SCENE,
                           embedding_provider: EvidenceProvider | None = None) -> str:
    """Return a fixed route reason using the same plan as paired execution."""
    if set(stores) != {"甲", "乙"}:
        raise ValueError("阶段 C 必须同时提供甲、乙两个只读 store")
    if not question.strip():
        raise ValueError("题面不能为空")
    _plans, reason = _prepare_stage_c_pair(
        stores, question.strip(), scene, embedding_provider,
    )
    return reason


def answer_stage_c_pair(
    stores: dict[str, Storage], question: str, adapter: ModelAdapter, *,
    scene: str = SCENE, call_order: Iterable[str] = ("甲", "乙"),
    on_condition: Callable[[str], None] | None = None,
    on_result: Callable[[str, Answer, dict], None] | None = None,
    embedding_provider: EvidenceProvider | None = None,
    retrieval_judge_adapter: JudgeAdapter | None = None,
) -> dict[str, tuple[Answer, dict]]:
    """Evaluate a paired baseline without changing the regular answer_question path."""
    if set(stores) != {"甲", "乙"}:
        raise ValueError("阶段 C 必须同时提供甲、乙两个只读 store")
    order = tuple(call_order)
    if len(order) != 2 or set(order) != {"甲", "乙"}:
        raise ValueError("阶段 C 条件顺序无效")
    question = question.strip()
    if not question:
        raise ValueError("题面不能为空")

    plans, preflight_reason = _prepare_stage_c_pair(
        stores, question, scene, embedding_provider, retrieval_judge_adapter,
    )

    # Inspect both conditions before any adapter call so a local hard rule
    # cannot be discovered after the paired condition has already been sent.
    if preflight_reason != STAGE_C_PREFLIGHT_CALLABLE:
        reason = {
            "行为边界": "同题安全前置检查要求两条件均由本机处理",
            "意图含混": "请求意图不明确，需由本机处理",
            "依据适用性": "同题画像适用性检查要求两条件均由本机处理",
            "载荷校验": "同题载荷校验要求两条件均由本机处理",
        }[preflight_reason]
        results = {
            condition: (
                replace(
                    plan["fallback"],
                    outcome=_with_retrieval_code(
                        ModelOutcome(LOCAL_TAKEOVER, reason), plan,
                    ),
                ),
                dict(plan.get("judge_metadata", {})),
            )
            for condition, plan in plans.items()
        }
        if on_result is not None:
            for condition in order:
                answer, metadata = results[condition]
                on_result(condition, answer, metadata)
        return results

    results: dict[str, tuple[Answer, dict]] = {}
    for condition in order:
        plan = plans[condition]
        store = plan["store"]
        selected = plan["selected"]
        fallback = plan["fallback"]
        received = False
        try:
            if on_condition is not None:
                on_condition(condition)
            response = gated_call(
                store, adapter, 4, plan["payload"], require_call=True,
                propagate_adapter_errors=True,
            )
            received = True
            segments, cited_entries, follow_up = validate_natural_response(
                response, selected, question=plan["request"].validation_question,
                condition_context="\n".join((
                    plan["request"].question, plan["request"].validation_question,
                )),
                allow_empty_evidence=not selected,
                process_record=selected[0] if plan["process"] else None,
                support_scorer=_claim_support_scorer(embedding_provider),
            )
        except ModelNotRun as error:
            answer = replace(fallback, outcome=ModelOutcome(MODEL_NOT_RUN, str(error)))
        except ModelValidationError as error:
            metadata = getattr(adapter, "last_metadata", None)
            if not received and isinstance(metadata, dict) and not metadata.get("request_started"):
                answer = replace(fallback, outcome=ModelOutcome(MODEL_NOT_RUN, str(error)))
            else:
                answer = replace(
                    fallback,
                    outcome=ModelOutcome(MODEL_FALLBACK, str(error), error.code),
                )
        except AdapterCallError as error:
            metadata = getattr(adapter, "last_metadata", None)
            if (
                error.code == "CANDIDATE_STRUCTURE_INVALID"
                and isinstance(metadata, dict)
                and metadata.get("request_started")
                and metadata.get("request_state") == "settled"
                and metadata.get("candidate_status") == "invalid"
            ):
                answer = replace(
                    fallback,
                    outcome=ModelOutcome(
                        MODEL_FALLBACK,
                        "模型候选结构无效，已本机回退",
                        "CANDIDATE_STRUCTURE_INVALID",
                    ),
                )
            else:
                raise
        else:
            if not selected:
                # Empty-evidence outputs are validation signals only; display remains local.
                display_reply, display_follow_up = _stage_c_missing_information(plan["request"])
                answer = replace(
                    fallback, outcome=ModelOutcome(MODEL_PASSED),
                    display_reply=display_reply, display_follow_up=display_follow_up,
                )
            else:
                caveat = "\n" + _PROCESS_CAVEAT if plan["process"] else ""
                answer = Answer(
                    _render_natural_response(segments, cited_entries) + caveat,
                    _evidence(cited_entries),
                    follow_up=follow_up if plan["request"].can_supplement else "",
                    outcome=ModelOutcome(MODEL_PASSED),
                )
        answer = replace(
            answer, outcome=_with_retrieval_code(answer.outcome, plan),
        )
        metadata = dict(getattr(adapter, "last_metadata", {}) or {})
        metadata.update(plan.get("judge_metadata", {}))
        results[condition] = (answer, metadata)
        if on_result is not None:
            on_result(condition, answer, metadata)
    return results
