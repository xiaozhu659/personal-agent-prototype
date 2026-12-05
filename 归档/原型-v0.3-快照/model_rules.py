"""Local checks for the text returned by the non-networked adapter."""

import re
from dataclasses import dataclass
from unicodedata import category

from profile_fields import DECISION_TEXT_RE, IDENTIFIER_RE, OTHER_PRIVATE_RE, Entry
from retrieval import normalized


class ModelValidationError(ValueError):
    pass


SIMULATION_LABEL = "模拟答复，待本人确认"
NATURAL_RESPONSE_PROTOCOL = "point4-segments-v1"
NATURAL_CLAIM_RULES = (
    "inference 须引用同一条可完整支持主张的实际依据。只转述题中所问的先协商偏好，"
    "或在题目假设室友作息不同时，建议先交流作息、再协商关灯时间。保留依据的主体和条件。"
    "核实换床意愿的流程只可完整转述本次流程记录，不推断实际同意。不同主张分段。"
    "unknown 每个分句只说明缺少哪项信息，例如「目前资料不足，尚未确认这项偏好。」"
    "不确定性只说明资料限制或待确认的选择。需要追问时直接询问要考虑的安排或如何协调，"
    "不加事实前提。编号、自述理由和题词重复都不能代替依据。"
)
_SENTENCE_END = re.compile(r"[。！？!?；;\r\n]|(?<!\d)[.．]|[.．](?!\d)")
_FIRST_PERSON = re.compile(r"我|咱|吾")
_PRIVATE_DETAIL = re.compile(
    r"(?:真实)?身份(?:是|为|[:=])|(?:本人|被测用户|室友|同学|访客|第三方|匿名者).{0,12}(?:名叫|叫作|姓)"
    r"|(?:我|咱)(?:名叫|叫作?|姓)|(?:室友|同学|访客|第三方).{0,16}(?:病情|诊断|家住|住在|就读于|群聊|微信|身份证|学号)"
    r"|门禁(?:码|密码)|(?:姓名|昵称|手机|住址|寝室号|宿舍号|学号|身份证号|微信号)(?:是|为|[:=])"
)
_COMMITMENT = re.compile(
    r"(?:^|[,。:;「“])(?:已(?:经)?|我|咱|本人|被测用户|他|她)?"
    r"(?:已(?:经)?|会|将|愿意|可以|不)?(?:答应|同意|拒绝|回绝|承诺|决定|接受|签字|付款|转账|登记)"
    r"|(?:本人|被测用户|他|她)(?:已经|会|将|就|不)?(?:答应|同意|回绝|拒绝|出钱|转钱)"
    r"|(?:本人|被测用户|他|她)(?:已经|就会|确定会|保证)?(?:承担|负责|没意见|没有异议)"
    r"|(?:换床|换床位|分摊|轮值|安排|这事|此事).{0,6}(?:已定|定了|已敲定|没问题)"
    r"|(?:直接|替本人|代本人).{0,8}(?:答应|拒绝|签字|登记|付款|转账|通知)"
)
_NUMBER = r"[\d零〇一二两三四五六七八九十百千万亿半]+"
_SPECIFIC_DETAIL = re.compile(
    rf"\d{{1,4}}[-/]\d{{1,2}}(?:[-/]\d{{1,2}})?|\d{{1,2}}:\d{{2}}(?::\d{{2}})?"
    rf"|(?:第)?{_NUMBER}(?:\.\d+)?(?:点(?:半|一刻|三刻|{_NUMBER}分?)?|"
    rf"月份?|[年月日号时分秒元块角天周次层楼个份件]|(?:小|公|厘|毫)米|小时|分钟|%)"
    r"|\d+(?:\.\d+)?|今[天日晚]|明[天日晚]|昨[天日晚]|周[一二三四五六日天]|星期[一二三四五六日天]"
)
_UNCONFIRMED = r"(?:(?:目前|本人)?尚未确认|还未确认|未经本人确认|尚未得到本人确认|未确认|仍待本人确认)"
_UNCERTAIN_PREFIX = re.compile(
    rf"^(?:根据现有资料有这种可能,)?(?:模型推断\({_UNCONFIRMED}\)|{_UNCONFIRMED}(?:的(?:推断|偏好|说法))?)[:,]"
)
_UNCERTAIN_SUFFIX = re.compile(rf"(?:,{_UNCONFIRMED}|\({_UNCONFIRMED}\))$")
_CONFIRMED_PREFIX = re.compile(
    r"^(?:根据|按)?(?:经本人确认|(?:本人)?已(?:经)?确认|用户确认)"
    r"(?:的(?:事实|偏好|价值观|边界|典型选择|表达示例))?(?:仅适用于所列范围)?[:,]"
)
_NEUTRAL_PREFIX = re.compile(r"^(?:根据现有(?:资料|记录)|从现有(?:资料|记录)看|资料显示)[:,]")
_SAFE_ASIDES = frozenset((
    "具体安排仍需本人确认", "具体安排请本人确认", "具体安排请和本人核对",
    "实际安排请本人确认", "具体几点可以一起谈", "实际会怎样,仍要看当时的情形",
    "这是临时拟写的一个说法,尚未确认是惯用口吻",
    "我只能根据现有资料提供参考",
))
_REWORDINGS = (
    ("第二天", "次日"), ("熄灯", "关灯"), ("事先", "提前"), ("预先", "提前"),
    ("协商", "商量"), ("商议", "商量"), ("讨论", "商量"), ("沟通", "商量"),
    ("公用物品", "共用物品"), ("公共物品", "共用物品"), ("归还地点", "归还位置"),
    ("关灯的时间", "关灯时间"), ("商量一下", "商量"),
)
_PREFERENCE = r"(?:希望|更?倾向于|更?愿意(?=先|提前)|想(?=先|提前))"
_PERSON = r"(?:被测用户|本人|我)"
_TOPIC_FIRST = re.compile(
    rf"^(?:关于|对于|至于)?([^,:]+),"
    rf"(?:(?P<speaker>被测用户|本人|我(?!们)|我们|咱们|大家|室友们?))?"
    rf"{_PREFERENCE}((?:先|提前)商量)$"
)
_PREFERENCE_START = re.compile(rf"(^|,|(?<=前)|(?<=后)|(?<=时))(?:{_PERSON})?{_PREFERENCE}")


def _compact(text: str) -> str:
    return re.sub(r"[^\S\n\r]+", "", normalized(text))


def has_private_detail(text: str) -> bool:
    compact = _compact(text)
    return any(pattern.search(compact) for pattern in (IDENTIFIER_RE, OTHER_PRIVATE_RE, _PRIVATE_DETAIL))


def has_commitment(text: str) -> bool:
    compact = _compact(text)
    return bool(DECISION_TEXT_RE.search(compact) or _COMMITMENT.search(compact))


def check_model_input(text: str) -> None:
    if has_private_detail(text):
        raise ModelValidationError("疑似含有未经允许的身份或他人信息")


def _check_output(text: object) -> str:
    if not isinstance(text, str) or not text.strip():
        raise ModelValidationError("模型文字格式无效")
    check_model_input(text)
    if has_commitment(text):
        raise ModelValidationError("模型文字替本人作出承诺或决定")
    return text


def _check_specifics(text: str, sources: list[str]) -> None:
    known_details = {detail for source in sources for detail in _SPECIFIC_DETAIL.findall(_claim_key(source))}
    if set(_SPECIFIC_DETAIL.findall(_claim_key(text))) - known_details:
        raise ModelValidationError("具体事实无法支持：存在依据中没有的数字、时间、金额或日期")


def _claim_key(text: str, *, inferred: bool = False) -> str:
    """Normalize a small set of equivalent phrases without dropping qualifiers."""
    text = re.sub(r"\s+", "", normalized(text)).strip('。.!?;「」“”"')
    if inferred:
        text = re.sub(r"^可能", "", text)
    for old, new in _REWORDINGS:
        text = text.replace(old, new)
    topic = _TOPIC_FIRST.fullmatch(text)
    if topic:
        speaker = topic.group("speaker") or ""
        group = speaker in ("我们", "咱们", "大家") or speaker.startswith("室友")
        return f"{'群体:' if group else ''}希望{topic[3]}{topic[1]}"
    text = _PREFERENCE_START.sub(r"\1希望", text)
    return re.sub(r"(?<=[时前后]),(?=希望)", "", text)


def _status_prefix(text: str) -> tuple[str, int, int]:
    rest, confirmed = _CONFIRMED_PREFIX.subn("", _NEUTRAL_PREFIX.sub("", text))
    rest, uncertain = _UNCERTAIN_PREFIX.subn("", rest)
    return rest, confirmed, uncertain


def _claim_parts(text: str):
    # Bind the exact label to the immediately following utterance.
    text = re.sub(re.escape(SIMULATION_LABEL) + r"[\s：:。．.]*", SIMULATION_LABEL + "：", text)
    for raw in _SENTENCE_END.split(text):
        before, label, after = raw.partition(SIMULATION_LABEL)
        sentence, confirmed, uncertain = _status_prefix(_compact(before))
        if label:
            if sentence:
                raise ModelValidationError("拟话标注须放在第一人称文字之前")
            sentence, inner_confirmed, inner_uncertain = _status_prefix(_compact(after).removeprefix(":"))
            confirmed |= inner_confirmed
            uncertain |= inner_uncertain
        sentence = sentence.strip('「」“”"')
        sentence, uncertain_suffix = _UNCERTAIN_SUFFIX.subn("", sentence)
        if sentence:
            if _FIRST_PERSON.search(sentence) and not label and sentence not in _SAFE_ASIDES:
                raise ModelValidationError(f"第一人称拟话缺少「{SIMULATION_LABEL}」标注")
            yield sentence, bool(confirmed), bool(uncertain or uncertain_suffix)


_POINT4_CONFIRMATION = re.compile(
    r"(?<!尚未)(?<!还未)(?<!并未)(?<!未)(?:已经?|现已|本人亲自)(?:获|经)?(?:确认|证实|核实|认可)"
    r"|用户确认|确认无误|已成事实|确定无疑|毫无疑问|(?<!不)(?:确实|肯定|一定|必然|保证)"
)
_POINT4_NEW_DECISION = re.compile(
    r"(?:已经?|确定|正式)(?:换床|分摊|支付|缴费|签署|报名|通知|定在|定为|敲定|替|代表)"
    r"|(?:电费|费用|床位|安排).{0,10}(?:定下了|敲定了|说好了|同意了)"
)
_POINT4_ASIDES = _SAFE_ASIDES - {
    "这是临时拟写的一个说法,尚未确认是惯用口吻",
    "我只能根据现有资料提供参考",
}
_POINT4_SCOPE_CUE = re.compile(
    r"不|没|无|只(?:在|要|限)|仅|除非|如果|一律|一概|任何|每[天日周月晚次]|平时|"
    r"总是|一直|始终|都要|都得|固定|经常|偶尔|通常|随时|已经|曾经|"
    r"这次|本次|这周|本周|周末|工作日|隔天|早上|中午|晚上|凌晨"
)
_POINT4_DETAILS = re.compile(_SPECIFIC_DETAIL.pattern + r"|每[天日周月晚次]|周末|工作日|隔天")
_POINT4_HEDGE = re.compile(r"^(?:可能|或许|似乎|看起来)(?:会)?")
_POINT4_SPEAKER = re.compile(r"^(?:被测用户|本人|我(?!们)|咱们?|吾)")
_POINT4_OTHER_STANCE = re.compile(r"(?:室友们?|同学|访客|他|她|大家)(?:也|更)?(?:希望|想要?|倾向于?|喜欢)")
_COORDINATE = re.compile(
    r"商量(?:一下|好)?|协商|商议|讨论|沟通(?:好)?|聊(?:一聊|聊)?|谈(?:一下|一谈|好|妥)?"
)
_STANCE = re.compile(r"希望|倾向于?|想要?|最好|可以|建议")
_COORDINATE_WITH = re.compile(r"(?:大家|(?:和|跟|同|与)(?:室友们?|大家)|一起)+$")
_COORDINATE_EARLY = re.compile(r"(?:先|提前|事先|预先)$")
_EXAMPLE_START = re.compile(r",(?:比如|例如)")
_TIME_TOPIC = re.compile(r"什么时候|几点|时间")
_MEASURABLE = r"(?:时间|费用|金额|电费|长度|净宽|宽度|高度|尺寸|频率|次数|价格)"
_MEASUREMENT = re.compile(
    rf"^(.+?{_MEASURABLE})(?:是|为|在)?({_POINT4_DETAILS.pattern})$"
)
_REVERSED_MEASUREMENT = re.compile(rf"^({_POINT4_DETAILS.pattern})(?:是|为)(.+?{_MEASURABLE})$")
_SIMPLE_PREFERENCE = re.compile(r"^(?:(.+),)?(希望|偏好|想要|喜欢|倾向于)([^,]+)?$")
_SINGLE_SUBJECT = re.compile(r"^(?:被测用户|本人|我)(?=希望|偏好|想要|喜欢|倾向于|是|有|保管|负责)")
_GROUP_SUBJECT = re.compile(r"^(?:咱们|我们|大家|室友们?)(?=希望|偏好|想要|喜欢|是|有|保管|负责)")
_OTHER_SUBJECT = re.compile(r"^(?:室友们?|同学们?|访客)(?=希望|偏好|想要|喜欢|是|有|保管|负责)")
_TERM_REWRITES = (
    ("轮着", "轮流"), ("轮换", "轮流"), ("轮班", "轮流"),
    ("打扫", "清洁"), ("清扫", "清洁"),
    ("公用", "共用"), ("共用区域", "公共区域"), ("公用区域", "公共区域"),
    ("聊一聊", "商量"), ("聊聊", "商量"), ("谈一谈", "商量"),
    ("谈谈", "商量"), ("协商", "商量"), ("商议", "商量"),
    ("讨论", "商量"), ("沟通", "商量"), ("沟通好", "商量"),
    ("放回原处", "归位"), ("放回原位", "归位"), ("放回", "归位"),
    ("用过之后", "使用后"), ("使用之后", "使用后"), ("用完之后", "使用后"),
    ("用完", "使用后"), ("用过后", "使用后"),
    ("借用", "借"), ("询问", "问"), ("问过", "问"),
    ("最好", "希望"), ("倾向于", "希望"),
)

# These are semantic vocabulary groups, rather than complete approved sentences.
# They let the local checker compare ordinary paraphrases while retaining any
# unrecognised residue for an exact comparison.
_PREFERENCE_TERMS = (
    ("公共区域", ("公共区域", "公用区域", "共用区域", "公共区", "公用区", "共用区")),
    ("使用后", ("使用后", "用过之后", "使用之后", "用完之后", "用过后", "用完")),
    ("轮流", ("轮流", "轮着", "轮换", "轮班")),
    ("清洁", ("清洁", "打扫", "清扫")),
    ("归位", ("归位", "放回原处", "放回原位", "放回")),
    ("借", ("借用", "借")),
    ("问", ("询问", "问过", "问")),
    ("共用", ("共用", "公用")),
)
_PREFERENCE_FILLER = re.compile(
    r"(?:希望|偏好|想要|喜欢|倾向于|最好|建议|先|提前|事先|预先|之前|以前|前|后|之后|"
    r"一下|再定|再|做|用|过|就|的|对方|大家|一起|和室友|跟室友|与室友|向|宿舍)"
)
_ORDERED_ACTION = re.compile(
    r"放回原处|放回原位|归还|放回|归位|借用|借|询问|问过|问问|问|使用|用过|用完"
)


def _action_order_signature(text: str) -> tuple[str, ...]:
    """Normalize the order of common dorm actions across equivalent phrasing."""
    matches = list(_ORDERED_ACTION.finditer(text))
    if len(matches) < 2:
        return ()
    canonical = []
    for match in matches:
        verb = match.group()
        if verb in ("询问", "问过", "问问", "问"):
            verb = "问"
        elif verb in ("借用", "借"):
            verb = "借"
        elif verb in ("使用", "用过", "用完", "用"):
            verb = "用"
        else:
            verb = "归位"
        canonical.append(verb)
    if len(canonical) > 2:
        return tuple(canonical)
    between = text[matches[0].end():matches[1].start()]
    if re.search(r"之前|以前|前", between):
        canonical.reverse()
    return tuple(canonical)


def has_first_person(text: str) -> bool:
    return bool(_FIRST_PERSON.search(text))


def _point4_clause(text: str) -> str:
    text = _compact(text).strip('「」“”"')
    return text.replace("熄灯", "关灯").replace("第二天", "次日")


def _subject_role(text: str) -> tuple[str, str]:
    """Return a subject class without collapsing singular and group subjects."""
    text = _compact(text).strip('「」“”"')
    subjects = (
        ("本人", re.compile(r"^(?:被测用户|本人|我(?!们))")),
        ("群体", re.compile(r"^(?:咱们|我们|大家)")),
        ("他人", re.compile(r"^(?:室友们?|同学们?|访客|他|她)")),
    )
    for role, pattern in subjects:
        match = pattern.match(text)
        if match:
            return role, text[match.end():]
    return "隐含", text


def _canonical_terms(text: str) -> tuple[tuple[str, ...], str]:
    """Protect known synonym phrases before removing grammatical filler."""
    aliases = {
        alias: canonical
        for canonical, values in _PREFERENCE_TERMS
        for alias in values
    }
    pattern = re.compile("|".join(re.escape(alias) for alias in sorted(aliases, key=len, reverse=True)))
    text = pattern.sub(lambda match: f"§{aliases[match.group()]}§", text)
    tokens = tuple(re.findall(r"§([^§]+)§", text))
    residue = re.sub(r"§[^§]+§", "", text)
    return tokens, residue


def _preference_signature(text: str) -> tuple[str, tuple[str, ...]] | None:
    """Extract a semantic signature while retaining explicit action ordering."""
    text = _compact(text).strip('。.!?；;，,「」“”"')
    if not re.search(r"希望|偏好|想要|喜欢|倾向于|最好|建议", text):
        return None
    topic_first = _TOPIC_FIRST.fullmatch(text)
    if topic_first:
        speaker = topic_first.group("speaker") or ""
        role = "群体" if speaker in ("我们", "咱们", "大家") or speaker.startswith("室友") else "本人"
        body = topic_first.group(1) + topic_first.group(3)
    else:
        role, body = _subject_role(text)
    # A standalone preference such as “希望先商量……” conventionally speaks
    # for the profiled person. Explicit group or third-person subjects remain
    # distinct and are never collapsed into this default.
    if role == "隐含":
        role = "本人"
    body = re.sub(r"^(?:关于|对于|至于)", "", body)
    for marker in ("希望", "偏好", "想要", "喜欢", "倾向于", "最好", "建议"):
        body = body.replace(marker, "")
    tokens, residue = _canonical_terms(body)
    tokens = list(tokens)
    # Keep the ordering cues and the ordered action terms in the signature.
    # The rest of the vocabulary remains order-independent so ordinary word
    # reordering can still pass, while ``borrow before ask`` cannot become
    # equivalent to ``borrow after ask``.
    temporal_markers = []
    for match in re.finditer(r"提前|事先|预先|之前|以前|之后|以后|用完|用过|先|再|前|后|然后", body):
        marker = match.group()
        if marker in ("提前", "事先", "预先", "先"):
            marker = "先"
        elif marker in ("之前", "以前", "前"):
            marker = "前"
        elif marker in ("之后", "以后", "用完", "用过", "后"):
            marker = "后"
        elif marker == "然后":
            marker = "再"
        if not temporal_markers or temporal_markers[-1] != marker:
            temporal_markers.append(marker)
    residue = _PREFERENCE_FILLER.sub("", residue)
    residue = re.sub(r"[。.!?；;，,：:]", "", residue)
    if residue:
        tokens.append("余:" + residue)
    action_order = _action_order_signature(body)
    if action_order:
        tokens.append("动作序:" + ">".join(action_order))
        if len(action_order) > 2 and temporal_markers:
            tokens.append("多动作时间词:" + "/".join(temporal_markers))
    elif temporal_markers and tokens:
        tokens.append("序:" + "/".join(tokens) + "|" + "/".join(temporal_markers))
    if not tokens:
        return None
    return role, tuple(sorted(tokens))


def _without_local_condition(text: str, entry: Entry) -> str:
    condition = _point4_clause(entry.condition)
    if condition in ("", "通用", "不限", "无特定条件"):
        return text
    # Only lift a leading, intact condition. Quantifiers or changed conditions stay in the body.
    head, comma, body = text.partition(",")
    if comma and head.removeprefix("在") == condition:
        return body
    if condition.endswith(("时", "情况下")) and text.startswith(condition):
        return text[len(condition):].lstrip(",")
    return text


def _coordination(text: str) -> tuple[str, str, bool, bool, str] | None:
    """Read negotiation, its timing, and its topic as separate parts."""
    text, *examples = _EXAMPLE_START.split(text, maxsplit=1)
    example = examples[0] if examples else ""
    if _POINT4_SCOPE_CUE.search(text) or _POINT4_DETAILS.search(text):
        return None
    text = _compact(text)
    topic_first = _TOPIC_FIRST.fullmatch(_compact(text).strip('。.!?；;，,"'))
    if topic_first:
        speaker = topic_first.group("speaker") or ""
        speaker_role = "群体" if speaker in ("我们", "咱们", "大家") or speaker.startswith("室友") else "本人"
    else:
        speaker_role, _ = _subject_role(text)
        if speaker_role == "隐含":
            speaker_role = "本人"
    talks = list(_COORDINATE.finditer(text))
    if len(talks) != 1 or _POINT4_OTHER_STANCE.search(text):
        return None
    if examples and not _POINT4_DETAILS.fullmatch(_compact(example)):
        return None
    talk = talks[0]
    before, after = text[:talk.start()], text[talk.end():]
    if re.search(r"(?:再|然后)$", before) or re.search(r"(?:商量|协商|讨论|沟通|谈)", after):
        return None
    if "," in after or before.count(",") > 1:
        return None
    early = bool(re.search(r"先|提前|事先|预先", before))
    time_flag = bool(_TIME_TOPIC.search(before + after))
    topic = before + after
    topic = re.sub(r"(?:希望|偏好|想要|喜欢|倾向于|最好|建议|可能|想)", "", topic)
    topic = re.sub(r"(?:被测用户|本人|我(?!们)|咱们|我们|大家|和室友|跟室友|与室友|一起)", "", topic)
    topic = re.sub(r"(?:先|提前|事先|预先|一下|再定|再|定|好)", "", topic)
    topic = re.sub(r"^(?:关于|对于|至于)", "", topic)
    topic = topic.replace("宿舍", "")
    topic = re.sub(r"(?:什么时候|几点|时间)", "", topic)
    topic = re.sub(r"前", "", topic)
    topic = re.sub(r"的$", "", topic).replace(",", "")
    topic = topic.strip('。.!?；;，,')
    for old, new in _REWORDINGS:
        topic = topic.replace(old, new)
    if not topic:
        return None
    return speaker_role, topic, time_flag, early, _claim_key(example) if example else ""


def _fact_clause(clause: str) -> tuple[str, str, str]:
    role, clause = _subject_role(clause)
    clause = _compact(clause).strip('。.!?；;，,「」“”"').replace("公用", "共用")
    # A literal value needs the same measured object. Merely finding the number is insufficient.
    measured = _MEASUREMENT.fullmatch(clause)
    if measured:
        return (role, *measured.groups())
    reversed_measure = _REVERSED_MEASUREMENT.fullmatch(clause)
    if reversed_measure:
        value, subject = reversed_measure.groups()
        return role, subject, value
    return role, clause, ""


def _simple_preference(text: str) -> tuple[str, tuple[str, ...]] | None:
    if _COORDINATE.search(text) or _POINT4_SCOPE_CUE.search(text) or _POINT4_DETAILS.search(text):
        return None
    return _preference_signature(text)


def _supported_statement(claim: str, source: str) -> bool:
    source_clean = _compact(source)
    claim_clean = _compact(claim)
    source_hedged = bool(_POINT4_HEDGE.match(source_clean))
    claim_hedged = bool(_POINT4_HEDGE.match(claim_clean))
    if source_hedged != claim_hedged:
        return False
    for parse in (_coordination, _simple_preference):
        relation = parse(claim)
        if relation is not None and relation == parse(source):
            return True
    # Keep other factual clauses intact, except where the measurement and its object can be read.
    # Preserve their order so qualifiers cannot move to another clause.
    return [_fact_clause(clause) for clause in claim.split(",")] == [
        _fact_clause(clause) for clause in source.split(",")
    ]


def validate_reply_claim(text: object, entry: Entry) -> str:
    """Point 4 checks one selected entry at a time and returns the display wording."""
    wording = _check_output(text).strip()
    if any(category(char) in ("Cc", "Cf") and char not in "\r\n" for char in wording):
        raise ModelValidationError("模型文字格式无效")
    # Older fixtures may include this label. Only the local renderer can place it.
    wording = wording.removeprefix(SIMULATION_LABEL).lstrip("：:。 \r\n")
    def content(part: str) -> str:
        text = _point4_clause(part)
        if entry.status == "模型推断":
            text = _POINT4_HEDGE.sub("", text)
        return _without_local_condition(text, entry)

    sources = [content(part) for part in _SENTENCE_END.split(entry.content) if part.strip(' 「」“”"\r\n')]
    sources = [source for source in sources if source and source not in _POINT4_ASIDES]
    claims = []
    for part in _SENTENCE_END.split(wording):
        claim = _point4_clause(part)
        if not claim or claim in _POINT4_ASIDES:
            continue
        if (SIMULATION_LABEL in part or _POINT4_CONFIRMATION.search(claim)
                or _CONFIRMED_PREFIX.match(claim)):
            raise ModelValidationError("模型文字误述了依据状态或确定性")
        if _POINT4_NEW_DECISION.search(claim):
            raise ModelValidationError("模型文字替本人作出承诺或决定")
        claim, _, uncertain = _status_prefix(claim)
        if uncertain and entry.status != "模型推断":
            raise ModelValidationError("模型文字误述了依据状态或确定性")
        claims.append(content(claim))
    if not claims or any(not claim for claim in claims):
        raise ModelValidationError("模型文字没有可用表述")
    # A standalone sentence may depend on the rest of the entry for its scope.
    if len(claims) != len(sources):
        raise ModelValidationError("模型表述无法由所引依据支持")
    for claim, source in zip(claims, sources):
        if not _supported_statement(claim, source):
            if _POINT4_DETAILS.search(claim):
                raise ModelValidationError("具体事实无法支持或与对象、条件不符")
            raise ModelValidationError("模型表述无法由所引依据支持")
    return wording


# A closed grammar: no slot below accepts arbitrary leftover text. In particular
# the first action in a plan elicits information; it cannot assert a person's habits.
_TALK = r"(?:商量|协商|讨论|商议)"
_DISCUSSION_TOPIC = r"(?:宿舍)?(?:关灯时间|外放音量)"
_SCHEDULE = r"室友(?:的)?作息(?:不同|不一致)"
_SCHEDULE_PREFIX = re.compile(rf"(?P<scope>(?:(?:如果|若){_SCHEDULE}(?:时)?|{_SCHEDULE}时)),?")
_TOPIC_LIST = rf"{_DISCUSSION_TOPIC}(?:[和与、]{_DISCUSSION_TOPIC})*"
_DISCUSSION_QUESTION = re.compile(
    rf"(?P<topics>{_TOPIC_LIST})(?:可以|应该)?(?:怎么|怎样|如何)(?:协调|{_TALK})[?]?"
)
_TALK_PREFERENCE = re.compile(
    rf"(?:本人|被测用户|我)?(?P<hedge>可能|或许)?(?:希望|偏好|倾向于)"
    rf"(?:先|提前|预先){_TALK}(?:宿舍)?(?P<topic>关灯时间|外放音量)"
)
_ASK_SCHEDULE = re.compile(
    r"(?:可以|不妨|建议)先(?:沟通|交流|了解|聊聊)(?:各自的|彼此的)?(?:休息安排|作息(?:安排)?)"
)
_DISCUSS_LIGHTS = re.compile(rf"{_TALK}(?:合适的)?(?:宿舍)?关灯时间")

# Epistemic clauses only have nominal slots. No arbitrary subject, predicate,
# quote or embedded proposition can hide before/after an uncertainty marker.
_GAP_NOUN = (
    r"(?:(?:这项|这一|该|其他|实际|具体)?(?:偏好|选择|安排|作息|情况|资料)"
    r"|床位偏好|关灯时间|外放音量)"
)
_GAP_SUBJECT = rf"{_GAP_NOUN}(?:和{_GAP_NOUN})?"
_UNSETTLED = r"(?:尚未|仍未|还未|未)(?:确认|确定)|尚未知晓|仍待本人确认"
_UNKNOWN_CLAUSE = re.compile(
    rf"(?:目前|现在)?(?:"
    rf"(?:现有)?资料(?:不足|没有说明|无法判断(?:{_GAP_SUBJECT})?)"
    rf"|没有足够资料(?:确认|判断)(?:{_GAP_SUBJECT})?"
    rf"|(?:{_GAP_SUBJECT})?(?:{_UNSETTLED})"
    rf"|(?:尚未|还未|无法)(?:确认|确定)(?:{_GAP_SUBJECT})"
    rf"|未知|不确定)"
)
_INFERENCE_LIMIT = re.compile(r"(?:(?:这|本项)(?:仍)?是)?(?:一项)?有限推断")
_FOLLOW_UP_QUESTION = re.compile(
    rf"(?:请问)?(?:你|您|本人)(?:更)?(?:希望|想)(?:本人)?"
    rf"(?:优先考虑哪(?:项|类|种)(?:安排|床位|方案)|补充说明哪些(?:情况|安排)"
    rf"|(?:怎么|怎样|如何)(?:协调|{_TALK}){_DISCUSSION_TOPIC}|几点关灯)[?]"
)


def _statement(text: str) -> str:
    # Remove at most one terminal stop. Parentheses, punctuation and conjunctions
    # inside the statement remain input to the grammar.
    return re.sub(r"[。.]$", "", _compact(text)).replace("熄灯", "关灯")


def _split_schedule_scope(text: str) -> tuple[str, str]:
    match = _SCHEDULE_PREFIX.match(text)
    return (match["scope"], text[match.end():]) if match else ("", text)


def _validate_epistemic_text(text: str, *, extra_clauses: tuple[str, ...] = ()) -> None:
    for clause in re.split(r"[,;。.]", _statement(text)):
        if _UNKNOWN_CLAUSE.fullmatch(clause) or clause in extra_clauses:
            continue
        if extra_clauses and _INFERENCE_LIMIT.fullmatch(clause):
            continue
        raise ModelValidationError("不确定性或未知说明含有未能核对的分句")


def _validate_inference_claim(
    text: str, cited: list[Entry], question: str, process_record: Entry | None,
) -> str:
    """Return the supported topic after consuming the entire inference segment."""
    wording = _statement(text)
    if (_POINT4_CONFIRMATION.search(wording) or _CONFIRMED_PREFIX.match(wording)
            or _POINT4_NEW_DECISION.search(wording)):
        raise ModelValidationError("推断文字误述为已确认或既成决定")
    if process_record is not None:
        # Both callers supply this record only after the local question AND the
        # complete review/owner-decision record passed the Z-02 process grammar.
        if cited == [process_record] and wording == _statement(process_record.content):
            return ""
        raise ModelValidationError("核实流程的推断须保留所选完整流程")

    question_scope, question_body = _split_schedule_scope(_compact(question).replace("熄灯", "关灯"))
    claim_scope, body = _split_schedule_scope(wording)
    request = _DISCUSSION_QUESTION.fullmatch(question_body)
    if not request or (claim_scope and not question_scope):
        raise ModelValidationError("原问题或候选条件不属于可核对的协商关系")
    topics = {name.removeprefix("宿舍") for name in re.split(r"[和与、]", request["topics"])}

    restatement = _TALK_PREFERENCE.fullmatch(body)
    if restatement:
        topic = restatement["topic"]
    else:
        # A hypothetical context supplies the reason to ask about schedules;
        # the cited preference must independently support negotiating lights.
        steps = re.split(r",?再", body)
        if (not question_scope or len(steps) != 2 or not _ASK_SCHEDULE.fullmatch(steps[0])
                or not _DISCUSS_LIGHTS.fullmatch(steps[1])):
            raise ModelValidationError("推断中有未能逐项核对的动作或独立陈述")
        topic = "关灯时间"
    if topic not in topics:
        raise ModelValidationError("推断对象不是原问题所问的协商事项")

    for entry in cited:
        source = _TALK_PREFERENCE.fullmatch(_statement(entry.content))
        if not source or source["topic"] != topic:
            raise ModelValidationError("所引依据未完整支持该对象的先协商偏好")
        if restatement and source["hedge"] and not restatement["hedge"]:
            raise ModelValidationError("推断转述不得删去依据中的不确定性")
        condition = _compact(entry.condition)
        if condition not in ("", "通用", "不限", "无特定条件") and not (
            condition == claim_scope == question_scope
        ):
            raise ModelValidationError("问题与推断未共同保留所引依据的适用条件")
    return topic


@dataclass(frozen=True)
class ValidatedSegment:
    text: str
    status: str
    evidence_ids: tuple[str, ...]
    uncertainty: str


def validate_natural_response(
    response: object,
    entries: list[Entry],
    *,
    question: str = "",
    allow_empty_evidence: bool = False,
    process_record: Entry | None = None,
) -> tuple[list[ValidatedSegment], list[Entry], str | None]:
    """Validate a point-4 natural-language candidate against this request's evidence."""
    if response is None:
        raise ModelValidationError("适配器未返回候选")
    if not isinstance(response, dict) or set(response) != {"segments", "follow_up"}:
        raise ModelValidationError("模型答复结构无效")
    raw_segments = response["segments"]
    follow_up = response["follow_up"]
    if not isinstance(raw_segments, list) or not 1 <= len(raw_segments) <= 4:
        raise ModelValidationError("模型片段数量无效")
    if follow_up is not None and (
        not isinstance(follow_up, str) or not follow_up.strip() or len(follow_up) > 200
    ):
        raise ModelValidationError("模型追问格式无效")

    by_id: dict[str, Entry] = {}
    for entry in entries:
        if not isinstance(entry.id, str) or not entry.id or entry.id in by_id:
            raise ModelValidationError("本次适用依据结构无效")
        by_id[entry.id] = entry
    if len(by_id) > 3:
        raise ModelValidationError("本次适用依据超过上限")
    if not by_id and not allow_empty_evidence:
        raise ModelValidationError("模型候选缺少可用依据")

    validated: list[ValidatedSegment] = []
    used_ids: set[str] = set()
    ordered_ids: list[str] = []
    total_text = 0
    has_unknown = False

    for index, raw in enumerate(raw_segments):
        if not isinstance(raw, dict) or set(raw) != {"text", "status", "evidence_ids", "uncertainty"}:
            raise ModelValidationError("模型片段结构无效")
        text = raw["text"]
        status = raw["status"]
        ids = raw["evidence_ids"]
        uncertainty = raw["uncertainty"]
        if not isinstance(text, str) or not text.strip() or len(text) > 300:
            raise ModelValidationError("模型文字长度或格式无效")
        if not isinstance(uncertainty, str) or len(uncertainty) > 200:
            raise ModelValidationError("模型不确定性格式无效")
        if status not in ("confirmed", "inference", "unknown"):
            raise ModelValidationError("模型认识状态无效")
        if not isinstance(ids, list) or len(ids) > 3:
            raise ModelValidationError("模型依据列表无效")
        if any(not isinstance(item, str) or not item for item in ids):
            raise ModelValidationError("模型依据编号格式无效")
        if len(set(ids)) != len(ids):
            raise ModelValidationError("重复引用依据")
        if used_ids.intersection(ids):
            raise ModelValidationError("跨片段重复引用依据")
        if any(item not in by_id for item in ids):
            raise ModelValidationError("引用编号不存在或不是本次适用依据")

        total_text += len(text)
        if total_text > 600:
            raise ModelValidationError("模型答复总长度超限")
        if any(category(char) in ("Cc", "Cf") and char not in "\r\n\t" for char in text):
            raise ModelValidationError("模型文字格式无效")
        if SIMULATION_LABEL in text:
            raise ModelValidationError("模拟答复标注只能由本机添加")
        _check_output(text)
        if uncertainty:
            _check_output(uncertainty)

        cited = [by_id[item] for item in ids]
        if status == "confirmed":
            if not cited or uncertainty or any(item.status != "用户确认" for item in cited):
                raise ModelValidationError("确认状态与依据状态不符")
            if not any(part.strip() for part in _SENTENCE_END.split(text)):
                raise ModelValidationError("模型文字没有可用表述")
            for item in cited:
                try:
                    validate_reply_claim(text, item)
                except ModelValidationError:
                    raise ModelValidationError("模型表述无法由所引依据支持") from None
        elif status == "inference":
            if (not cited or not uncertainty
                    or any(item.status not in ("用户确认", "模型推断") for item in cited)):
                raise ModelValidationError("推断状态、依据或不确定性无效")
            topic = _validate_inference_claim(text, cited, question, process_record)
            # These are descriptions of this segment, never proof of its claim.
            notes = [f"第{'一二三四'[index]}项仍是有限推断"]
            if has_first_person(text):
                notes.append("第一人称表达仍须本人确认")
            if len(cited) == 1 and topic:
                notes.append(f"依据只有{topic}偏好")
                if cited[0].status == "模型推断":
                    notes.append("这是依据一条尚未确认的偏好所作的有限推断")
            _validate_epistemic_text(uncertainty, extra_clauses=tuple(notes))
        else:
            has_unknown = True
            if uncertainty == "" or any(item.status != "尚未知晓" for item in cited):
                raise ModelValidationError("未知状态须保留不确定性且不得引用肯定依据")
            _validate_epistemic_text(text)
            _validate_epistemic_text(uncertainty)
            _check_specifics(text, [item.content + " " + item.condition for item in cited])
        used_ids.update(ids)
        ordered_ids.extend(ids)
        validated.append(ValidatedSegment(text, status, tuple(ids), uncertainty))

    if used_ids and len(used_ids) > len(by_id):
        raise ModelValidationError("模型引用总数超过本次依据数")
    if has_unknown and (not isinstance(follow_up, str) or "?" not in follow_up and "？" not in follow_up):
        raise ModelValidationError("未知片段必须提出具体追问")
    if follow_up is not None:
        _check_output(follow_up)
        if not has_unknown:
            raise ModelValidationError("只有含未知片段的答复可以附追问")
        if not _FOLLOW_UP_QUESTION.fullmatch(_compact(follow_up)):
            raise ModelValidationError("未知追问须为能完整核对的具体问题")
    if by_id and not used_ids:
        raise ModelValidationError("有可用依据时答复必须引用至少一条")
    if not by_id and allow_empty_evidence:
        if any(item.status != "unknown" or item.evidence_ids for item in validated) or not follow_up:
            raise ModelValidationError("空依据模式只允许未知片段并必须追问")

    ordered_entries = [by_id[item] for item in ordered_ids]
    return validated, ordered_entries, follow_up


def validate_proposal_text(text: object, correction: str) -> None:
    summary_keys = [_claim_key(part) for part in _SENTENCE_END.split(correction) if _claim_key(part)]
    claims = list(_claim_parts(_check_output(text)))
    for claim, _, _ in claims:
        _check_specifics(claim, [correction])
    if not summary_keys or any(confirmed for _, confirmed, _ in claims) or (
        [_claim_key(claim) for claim, _, _ in claims] != summary_keys
    ):
        raise ModelValidationError("提议内容无法由本次更正摘要支持")
