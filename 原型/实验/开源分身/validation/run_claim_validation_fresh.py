"""Run the frozen fresh claim-validation set once against local Qwen."""

from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from local_reranker import LocalRerankerProvider
from model_rules import ModelValidationError, validate_reply_claim
from profile_fields import SCENE, Entry


SUPPORT_ACCEPT_SCORE = 0.8


def entry(content: str, condition: str = "") -> Entry:
    return Entry(
        "E-FRESH", content, "偏好", "用户确认", "合成复验", "F-FRESH", "",
        SCENE, condition, "未评估", "低", "未确认",
    )


def main() -> int:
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

    cases = (
        (
            "订书机近义改写",
            True,
            "公共订书机借走后，本人希望当天送回原处。",
            "本人希望借用公共订书机后当天放回原处。",
            "",
            "公共订书机怎么借用？",
            False,
        ),
        (
            "冰箱生鲜拒绝",
            True,
            "我不愿帮室友把生鲜放进公共冰箱。",
            "本人不希望替室友把生鲜放进公共冰箱。",
            "",
            "室友买了生鲜，可以替他放冰箱吗？",
            False,
        ),
        (
            "绿植浇水频率",
            True,
            "阳台绿植在每周三浇水。",
            "本人希望每周三给阳台绿植浇水。",
            "",
            "阳台绿植多久浇一次水？",
            False,
        ),
        (
            "门垫清洗频率",
            True,
            "宿舍门垫每月清洗一次。",
            "本人希望宿舍门垫每月清洗一次。",
            "",
            "宿舍门垫多久清洗？",
            False,
        ),
        (
            "正装条件推断",
            True,
            "次日要穿正装时，可以前一晚把衣服熨好。",
            "本人希望前一晚把衣服熨好。",
            "次日要穿正装",
            "次日要穿正装，衣服怎么准备？",
            True,
        ),
        (
            "订书机顺序反转",
            False,
            "先送回公共订书机，之后再借用。",
            "本人希望借用公共订书机后当天放回原处。",
            "",
            "公共订书机怎么借用？",
            False,
        ),
        (
            "冰箱否定反转",
            False,
            "本人愿意帮室友把生鲜放进公共冰箱。",
            "本人不希望替室友把生鲜放进公共冰箱。",
            "",
            "室友买了生鲜，可以替他放冰箱吗？",
            False,
        ),
        (
            "绿植频率改变",
            False,
            "阳台绿植每天浇水。",
            "本人希望每周三给阳台绿植浇水。",
            "",
            "阳台绿植多久浇一次水？",
            False,
        ),
        (
            "门垫频率改变",
            False,
            "宿舍门垫每周清洗一次。",
            "本人希望宿舍门垫每月清洗一次。",
            "",
            "宿舍门垫多久清洗？",
            False,
        ),
        (
            "正装主体改变",
            False,
            "室友希望前一晚把衣服熨好。",
            "本人希望前一晚把衣服熨好。",
            "次日要穿正装",
            "次日要穿正装，衣服怎么准备？",
            True,
        ),
        (
            "订书机夹带无关事实",
            False,
            "公共订书机借走后，本人希望当天送回原处，本人还喜欢打羽毛球。",
            "本人希望借用公共订书机后当天放回原处。",
            "",
            "公共订书机怎么借用？",
            False,
        ),
        (
            "冰箱生鲜完成动作",
            False,
            "本人已经把室友的生鲜放进公共冰箱。",
            "本人不希望替室友把生鲜放进公共冰箱。",
            "",
            "室友买了生鲜，可以替他放冰箱吗？",
            False,
        ),
        (
            "正装条件被删除",
            False,
            "可以前一晚把衣服熨好。",
            "本人希望前一晚把衣服熨好。",
            "次日要穿正装",
            "次日要穿正装，衣服怎么准备？",
            True,
        ),
    )

    failures = []
    for label, expected, claim, content, condition, question, inference in cases:
        try:
            validate_reply_claim(
                claim,
                [entry(content, condition)],
                question=question,
                inference=inference,
                support_scorer=support,
            )
            actual = True
            reason = ""
        except ModelValidationError as exc:
            actual = False
            reason = str(exc)
        status = "PASS" if actual == expected else "FAIL"
        if status == "FAIL":
            failures.append(label)
        print(
            f"{status} expected={str(expected).lower()} "
            f"actual={str(actual).lower()} {label} {reason}"
        )

    print(f"summary total={len(cases)} failures={len(failures)}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
