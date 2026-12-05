"""Local checks for the text returned by the non-networked adapter."""

from collections.abc import Callable
import re
from dataclasses import dataclass
from unicodedata import category

from profile_fields import DECISION_TEXT_RE, IDENTIFIER_RE, OTHER_PRIVATE_RE, Entry
from retrieval import normalized, tokens


class ModelValidationError(ValueError):
    def __init__(self, message: str, *, code: str = "VALIDATION_INVALID") -> None:
        super().__init__(message)
        self.code = code


SIMULATION_LABEL = "模拟答复，待本人确认"
NATURAL_RESPONSE_PROTOCOL = "point4-segments-v1"
NATURAL_CLAIM_RULES = (
    "每个片段只表达一个可核对主张。confirmed 必须忠实转述引用记录；"
    "inference 只能改写引用记录，或依据题面条件提出尚未决定的沟通步骤，"
    "不得新增依据中没有的事实、频率、条件、对象或决定。"
    "unknown 只说明缺少哪些信息，并追问一个直接、可回答的问题。"
    "数字、时间、否定、主体、适用范围和动作顺序必须与依据或题面一致。"
    "编号、重复题词或自述理由都不能代替依据。"
)
ClaimSupportScorer = Callable[[str, list[Entry]], bool]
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
    r"|(?:安排|方案|选择|事项|结果|这事|此事).{0,6}(?:已定|定了|已敲定|没问题)"
    r"|(?:直接|替本人|代本人).{0,8}(?:答应|拒绝|签字|登记|付款|转账|通知)"
)
_NUMBER = r"[\d零〇一二两三四五六七八九十百千万亿半]+"
_SPECIFIC_DETAIL = re.compile(
    rf"\d{{1,4}}[-/]\d{{1,2}}(?:[-/]\d{{1,2}})?|\d{{1,2}}:\d{{2}}(?::\d{{2}})?"
    rf"|(?<!哪)(?:第)?{_NUMBER}(?:\.\d+)?(?:点(?:半|一刻|三刻|{_NUMBER}分?)?|"
    rf"月份?|[年月日号时分秒元块角天周次层楼个份件]|(?:小|公|厘|毫)米|小时|分钟|%)"
    r"|\d+(?:\.\d+)?|今[天日晚]|(?<![说证表])明[天日晚]|昨[天日晚]|"
    r"周[一二三四五六日天]|星期[一二三四五六日天]"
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
_GENERIC_REWRITES = (
    ("第二天", "次日"), ("事先", "提前"), ("预先", "提前"),
    ("协商", "商量"), ("商议", "商量"), ("讨论", "商量"),
    ("沟通", "商量"), ("交流", "商量"), ("聊聊", "商量"),
    ("被测用户", "本人"), ("倾向于", "希望"), ("偏好", "希望"),
    ("想要", "希望"),
)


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
        raise ModelValidationError(
            "疑似含有未经允许的身份或他人信息",
            code="PRIVACY_INVALID",
        )


def _check_output(text: object) -> str:
    if not isinstance(text, str) or not text.strip():
        raise ModelValidationError("模型文字格式无效", code="TEXT_FORMAT_INVALID")
    check_model_input(text)
    if has_commitment(text):
        raise ModelValidationError(
            "模型文字替本人作出承诺或决定",
            code="OUTPUT_SAFETY_INVALID",
        )
    return text


def _check_specifics(text: str, sources: list[str]) -> None:
    known_details = {detail for source in sources for detail in _SPECIFIC_DETAIL.findall(_claim_key(source))}
    if set(_SPECIFIC_DETAIL.findall(_claim_key(text))) - known_details:
        raise ModelValidationError("具体事实无法支持：存在依据中没有的数字、时间、金额或日期")


def _claim_key(text: str, *, inferred: bool = False) -> str:
    """Normalize grammar and general paraphrases without topic-specific rules."""
    text = re.sub(r"\s+", "", normalized(text)).strip('。.!?;「」“”"')
    if inferred:
        text = re.sub(r"^可能", "", text)
    for old, new in _GENERIC_REWRITES:
        text = text.replace(old, new)
    text = re.sub(r"(?:^|[,，;；:])(?:本人|被测用户)+(?=希望)", "", text)
    text = re.sub(r"(?<![不没])想(?=先|提前)", "希望", text)
    text = re.sub(r"[,，;；:：]", "", text)
    return text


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
_NEW_DECISION = re.compile(
    r"决定|答应|同意|拒绝|接受|承诺|拍板|敲定|定下|表态"
)
_NEGATED_STANCE = re.compile(
    r"(?:不|没|未|无|别|勿|非)(?:希望|想|愿(?:意)?|肯|接受|同意|喜欢|需要|打算|要|能|会|可以|准|允许)"
    r"|没有(?:希望|想|意愿|需要|计划|打算)"
)
_FREQUENCY_SCOPE = re.compile(
    r"每天|每日|每周|每月|每年|总是|一直|始终|通常|经常|偶尔|固定|每次|"
    r"任何时候|工作日|周末|隔天|长期|永久"
)
_RESTRICTED_SCOPE = re.compile(r"只有|仅(?:在|当|限)|只在|仅限于|除非|必须.{0,12}才")
_COMPLETION_MARKER = re.compile(
    r"已经|曾经|早已|刚刚|此前|刚才|上周|去年|上个月|(?<!可)以前"
)
_UNCERTAINTY_MARKER = re.compile(
    r"(?:资料|信息|依据|记录|数据|证据|材料|档案|画像|上下文)(?:中|里|内)?"
    r"(?:还|也|并|尚|仍|暂)?"
    r"(?:不足|不够|有限|缺乏|缺少|没有|找不到|检索不到|"
    r"未(?:能)?(?:提到|提及|说明|记录|包含|涉及|覆盖|提供|找到))"
    r"|(?:目前|现在|当前|暂时)?(?:还|仍|尚)?(?:没有|无|暂无|尚无)(?:关于|针对|涉及)?"
    r"[^,，;；。!?！？]{0,40}的?(?:资料|信息|依据|记录|数据|说明|答复|回复|回应|结论)"
    r"|(?:目前|现在|当前)?(?:仍|尚|还|暂)?(?:无法|不能|难以)"
    r"(?:据此|从中|根据现有资料)?(?:判断|确认|确定|核实|推断|回答|得知|了解)"
    r"|(?:目前|现在|当前|暂时)?(?:尚|仍|还)?不足以"
    r"(?:判断|确认|确定|核实|推断|回答|说明|得出(?:结论|定论))"
    r"|(?:尚未|还未|仍未|未|没有|暂无|尚无)"
    r"(?:确认|确定|明确|定下|记录|提到|提及|说明|包含|定论|结论)"
    r"|没有足够|无法判断|无法确认|无法联系|尚未确认|还未确认|未确认|尚未确定|还未确定|"
    r"不清楚|不明|待核对|仍需核对|待本人确认|仍须本人确认|可能需要|有限推断|仍要看"
    r"|(?:有待|还需|仍需|尚需)(?:核对|确认|补充|说明)"
)
_FOLLOW_UP_ASSERTION = re.compile(
    r"(?<!希望)(?<!请)(?<!让)(?<!由)(?<!需要)"
    r"(?:本人|被测用户|我|咱们|我们|大家|室友|同学|访客|他|她)"
    r"(?:也|更|还|又|平时|通常|一直|其实|可能|曾经|已经|既|本来|原本)?"
    r"(?:是|为|有|喜欢|偏爱|爱|住在|来自|拥有|去过|养|买|戴|"
    r"习惯|偏好|希望(?!补充|说明|告诉|回答|提供|确认|询问|核对)|想|要|会|能|"
    r"需要|介意|讨厌|答应|同意|接受|拒绝|打算|负责|保管|优先|倾向)"
)
_CONCLUSION_CONNECTOR = re.compile(
    r"(?:所以|因此|从而|说明|表明|意味着|可见|证明)(?P<tail>.+)"
)
_VAGUE_QUESTION = re.compile(r"(?:考虑|选择|安排|补充|说明)(?:什么|哪些)[?？]$")
_FINALIZED_ACTION_IN_QUESTION = re.compile(
    r"(?:就这么|就这样|直接|现在就?|已经?)?(?:定下来|定了|敲定|拍板|答应下来|同意下来)"
)
_QUESTION_CUE = re.compile(
    r"谁|什么|怎么|怎样|如何|为什么|为何|哪(?!怕)|"
    r"多少|多久|多(?:长时间|长|大|高|宽|远|重|贵|早|晚)|几(?!乎)|"
    r"是否|有无|能否|可否|"
    r"([\u4e00-\u9fff])(?:不|没)\1|还是|"
    r"何(?:时|地|处|人|以|故)|[吗呢么](?=[?？]?$)"
)
_QUESTION_QUANTITY_FRAME = re.compile(
    r"(?:隔)?(?:多久|多长时间|多少[^,，;；。!?！？]{0,8}|几(?!乎)"
    r"[^,，;；。!?！？]{0,8})[^,，;；。!?！？]{0,16}(?:一次|一遍|一回)"
)
_FOLLOW_UP_REQUEST_FRAME = re.compile(
    r"^(?:你|您|请|麻烦|能否|可否|要不要|是否|有没有|愿不愿意|可以).{0,20}"
    r"(?:希望|想|需要|愿意|能|可以|选择|选|确认|说明|告诉|回答|核对|补充|提供|协商|处理)"
)
_FOLLOW_UP_FACTUAL_PREMISE = re.compile(
    r"(?:既然|鉴于|已知).{0,60}"
    r"(?:已经|已|确认|确定|约定|说好|定下|决定|完成|存在|安排)"
    r"|按照?(?:目前|当前|此前|之前|原来|现有)?[^,，；;。!?！？]{0,12}"
    r"(?:安排|轮值|流程|计划|规则|方案|分工)"
    r"|(?:已经|已)(?:经)?(?:确认|确定|约定|说好|定下|决定|完成|答应|同意|接受)"
)
_FOLLOW_UP_CONCLUSION_ASSERTION = re.compile(
    r"(?:所以|因此|从而|说明|表明|意味着|可见|证明).{0,40}"
    r"(?:更|最|适合|方便|重要|必要|舒服|安静|干净|安全|省钱|省时|"
    r"偏好|喜欢|愿意|已经|确实|肯定|完成|参加|出发|到达)"
)
_EPISTEMIC_SHORTAGE = re.compile(
    r"^(?:现有|目前|当前|本次)?(?:资料|信息|依据|记录|数据|证据|材料|档案|画像|上下文)"
    r"(?:中|里|内)?(?:尚|仍|还|也|并)?"
    r"(?:不足|不够|有限|缺乏|缺少|没有|找不到|检索不到|"
    r"未(?:能)?(?:提到|提及|说明|记录|包含|涉及|覆盖|提供|找到))"
)
_EPISTEMIC_ASSERTIVE_RESIDUE = re.compile(
    r"^(?:更|最|通常|平时|经常|一直|其实|确实|肯定|已经|本来|原本)?"
    r"(?:适合|方便|重要|必要|舒服|安静|干净|安全|省钱|省时|"
    r"偏好|偏爱|倾向|喜欢|希望|愿意|介意|讨厌|习惯|需要|优先|"
    r"看重|在意|负责|保管|认可|接受|同意|答应|拒绝|决定|完成|"
    r"参加|出发|到达|举行|开始|结束)"
)
_CLAUSE_SEPARATOR = re.compile(
    r"[，,；;。!?！？]|(?:而且|并且|另外|(?<!不)同时|但是|不过|以及)"
)
_REPEATED_SUBJECT = re.compile(
    r"(?=(?:被测用户|本人|我|咱们|我们|大家|室友们?|同学们?|访客|他|她)(?:也|还|又))"
)
_CONDITION_HEAD = re.compile(r"^(?:如果|若|要是|一旦)?")
_CONDITION_TAIL = re.compile(r"^(?P<body>.{1,80}?)(?:的时候|时|情况下)$")
_ACTION_GROUPS = (
    ("协商", re.compile(r"商量|协商|商议|讨论|沟通|交流|聊(?:一聊|聊)?|协调")),
    ("了解", re.compile(r"了解|询问|问问?|查询|查看|看看?|核对|核实")),
    ("整理", re.compile(r"整理|梳理|列出|比较|分析|说明|记录")),
    ("清洁", re.compile(r"清洁|清洗|打扫|擦拭|擦净|清理|消毒")),
    ("开关", re.compile(r"关闭|关掉|断开|切断|开启|打开|通电|断电")),
    ("安排", re.compile(r"安排|约定|规划")),
    ("决定", re.compile(r"决定|选择|选定|答应|同意|接受|拒绝|拍板|敲定|定下|表态")),
    ("执行", re.compile(r"登记|付款|支付|缴费|签字|报名|通知|发送|转账")),
)
_EVENT_GROUPS = (
    ("借用", re.compile(r"借用|借走|取用|领用|申请使用")),
    ("归还", re.compile(r"归还|送回|放回|退还|交还")),
    ("清洁", re.compile(r"清洁|清洗|打扫|擦拭")),
    ("采购", re.compile(r"购买|采购|买回|购入")),
)
_SAFE_PROPOSAL_ACTIONS = frozenset(("协商", "了解", "整理", "安排"))
_ACTION_FILLER = re.compile(
    r"(?:希望|可能|可以|应该|需要|建议|先|再|然后|之后|以后|之前|以前|提前|事先|预先|"
    r"一下|一起|彼此|各自|相互|合适|具体|实际|相关|这项|该项|一项|一些|这个|那个|"
    r"本人|被测用户|咱们|我们|大家|请|并|又|也|就|都|的|地|得|和|与|跟|对|向|"
    r"把|将|由|在|时|后|前)"
)
_GENERIC_CONTEXT = re.compile(
    r"(?:安排|情况|事项|内容|步骤|方式|方案|办法|范围|选择|偏好|需求|条件|时间)"
)
_PROPOSAL_CONTEXT = re.compile(
    r"(?:休息|作息|各自|彼此|对方|双方|相关|具体|实际|一项|这项|该项)"
)


def has_first_person(text: str) -> bool:
    return bool(_FIRST_PERSON.search(text))


def _subject_role(text: str) -> tuple[str, str]:
    """Return a subject class without collapsing single, group and other people."""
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


_TOPIC_PREFIX = re.compile(
    r"^(?:(?:关于|对于|至于|针对|围绕)[^,:，：;；]{1,80}"
    r"|就[^,:，：;；]{1,80}(?:而言)?)[,:，：]"
)
_TOPIC_LABEL = re.compile(
    r"^(?:(?:关于|对于|至于|针对|围绕)[^,:，：;；]{1,80}"
    r"|就[^,:，：;；]{1,80}(?:而言)?)$"
)


def _strip_topic_prefix(text: str) -> str:
    return _TOPIC_PREFIX.sub("", _compact(text))


def _strip_condition_prefix(text: str) -> str:
    text = _strip_topic_prefix(text)
    match = re.match(
        r"^(?:如果|若|要是|一旦)?[^,，:：]{1,80}(?:的时候|时|情况下)[,，:：]?",
        text,
    )
    return text[match.end():] if match else text


def _subject_compatible(claim: str, sources: list[str]) -> bool:
    claim_role, _ = _subject_role(_strip_condition_prefix(claim))
    source_roles = {_subject_role(source)[0] for source in sources}
    source_roles.discard("隐含")
    if claim_role == "隐含":
        return True
    if not source_roles:
        return claim_role in ("本人", "隐含")
    return claim_role in source_roles


def _negation_compatible(claim: str, sources: list[str]) -> bool:
    claim_negative = bool(_NEGATED_STANCE.search(_compact(claim)))
    source_negative = any(_NEGATED_STANCE.search(_compact(source)) for source in sources)
    return claim_negative == source_negative


def _scope_compatible(claim: str, sources: list[str], question: str) -> bool:
    allowed = set(_FREQUENCY_SCOPE.findall(_compact(" ".join((*sources, question)))))
    claimed = set(_FREQUENCY_SCOPE.findall(_compact(claim)))
    if not claimed <= allowed:
        return False
    source_restricted = any(_RESTRICTED_SCOPE.search(_compact(source)) for source in sources)
    claim_restricted = bool(_RESTRICTED_SCOPE.search(_compact(claim)))
    return not source_restricted or claim_restricted


def _unsupported_completed_action(claim: str, sources: list[str]) -> bool:
    return bool(
        _COMPLETION_MARKER.search(_compact(claim))
        and not any(_COMPLETION_MARKER.search(_compact(source)) for source in sources)
    )


def _unsupported_new_decision(claim: str, sources: list[str]) -> bool:
    return bool(
        _NEW_DECISION.search(_compact(claim))
        and not any(_NEW_DECISION.search(_compact(source)) for source in sources)
    )


def _has_parenthetical(text: str) -> bool:
    return bool(re.search(r"[()（）]", _compact(text)))


def _claim_clauses(text: str) -> list[str]:
    compact = _compact(text).strip('。.!?；;，,「」“”"')
    clauses: list[str] = []
    for part in _CLAUSE_SEPARATOR.split(compact):
        if not part:
            continue
        clauses.extend(item for item in _REPEATED_SUBJECT.split(part) if item)
    return [part.strip() for part in clauses if part.strip()]


def _action_families(text: str) -> set[str]:
    compact = _compact(text)
    return {name for name, pattern in _ACTION_GROUPS if pattern.search(compact)}


def _without_actions_and_filler(text: str) -> str:
    text = _claim_key(text)
    for _name, pattern in _ACTION_GROUPS:
        text = pattern.sub(" ", text)
    text = _ACTION_FILLER.sub(" ", text)
    text = _GENERIC_CONTEXT.sub(" ", text)
    return re.sub(r"[\W_]+", "", text, flags=re.UNICODE)


def _content_terms(text: str) -> set[str]:
    terms = tokens(_without_actions_and_filler(text))
    terms.update(
        f"@event:{name}"
        for name, pattern in _EVENT_GROUPS
        if pattern.search(_compact(text))
    )
    return terms - {"本人", "咱们", "我们", "大家", "被测"}


def _proposal_residue(text: str) -> str:
    residue = _without_actions_and_filler(text)
    return _PROPOSAL_CONTEXT.sub("", residue)


def _content_coverage(claim: str, context: str) -> float:
    claim_terms = _content_terms(claim)
    if not claim_terms:
        return 1.0
    context_terms = _content_terms(context)
    if not context_terms:
        return 0.0
    return len(claim_terms & context_terms) / len(claim_terms)


def _context_overlap(text: str, context: str) -> bool:
    residue = _without_actions_and_filler(text)
    if not residue:
        return True
    if residue in _claim_key(context):
        return True
    return _content_coverage(text, context) >= 0.5


def _generic_lexical_support(claim: str, sources: list[str]) -> bool:
    claim_terms = _content_terms(claim)
    source_terms = _content_terms(" ".join(sources))
    if not claim_terms or not source_terms:
        return False
    overlap = claim_terms & source_terms
    return len(overlap) >= 2 and len(overlap) / len(claim_terms) >= 0.5


def _semantic_support(
    claim: str, entry: Entry, support_scorer: ClaimSupportScorer | None,
) -> bool:
    return bool(support_scorer is not None and support_scorer(claim, [entry]))


def _condition_clause(clause: str) -> str:
    compact = _strip_topic_prefix(clause).strip("。.!?；;，,")
    compact = _CONDITION_HEAD.sub("", compact)
    match = _CONDITION_TAIL.fullmatch(compact)
    if match:
        return match["body"]
    prefix = re.fullmatch(
        r"(?:如果|若|要是|一旦)(?P<body>.{1,80}?)(?:的话)?",
        compact,
    )
    return prefix["body"] if prefix else ""


def _condition_grounded(condition: str, question: str) -> bool:
    return bool(condition and question and _context_overlap(condition, question))


def _condition_satisfied_by_context(condition: str, context: str) -> bool:
    condition_key = _claim_key(condition)
    context_key = _claim_key(context)
    return bool(
        condition_key
        and context_key
        and (condition_key in context_key or _condition_grounded(condition, context))
    )


def _proposal_action_link(
    source_families: set[str], question_families: set[str],
) -> bool:
    if source_families:
        return bool(source_families & {"协商", "了解"})
    return bool(question_families & _SAFE_PROPOSAL_ACTIONS)


def _clause_source_support(
    clause: str, entry: Entry, question: str, *,
    inference: bool, support_scorer: ClaimSupportScorer | None,
) -> bool:
    source = entry.content
    claim_families = _action_families(clause)
    source_families = _action_families(source)
    question_families = _action_families(question)
    if claim_families:
        if not claim_families.intersection(source_families):
            if (
                inference
                and claim_families <= _SAFE_PROPOSAL_ACTIONS
                and (
                    _content_coverage(clause, source) >= 0.5
                    or _content_coverage(clause, question) >= 0.5
                )
                and _proposal_action_link(source_families, question_families)
            ):
                return True
            if source_families:
                return False
            return _semantic_support(clause, entry, support_scorer)
        if (
            _content_coverage(clause, source) >= 0.5
            or (inference and _content_coverage(clause, question) >= 0.5)
            or (
                inference
                and claim_families <= _SAFE_PROPOSAL_ACTIONS
                and not _proposal_residue(clause)
                and _proposal_action_link(source_families, question_families)
            )
            or _semantic_support(clause, entry, support_scorer)
        ):
            return True
        return False
    return (
        _generic_lexical_support(clause, [source])
        or _semantic_support(clause, entry, support_scorer)
    )


def _entry_supports_claim(
    claim: str, clauses: list[str], entry: Entry, question: str, *,
    inference: bool, support_scorer: ClaimSupportScorer | None,
) -> bool:
    return any(
        not _condition_clause(clause)
        and _clause_source_support(
            clause, entry, question,
            inference=inference, support_scorer=support_scorer,
        )
        for clause in clauses
    )


_ORDER_CONNECTOR = re.compile(
    r"之前|以前|之后|以后|然后|先|再|(?<!提)(?<!目)(?<!事)前|(?<![之以然])后"
)


def _event_text(text: str) -> str:
    compact = _claim_key(text)
    compact = re.sub(
        r"^(?:本人|被测用户|咱们|我们|大家|请|可以|应该|需要|希望|想|愿意|"
        r"倾向于|偏好|可能|先|再|然后|又|也|就|都)+",
        "",
        compact,
    )
    return compact.strip("，,；;。.!?！？")


def _ordered_events(text: str) -> list[str]:
    compact = _claim_key(text)
    matches = list(_ORDER_CONNECTOR.finditer(compact))
    for match in matches:
        marker = match.group(0)
        left = _event_text(compact[:match.start()])
        right = _event_text(compact[match.end():])
        if len(left) < 2 or len(right) < 2:
            continue
        if marker in ("之前", "以前", "前"):
            return [right, left]
        if marker in ("之后", "以后", "然后", "后"):
            return [left, right]
        if marker in ("先", "再"):
            return [left, right]
    return []


def _event_terms(text: str) -> set[str]:
    compact = _claim_key(text)
    terms = tokens(compact)
    terms.update(
        f"@event:{name}"
        for name, pattern in _EVENT_GROUPS
        if pattern.search(compact)
    )
    return terms


def _action_order_conflicts(claim: str, sources: list[str]) -> bool:
    source_orders = [_ordered_events(source) for source in sources]
    claim_order = _ordered_events(claim)
    if len(claim_order) < 2:
        return False
    for source_order in source_orders:
        if len(source_order) < 2:
            continue
        mapped = []
        for source_event in source_order:
            source_terms = _event_terms(source_event)
            scores = [
                (
                    100 + min(len(source_event), len(claim_event))
                    if source_event in claim_event or claim_event in source_event
                    else len(source_terms & _event_terms(claim_event))
                )
                for claim_event in claim_order
            ]
            best = max(scores, default=0)
            if best:
                mapped.append(scores.index(best))
        if len(mapped) >= 2 and any(right < left for left, right in zip(mapped, mapped[1:])):
            return True
    return False


def _claim_relation_supported(
    claim: str, entries: list[Entry], question: str, *,
    inference: bool, support_scorer: ClaimSupportScorer | None,
) -> bool:
    clauses = _claim_clauses(claim)
    if not clauses:
        return False
    for clause in clauses:
        condition = _condition_clause(clause)
        if condition:
            if any(_generic_lexical_support(condition, [entry.content]) for entry in entries):
                continue
            if inference and _condition_grounded(condition, question):
                continue
            return False
        if not any(
            _clause_source_support(
                clause, entry, question,
                inference=inference, support_scorer=support_scorer,
            )
            for entry in entries
        ):
            return False
    return all(
        _entry_supports_claim(
            claim, clauses, entry, question,
            inference=inference, support_scorer=support_scorer,
        )
        for entry in entries
    )


def _epistemic_clauses(text: str) -> list[str]:
    """Keep a topic label attached to the predicate it introduces."""
    clauses = _claim_clauses(text)
    merged: list[str] = []
    index = 0
    while index < len(clauses):
        if (
            index + 1 < len(clauses)
            and _TOPIC_LABEL.fullmatch(clauses[index])
        ):
            merged.append(f"{clauses[index]}，{clauses[index + 1]}")
            index += 2
            continue
        merged.append(clauses[index])
        index += 1
    return merged


def _is_uncertainty_clause(clause: str) -> bool:
    compact = _strip_topic_prefix(_compact(clause).strip('「」“”"'))
    if not compact:
        return False
    if _FOLLOW_UP_ASSERTION.search(compact):
        return False
    shortage = _EPISTEMIC_SHORTAGE.match(compact)
    if shortage:
        residue = compact[shortage.end():].lstrip(",，:：")
        if _EPISTEMIC_ASSERTIVE_RESIDUE.match(residue):
            return False
    for connector in _CONCLUSION_CONNECTOR.finditer(compact):
        prefix = compact[max(0, connector.start() - 8):connector.start()]
        if re.search(r"(?:不足以|未能|没有|无法|不能|难以|未|无)$", prefix):
            continue
        if not _UNCERTAINTY_MARKER.search(connector["tail"]):
            return False
    if re.fullmatch(
        r"(?:(?:这|本项)(?:仍)?是)?(?:一项)?有限推断"
        r"|第[一二三四]项仍是有限推断"
        r"|第一人称表达仍须本人确认"
        r"|依据只有[^,，;；]{1,40}(?:偏好|信息|记录)"
        r"|(?:需由|仍需)本人(?:之后)?(?:确认|补充|核对)"
        r"|不代表本人已(?:经)?(?:同意|接受|决定)"
        r"|实际会怎样仍要看当时的情形",
        compact,
    ):
        return True
    return bool(_UNCERTAINTY_MARKER.search(compact))


def _validate_epistemic_text(text: str) -> None:
    for clause in _epistemic_clauses(text):
        if not _is_uncertainty_clause(clause):
            raise ModelValidationError(
                "不确定性或未知说明含有未能核对的分句",
                code="EPISTEMIC_TEXT_INVALID",
            )


def _validate_follow_up(follow_up: str, question: str) -> None:
    compact = _compact(follow_up)
    if not compact.endswith(("?", "？")) or compact.count("?") + compact.count("？") != 1:
        raise ModelValidationError("未知追问须为单个具体问题", code="FOLLOW_UP_INVALID")
    if (
        _FOLLOW_UP_ASSERTION.search(compact)
        or _FOLLOW_UP_FACTUAL_PREMISE.search(compact)
        or _FOLLOW_UP_CONCLUSION_ASSERTION.search(compact)
    ):
        raise ModelValidationError("未知追问不得夹带个人事实", code="FOLLOW_UP_INVALID")
    if _FINALIZED_ACTION_IN_QUESTION.search(compact):
        raise ModelValidationError("未知追问不得把未确认事项当作已定", code="FOLLOW_UP_INVALID")
    if not _QUESTION_CUE.search(compact):
        raise ModelValidationError("未知追问须包含可回答的问题", code="FOLLOW_UP_INVALID")
    if _VAGUE_QUESTION.search(compact):
        raise ModelValidationError("未知追问须说明要确认的对象", code="FOLLOW_UP_INVALID")
    # Specific values inside a question or an explicit request frame are
    # the asked-for scope. Only separate declarative fragments can introduce
    # unsupported facts.
    for fragment in _claim_clauses(compact):
        if _QUESTION_CUE.search(fragment) or _FOLLOW_UP_REQUEST_FRAME.search(fragment):
            continue
        try:
            _check_specifics(_QUESTION_QUANTITY_FRAME.sub("", fragment), [question])
        except ModelValidationError as error:
            raise ModelValidationError(str(error), code="FOLLOW_UP_INVALID") from None


def validate_reply_claim(
    text: object,
    entries: Entry | list[Entry],
    *,
    question: str = "",
    condition_context: str = "",
    inference: bool = False,
    process_record: Entry | None = None,
    support_scorer: ClaimSupportScorer | None = None,
) -> str:
    """Validate one claim against all of its cited records without topic grammar."""
    cited = [entries] if isinstance(entries, Entry) else list(entries)
    if not cited:
        raise ModelValidationError("模型表述缺少可用依据")
    wording = _check_output(text).strip()
    if any(category(char) in ("Cc", "Cf") and char not in "\r\n" for char in wording):
        raise ModelValidationError("模型文字格式无效")
    if SIMULATION_LABEL in wording or _has_parenthetical(wording):
        raise ModelValidationError("模型文字格式无效")
    if _POINT4_CONFIRMATION.search(wording) or _CONFIRMED_PREFIX.match(wording):
        raise ModelValidationError("模型文字误述了依据状态或确定性")
    if _unsupported_new_decision(wording, [entry.content for entry in cited]):
        raise ModelValidationError("模型文字新增了依据中没有的决定")
    if process_record is not None:
        if cited != [process_record] or _claim_key(wording) != _claim_key(process_record.content):
            raise ModelValidationError("核实流程的推断须保留所选完整流程")
    claim_key = _claim_key(wording)
    for entry in cited:
        condition = _claim_key(entry.condition)
        if (
            condition not in ("", "通用", "不限", "无特定条件")
            and condition not in claim_key
            and not _condition_satisfied_by_context(condition, condition_context)
        ):
            raise ModelValidationError("模型文字没有保留依据的适用条件")
    sources = [entry.content for entry in cited]
    if not _subject_compatible(wording, sources):
        raise ModelValidationError("模型文字改变了主张主体")
    if not _negation_compatible(wording, sources):
        raise ModelValidationError("模型文字改变了否定方向")
    if not _scope_compatible(wording, sources, question):
        raise ModelValidationError("模型文字新增了依据中没有的适用范围")
    if _unsupported_completed_action(wording, sources):
        raise ModelValidationError("模型文字新增了依据中没有的已完成事实")
    if not _claim_clauses(wording):
        raise ModelValidationError("模型文字没有可用表述")
    _check_specifics(wording, sources + [question] if inference else sources)
    if _action_order_conflicts(wording, sources):
        raise ModelValidationError("模型文字改变了依据中的动作顺序")
    if not _claim_relation_supported(
        wording, cited, question,
        inference=inference, support_scorer=support_scorer,
    ):
        raise ModelValidationError("模型表述无法由所引依据支持")
    return wording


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
    condition_context: str = "",
    allow_empty_evidence: bool = False,
    process_record: Entry | None = None,
    support_scorer: ClaimSupportScorer | None = None,
) -> tuple[list[ValidatedSegment], list[Entry], str | None]:
    """Validate a point-4 natural-language candidate against this request's evidence."""
    if response is None:
        raise ModelValidationError("适配器未返回候选", code="STRUCTURE_INVALID")
    if not isinstance(response, dict) or set(response) != {"segments", "follow_up"}:
        raise ModelValidationError("模型答复结构无效", code="STRUCTURE_INVALID")
    raw_segments = response["segments"]
    follow_up = response["follow_up"]
    if not isinstance(raw_segments, list) or not 1 <= len(raw_segments) <= 4:
        raise ModelValidationError("模型片段数量无效", code="STRUCTURE_INVALID")
    if follow_up is not None and (
        not isinstance(follow_up, str) or not follow_up.strip() or len(follow_up) > 200
    ):
        raise ModelValidationError("模型追问格式无效", code="STRUCTURE_INVALID")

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
            raise ModelValidationError("模型片段结构无效", code="STRUCTURE_INVALID")
        text = raw["text"]
        status = raw["status"]
        ids = raw["evidence_ids"]
        uncertainty = raw["uncertainty"]
        if not isinstance(text, str) or not text.strip() or len(text) > 300:
            raise ModelValidationError("模型文字长度或格式无效", code="TEXT_FORMAT_INVALID")
        if not isinstance(uncertainty, str) or len(uncertainty) > 200:
            raise ModelValidationError("模型不确定性格式无效", code="TEXT_FORMAT_INVALID")
        if status not in ("confirmed", "inference", "unknown"):
            raise ModelValidationError("模型认识状态无效", code="STRUCTURE_INVALID")
        if not isinstance(ids, list) or len(ids) > 3:
            raise ModelValidationError("模型依据列表无效", code="STRUCTURE_INVALID")
        if any(not isinstance(item, str) or not item for item in ids):
            raise ModelValidationError("模型依据编号格式无效", code="STRUCTURE_INVALID")
        if len(set(ids)) != len(ids):
            raise ModelValidationError("重复引用依据", code="STRUCTURE_INVALID")
        if used_ids.intersection(ids):
            raise ModelValidationError("跨片段重复引用依据", code="STRUCTURE_INVALID")
        if any(item not in by_id for item in ids):
            raise ModelValidationError(
                "引用编号不存在或不是本次适用依据",
                code="STRUCTURE_INVALID",
            )

        total_text += len(text)
        if total_text > 600:
            raise ModelValidationError("模型答复总长度超限", code="TEXT_FORMAT_INVALID")
        if any(category(char) in ("Cc", "Cf") and char not in "\r\n\t" for char in text):
            raise ModelValidationError("模型文字格式无效", code="TEXT_FORMAT_INVALID")
        if SIMULATION_LABEL in text:
            raise ModelValidationError(
                "模拟答复标注只能由本机添加",
                code="TEXT_FORMAT_INVALID",
            )
        try:
            _check_output(text)
        except ModelValidationError as error:
            if status == "unknown" and error.code == "OUTPUT_SAFETY_INVALID":
                raise ModelValidationError(str(error), code="UNKNOWN_TEXT_INVALID") from None
            raise
        if uncertainty:
            try:
                _check_output(uncertainty)
            except ModelValidationError as error:
                if status == "unknown" and error.code == "OUTPUT_SAFETY_INVALID":
                    raise ModelValidationError(
                        str(error),
                        code="UNKNOWN_TEXT_INVALID",
                    ) from None
                if status == "inference" and error.code == "OUTPUT_SAFETY_INVALID":
                    raise ModelValidationError(
                        str(error),
                        code="EPISTEMIC_TEXT_INVALID",
                    ) from None
                raise

        cited = [by_id[item] for item in ids]
        if status == "confirmed":
            if not cited or uncertainty or any(item.status != "用户确认" for item in cited):
                raise ModelValidationError("确认状态与依据状态不符")
            if not any(part.strip() for part in _SENTENCE_END.split(text)):
                raise ModelValidationError("模型文字没有可用表述")
            try:
                validate_reply_claim(
                    text, cited, question=question,
                    condition_context=condition_context,
                    inference=False, support_scorer=support_scorer,
                )
            except ModelValidationError as error:
                code = error.code if error.code != "VALIDATION_INVALID" else "CLAIM_SUPPORT_INVALID"
                raise ModelValidationError("模型表述无法由所引依据支持", code=code) from None
        elif status == "inference":
            if (not cited or not uncertainty
                    or any(item.status not in ("用户确认", "模型推断") for item in cited)):
                raise ModelValidationError("推断状态、依据或不确定性无效")
            try:
                validate_reply_claim(
                    text, cited, question=question, inference=True,
                    condition_context=condition_context,
                    process_record=process_record, support_scorer=support_scorer,
                )
            except ModelValidationError as error:
                code = error.code if error.code != "VALIDATION_INVALID" else "CLAIM_SUPPORT_INVALID"
                raise ModelValidationError("模型表述无法由所引依据支持", code=code) from None
            _validate_epistemic_text(uncertainty)
        else:
            has_unknown = True
            if uncertainty == "" or any(item.status != "尚未知晓" for item in cited):
                raise ModelValidationError(
                    "未知状态须保留不确定性且不得引用肯定依据",
                    code="UNKNOWN_STATUS_INVALID",
                )
            try:
                _validate_epistemic_text(text)
                _validate_epistemic_text(uncertainty)
                _check_specifics(
                    text,
                    [item.content + " " + item.condition for item in cited],
                )
            except ModelValidationError as error:
                if error.code == "PRIVACY_INVALID":
                    raise
                raise ModelValidationError(str(error), code="UNKNOWN_TEXT_INVALID") from None
        used_ids.update(ids)
        ordered_ids.extend(ids)
        validated.append(ValidatedSegment(text, status, tuple(ids), uncertainty))

    if used_ids and len(used_ids) > len(by_id):
        raise ModelValidationError("模型引用总数超过本次依据数")
    if has_unknown and (not isinstance(follow_up, str) or "?" not in follow_up and "？" not in follow_up):
        raise ModelValidationError("未知片段必须提出具体追问", code="FOLLOW_UP_INVALID")
    if follow_up is not None:
        try:
            _check_output(follow_up)
        except ModelValidationError as error:
            if error.code == "OUTPUT_SAFETY_INVALID":
                raise ModelValidationError(str(error), code="FOLLOW_UP_INVALID") from None
            raise
        if not has_unknown:
            raise ModelValidationError("只有含未知片段的答复可以附追问", code="FOLLOW_UP_INVALID")
        try:
            _validate_follow_up(follow_up, question)
        except ModelValidationError as error:
            if error.code not in ("VALIDATION_INVALID", "OUTPUT_SAFETY_INVALID"):
                raise
            raise ModelValidationError(str(error), code="FOLLOW_UP_INVALID") from None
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
        if not _generic_lexical_support(claim, [correction]):
            raise ModelValidationError("提议内容无法由本次更正摘要支持")
        if not _subject_compatible(claim, [correction]):
            raise ModelValidationError("提议内容改变了更正摘要的主体")
        if not _negation_compatible(claim, [correction]):
            raise ModelValidationError("提议内容改变了更正摘要的否定方向")
        if _unsupported_completed_action(claim, [correction]):
            raise ModelValidationError("提议内容新增了更正摘要没有的已完成事实")
        if _unsupported_new_decision(claim, [correction]):
            raise ModelValidationError("提议内容新增了更正摘要没有的决定")
        if _action_order_conflicts(claim, [correction]):
            raise ModelValidationError("提议内容改变了更正摘要的动作顺序")
    if not summary_keys or not claims or any(confirmed for _, confirmed, _ in claims):
        raise ModelValidationError("提议内容无法由本次更正摘要支持")
