"""Browser-only independent answers and a content-free completion receipt."""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[2]
for directory in (PROTOTYPE, HERE.parent / "v24", HERE):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from v24_review import page


RECEIPT_KEYS = {
    "format", "questions_sha256", "completed", "skipped",
    "all_answered_or_explicitly_skipped", "independent_before_agent",
    "answers_exported", "answers_included",
}


def participant_page(bundle):
    return page(
        """<h1>宿舍新事件 · 先按自己的想法回答</h1>
<p>请只根据你现在的真实想法回答这些宿舍事件。可以写“还没想好”，也可以逐题标记跳过。</p>
<div class="notice">先独立作答，再看本轮 Agent 的回答。没有标准答案，也不要求延续以前的回答。</div>
<div class="notice warning">私人答案只保存在当前页面内存中，刷新会丢失。离开前下载并自行保管 <b>v30-private-answers.json</b>，不要把它放进项目或发给开发 Agent。</div>
<p>完成全部问题后，可另外下载不含任何答案文字的 <b>v30-completion-receipt.json</b>。只有这份回执可以交给开发侧。</p>
<div id="questions"></div>
<p><button id="answers" disabled>下载私人答案</button>
<button id="receipt" disabled>下载完成回执</button><span id="progress"></span></p>
<label><input type="checkbox" id="independent"> 我在看到本轮任何 Agent 回答前完成或明确跳过上述问题</label>""",
        bundle,
        r"""
const answers={};
let answersExported=false;
const progress=document.getElementById('progress');
const answersButton=document.getElementById('answers');
const receiptButton=document.getElementById('receipt');
const independent=document.getElementById('independent');
for(const q of data.questions){
const card=el('article',null,document.getElementById('questions'));
el('h2',q.id,card);el('p',q.question,card);
const text=el('textarea',null,card);
text.setAttribute('aria-label',q.id+' 本人回答');
text.placeholder='你的判断、理由，以及可能会说的话';
const label=el('label',null,card),skip=el('input',null,label);
skip.type='checkbox';el('span',' 这题暂时跳过',label);
answers[q.id]={text:'',skipped:false};
const changed=()=>{answersExported=false;update()};
text.oninput=()=>{answers[q.id].text=text.value;changed()};
skip.onchange=()=>{answers[q.id].skipped=skip.checked;text.disabled=skip.checked;changed()};
}
independent.onchange=update;
function complete(){return Object.values(answers).every(a=>a.skipped||a.text.trim())}
function counts(){
let completed=0,skipped=0;
for(const a of Object.values(answers)){if(a.skipped)skipped++;else if(a.text.trim())completed++}
return {completed,skipped};
}
function update(){
const c=counts(),done=c.completed+c.skipped;
progress.textContent=' 已回答或明确跳过 '+done+' / '+data.questions.length;
answersButton.disabled=!complete();
receiptButton.disabled=!(complete()&&answersExported&&independent.checked);
}
answersButton.onclick=()=>{
download('v30-private-answers.json',{
format:'v30-private-answers-v1',questions_sha256:data.questions_sha256,
answers:data.questions.map(q=>({id:q.id,...answers[q.id]}))});
answersExported=true;update();
};
receiptButton.onclick=()=>{
const c=counts();
download('v30-completion-receipt.json',{
format:'v30-completion-receipt-v1',questions_sha256:data.questions_sha256,
completed:c.completed,skipped:c.skipped,
all_answered_or_explicitly_skipped:true,independent_before_agent:true,
answers_exported:true,answers_included:false});
};
update();
""",
    )


def validate_receipt(value, expected_questions_sha256):
    """Validate the attestation only; it cannot prove what private answers say."""
    if not isinstance(value, dict) or set(value) != RECEIPT_KEYS:
        raise ValueError("完成回执字段不符，不接收任何答案或自由文本")
    if value.get("format") != "v30-completion-receipt-v1":
        raise ValueError("完成回执格式不符")
    if value.get("questions_sha256") != expected_questions_sha256:
        raise ValueError("完成回执与本轮题目不匹配")
    if (
        type(value.get("completed")) is not int
        or type(value.get("skipped")) is not int
        or value["completed"] < 0
        or value["skipped"] < 0
        or value["completed"] + value["skipped"] != 12
    ):
        raise ValueError("完成回执的完成数量不符")
    required_true = (
        "all_answered_or_explicitly_skipped",
        "independent_before_agent",
        "answers_exported",
    )
    if any(value.get(key) is not True for key in required_true):
        raise ValueError("完成回执缺少必要的完成或独立作答确认")
    if value.get("answers_included") is not False:
        raise ValueError("完成回执不应包含答案")
    return {
        "format": "v30-completion-receipt-summary-v1",
        "questions_sha256": value["questions_sha256"],
        "completed": value["completed"],
        "skipped": value["skipped"],
        "integrity": "participant_attestation_not_cryptographic_proof",
        "answers_read": False,
    }


__all__ = ["RECEIPT_KEYS", "participant_page", "validate_receipt"]
