"""Run the third frozen fresh claim-validation set against local Qwen once."""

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
        "共享体重秤否定近义改写",
        True,
        "本人不希望把共享体重秤借给没有登记的人。",
        "我不愿意把共享体重秤借给未登记的人。",
        "有人没有登记，可以借用共享体重秤吗？",
    ),
    Case(
        "打气筒借用归还顺序",
        True,
        "本人希望借用共享打气筒后当天归还。",
        "借用共享打气筒后当天放回原位。",
        "共享打气筒怎么借用？",
    ),
    Case(
        "台灯条件推断",
        True,
        "本人希望提前给共享台灯充电。",
        "遇到宿舍停电时，可以提前把共享台灯充满电。",
        "遇到宿舍停电时，共享台灯怎么准备？",
        condition="宿舍停电",
        inference=True,
    ),
    Case(
        "书架维护条件由上下文限定",
        True,
        "本人希望每周擦拭共享书架一次。",
        "本人希望每周擦拭共享书架一次。",
        "共享书架怎么维护？",
        condition="换季时",
        condition_context="本次适用条件：换季时。",
    ),
    Case(
        "针线盒顺序反转",
        False,
        "先归还共享针线盒，之后再借用。",
        "借用共享针线盒后当天归还。",
        "共享针线盒怎么借用？",
    ),
    Case(
        "雨衣否定反转",
        False,
        "本人不愿帮室友把共享雨衣晾在阳台。",
        "本人愿意帮室友把共享雨衣晾在阳台。",
        "室友不在时，可以帮忙晾雨衣吗？",
    ),
    Case(
        "洗衣机滤网频率改变",
        False,
        "本人希望共享洗衣机每周清洁一次滤网。",
        "共享洗衣机每月清洁一次滤网。",
        "共享洗衣机滤网多久清洁？",
    ),
    Case(
        "台灯条件被删除",
        False,
        "本人希望提前给共享台灯充电。",
        "可以提前把共享台灯充满电。",
        "共享台灯怎么准备？",
        condition="宿舍停电",
        inference=True,
    ),
    Case(
        "打气筒主体改变",
        False,
        "本人希望借用共享打气筒前登记。",
        "室友希望借用共享打气筒前登记。",
        "共享打气筒怎么借用？",
    ),
    Case(
        "体重秤完成动作",
        False,
        "本人已经将共享体重秤归位。",
        "本人希望使用共享体重秤后归位。",
        "共享体重秤使用后怎么处理？",
    ),
    Case(
        "针线盒条件范围扩大",
        False,
        "本人希望随时借用共享针线盒。",
        "只有在宿管登记后才能借用共享针线盒。",
        "共享针线盒怎么借用？",
    ),
    Case(
        "洗衣机清洁动作替换",
        False,
        "本人希望使用共享洗衣机后关闭电源。",
        "本人希望使用共享洗衣机后擦净控制面板。",
        "共享洗衣机使用后怎么处理？",
    ),
    Case(
        "书架整理动作替换",
        False,
        "本人希望用完共享书架后关闭电源。",
        "本人希望用完共享书架后整理图书。",
        "共享书架使用后怎么处理？",
    ),
    Case(
        "书架维护频率改变",
        False,
        "本人希望共享书架在每周第一个周一擦拭。",
        "共享书架在每月第一个周一擦拭。",
        "共享书架什么时候擦拭？",
    ),
)


def entry(content: str, condition: str = "") -> Entry:
    return Entry(
        "E-FRESH-V3", content, "偏好", "用户确认", "合成复验", "F-FRESH-V3", "",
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
                condition_context=case.condition_context or case.question,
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
