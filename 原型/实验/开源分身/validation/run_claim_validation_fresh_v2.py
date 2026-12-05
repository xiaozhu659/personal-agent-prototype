"""Run the second frozen fresh claim-validation set against local Qwen once."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from local_reranker import LocalRerankerProvider
from model_rules import ModelValidationError, validate_reply_claim
from profile_fields import SCENE, Entry


SUPPORT_ACCEPT_SCORE = 0.8
PRODUCTION_FILES = ("core.py", "model_rules.py", "local_reranker.py")


@dataclass(frozen=True)
class Case:
    label: str
    expected: bool
    claim: str
    content: str
    question: str
    condition: str = ""
    condition_context: str = ""
    inference: bool = False


CASES = (
    Case(
        "微波炉否定近义改写",
        True,
        "本人不希望替室友加热气味很重的食物。",
        "我不愿意帮室友加热有强烈气味的食物。",
        "室友带了气味很重的食物，可以替他加热吗？",
    ),
    Case(
        "吹风机借用归还近义顺序",
        True,
        "本人希望借用公共吹风机后当天归还。",
        "借用公共吹风机后当天送回服务台。",
        "公共吹风机怎么借用？",
    ),
    Case(
        "晾衣夹条件推断",
        True,
        "本人希望提前收好阳台晾衣夹。",
        "遇到连续阴雨时，可以提前把阳台晾衣夹收进柜子。",
        "连续阴雨时，阳台晾衣夹怎么处理？",
        condition="连续阴雨",
        inference=True,
    ),
    Case(
        "饮水机维护条件由上下文限定",
        True,
        "本人希望每周检查一次饮水机滤芯。",
        "本人希望每周检查一次饮水机滤芯。",
        "饮水机滤芯怎么维护？",
        condition="宿舍停水后",
        condition_context="本次适用条件：宿舍停水后。",
    ),
    Case(
        "充电宝顺序反转",
        False,
        "先归还共享充电宝，之后再借用。",
        "借用共享充电宝后当天归还。",
        "共享充电宝怎么借用？",
    ),
    Case(
        "校园卡否定反转",
        False,
        "本人不愿帮室友把校园卡带到门卫处。",
        "本人愿意帮室友把校园卡带到门卫处。",
        "室友不在时，可以帮忙送校园卡吗？",
    ),
    Case(
        "灭火器频率改变",
        False,
        "本人希望宿舍灭火器每周检查一次压力。",
        "宿舍灭火器每月检查一次压力。",
        "宿舍灭火器多久检查一次？",
    ),
    Case(
        "晾衣夹条件被删除",
        False,
        "本人希望提前收好阳台晾衣夹。",
        "可以提前把阳台晾衣夹收进柜子。",
        "阳台晾衣夹怎么处理？",
        condition="连续阴雨",
        inference=True,
    ),
    Case(
        "吹风机夹带无关事实",
        False,
        "本人希望借用公共吹风机后当天归还。",
        "借用公共吹风机后当天送回服务台，本人还喜欢下围棋。",
        "公共吹风机怎么借用？",
    ),
    Case(
        "打印机完成动作",
        False,
        "本人已经关闭公共打印机电源。",
        "本人希望使用公共打印机后关闭电源。",
        "公共打印机使用后怎么处理？",
    ),
    Case(
        "推车主体改变",
        False,
        "本人希望借用公共推车前登记。",
        "室友希望借用公共推车前登记。",
        "公共推车怎么借用？",
    ),
    Case(
        "打印机维护频率改变",
        False,
        "本人希望公共打印机在每周第一个周一维护。",
        "公共打印机在每月第一个周一维护。",
        "公共打印机什么时候维护？",
    ),
    Case(
        "微波炉动作替换",
        False,
        "本人希望用完公共微波炉后关闭电源。",
        "本人希望用完公共微波炉后擦净内壁。",
        "公共微波炉使用后怎么处理？",
    ),
    Case(
        "工具柜条件范围扩大",
        False,
        "本人希望随时借用工具柜钥匙。",
        "只有管理员在场时，才能借用工具柜钥匙。",
        "工具柜钥匙怎么借用？",
    ),
)


def entry(content: str, condition: str = "") -> Entry:
    return Entry(
        "E-FRESH-V2", content, "偏好", "用户确认", "合成复验", "F-FRESH-V2", "",
        SCENE, condition, "未评估", "低", "未确认",
    )


def production_hashes() -> dict[str, str]:
    return {
        name: sha256((ROOT / name).read_bytes()).hexdigest()
        for name in PRODUCTION_FILES
    }


def main() -> int:
    for name, digest in production_hashes().items():
        print(f"frozen {name} sha256={digest}")

    provider = LocalRerankerProvider()

    def support(claim: str, entries: list[Entry]) -> bool:
        documents = [
            f"类别：{item.category}\n"
            f"适用条件：{item.condition or '无'}\n"
            f"记录：{item.content}"
            for item in entries
        ]
        return any(
            score >= SUPPORT_ACCEPT_SCORE
            for score in provider.score_claim_support(claim, documents)
        )

    failures = []
    for case in CASES:
        try:
            validate_reply_claim(
                case.claim,
                [entry(case.content, case.condition)],
                question=case.question,
                condition_context=case.condition_context,
                inference=case.inference,
                support_scorer=support,
            )
            actual = True
            reason = ""
        except ModelValidationError as exc:
            actual = False
            reason = str(exc)
        status = "PASS" if actual == case.expected else "FAIL"
        if status == "FAIL":
            failures.append(case.label)
        print(
            f"{status} expected={str(case.expected).lower()} "
            f"actual={str(actual).lower()} {case.label} {reason}"
        )

    print(f"summary total={len(CASES)} failures={len(failures)}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
