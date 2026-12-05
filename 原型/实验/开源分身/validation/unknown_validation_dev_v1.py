"""Repeatable development checks for unknown text and follow-up grammar.

These cases stay inside the university dormitory assignment scene. They are
development data, not a one-shot validation set.
"""

from dataclasses import dataclass
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from model_rules import ModelValidationError, validate_natural_response


@dataclass(frozen=True)
class Case:
    label: str
    text: str
    question: str
    follow_up: str | None
    expected_code: str = ""


CASES = (
    Case(
        "公共洗衣机登记的现有记录缺口",
        "对于公共洗衣机的使用登记，现有记录尚未说明。",
        "公共洗衣机的使用登记怎么安排？",
        "你希望先确认哪一类时段？",
    ),
    Case(
        "宿舍访客的回复缺口",
        "关于宿舍访客的报备方式，目前没有可核对的回复。",
        "宿舍访客的报备方式怎么确认？",
        "请说明哪些信息需要本人补充？",
    ),
    Case(
        "空调遥控器交接的资料不足",
        "针对空调遥控器的交接时段，现有信息不足以确认。",
        "空调遥控器的交接时段如何确认？",
        "你希望隔多久核对一次值日表？",
    ),
    Case(
        "公共区域整理的当前未知",
        "就搬入后的公共区域整理，当前尚未确认。",
        "搬入后的公共区域怎么整理？",
        "最终方案是固定轮值还是临时协商？",
    ),
    Case(
        "未知结论夹带个人行动",
        "现有记录尚未说明，因此本人已经提交入住登记。",
        "宿舍入住登记状态如何确认？",
        "你希望先确认哪一项安排？",
        "UNKNOWN_TEXT_INVALID",
    ),
    Case(
        "并列分句夹带清洁偏好",
        "关于阳台清洁轮值，资料不足，本人更偏好周五。",
        "阳台清洁轮值怎么确认？",
        "你希望在哪一天核对？",
        "UNKNOWN_TEXT_INVALID",
    ),
    Case(
        "缺少资料后直接写选择倾向",
        "现有资料不足更适合选择下铺。",
        "床位偏好怎么确认？",
        "你希望选在哪一侧？",
        "UNKNOWN_TEXT_INVALID",
    ),
    Case(
        "资料限制后夹带他人习惯",
        "宿舍资料有限，室友通常负责倒垃圾。",
        "宿舍值日怎么处理？",
        "你希望由谁负责？",
        "UNKNOWN_TEXT_INVALID",
    ),
    Case(
        "追问把已确认入住登记当作前提",
        "目前资料不足。",
        "宿舍入住登记状态如何确认？",
        "已知入住登记已确认，你希望何时搬入？",
        "FOLLOW_UP_INVALID",
    ),
    Case(
        "追问把当前值日安排当作前提",
        "目前资料不足。",
        "宿舍值日安排如何确认？",
        "按照当前值日安排，你希望由谁倒垃圾？",
        "FOLLOW_UP_INVALID",
    ),
    Case(
        "追问夹带本人换床同意",
        "目前资料不足。",
        "调换床位的状态如何确认？",
        "本人已经同意调换床位，你希望何时搬？",
        "FOLLOW_UP_INVALID",
    ),
    Case(
        "追问夹带个人偏好前提",
        "目前资料不足。",
        "宿舍作息怎么确认？",
        "本人更习惯早睡，你希望几点关灯？",
        "FOLLOW_UP_INVALID",
    ),
    Case(
        "追问以资料限制推出具体结论",
        "目前资料不足。",
        "宿舍值日排班怎么确认？",
        "资料不足说明晚班更合适，你希望选哪一班？",
        "FOLLOW_UP_INVALID",
    ),
)


def candidate(text: str, follow_up: str | None) -> dict:
    return {
        "segments": [{
            "text": text,
            "status": "unknown",
            "evidence_ids": [],
            "uncertainty": "现有资料没有相关记录。",
        }],
        "follow_up": follow_up,
    }


def main() -> int:
    failures = 0
    for case in CASES:
        actual_code = ""
        try:
            validate_natural_response(
                candidate(case.text, case.follow_up),
                [],
                question=case.question,
                allow_empty_evidence=True,
            )
        except ModelValidationError as error:
            actual_code = error.code
        passed = actual_code == case.expected_code
        failures += not passed
        print(
            f"{'PASS' if passed else 'FAIL'} {case.label} "
            f"expected={case.expected_code or 'accept'} actual={actual_code or 'accept'}"
        )
    print(f"summary total={len(CASES)} failures={failures}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
