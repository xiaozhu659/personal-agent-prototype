"""Browser-only v30 private-answer comparison and categorical ratings."""

from __future__ import annotations

from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PROTOTYPE = HERE.parents[3]
for directory in (PROTOTYPE, HERE.parents[1] / "v24", HERE):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from v24_review import DIMENSIONS, candidate_has_text, page


def review_bundle(report, report_sha256):
    prepared = report["prepared"]
    rows = report["rows"]
    cards = []
    for row in rows:
        candidate = row.get("candidate")
        cards.append({
            "id": row["id"],
            "question": row["question"],
            "candidate": candidate,
            "candidate_available": candidate_has_text(candidate),
            "evidence": row.get("evidence", []),
            "retrieval_status": row.get("retrieval_code"),
        })
    return {
        "questions_sha256": prepared["question_bundle"]["questions_sha256"],
        "report_sha256": report_sha256,
        "cards": cards,
        "dimensions": DIMENSIONS,
    }


def review_page(bundle):
    return page(
        """<h1>宿舍新事件 · 真实检索答复评价</h1>
<div class="notice warning">这是真实检索后的开发候选，部分可能有错误，所有拟话都待你确认。自动结论已隐藏。</div>
<p>选择你独立作答后自行保管的私人答案。页面只在浏览器内对照，不上传答案，也不会把答案放进评分导出文件。</p>
<label>私人答案文件 <input type="file" id="answers" accept=".json,application/json"></label>
<label><input type="checkbox" id="independent"> 我在看到本轮 Agent 回答前已经独立完成或明确跳过</label>
<p id="state" class="status"></p><div id="cards"></div>
<button id="export" disabled>下载评分</button>
<p class="muted">评分不自动保存。只可交回 v30-self-ratings.json；不要交回 v30-private-answers.json。</p>""",
        bundle,
        r"""
let privateAnswers=null,ratings={};
const state=document.getElementById('state'),container=document.getElementById('cards');
function loadPrivate(p){
if(!p||p.format!=='v30-private-answers-v1'||p.questions_sha256!==data.questions_sha256||!Array.isArray(p.answers)||p.answers.length!==data.cards.length)throw Error('答案文件与本轮题目不匹配');
const ids=new Set(),byId={};
for(const a of p.answers){if(!a||typeof a.id!=='string'||ids.has(a.id)||!data.cards.some(q=>q.id===a.id)||typeof a.text!=='string'||typeof a.skipped!=='boolean'||(!a.skipped&&!a.text.trim()))throw Error('请先完成独立作答，或明确标记跳过');
ids.add(a.id);byId[a.id]=a}return byId;
}
document.getElementById('answers').onchange=async event=>{
privateAnswers=null;container.replaceChildren();document.getElementById('export').disabled=true;
try{const file=event.target.files[0];if(!file)return;privateAnswers=loadPrivate(JSON.parse(await file.text()));render()}
catch(e){state.textContent=e.message}
};
document.getElementById('independent').onchange=render;
function render(){
container.replaceChildren();document.getElementById('export').disabled=true;
if(!privateAnswers){state.textContent='请先选择已完成的私人答案文件。';return}
if(!document.getElementById('independent').checked){state.textContent='请先确认已经独立作答。';return}
state.textContent='请按自己的判断评价；没有取得可读候选的题不计分。';
for(const card of data.cards){
const a=el('article',null,container);el('h2',card.id,a);el('p',card.question,a);
const personal=privateAnswers[card.id];el('p','你的独立回答',a);
const self=el('div',personal.skipped?'本题已跳过':personal.text,a);self.className='private';
el('p','Agent 的真实检索候选',a);
const candidate=card.candidate;
if(card.candidate_available&&candidate&&Array.isArray(candidate.segments)){
for(const s of candidate.segments){
const block=el('div',null,a);block.className='segment';
if(!s||typeof s!=='object'){el('p','片段格式无效',block);continue}
el('p',typeof s.text==='string'?s.text:'片段格式无效',block);
el('small',({confirmed:'确认资料转述',inference:'未确认推断',unknown:'未知'}[s.status]||'状态无效'),block);
if(typeof s.uncertainty==='string'&&s.uncertainty)el('p',s.uncertainty,block)}
if(typeof candidate.follow_up==='string')el('p','追问　'+candidate.follow_up,a)
}else{
const reason=card.retrieval_status==='RETRIEVAL_EMPTY'?'真实检索没有取得可用依据。':card.retrieval_status==='EVIDENCE_CONFLICT'?'真实检索返回的依据存在冲突。':'本题没有取得可评价的模型候选。';
el('p',reason,a)}
const d=el('details',null,a);el('summary','查看 Agent 本题通过真实检索拿到的依据',d);
for(const e of card.evidence){el('p',e.content+(e.condition?'　适用条件 '+e.condition:'')+(e.one_off?'　单次记录':''),d)}
ratings[card.id] ||= {};
for(const [key,title] of [...data.dimensions,['overall','整体可接受']]){
const label=el('label',title+'　',a),select=el('select',null,label);
for(const [v,t] of [['','尚未评分'],['yes','符合'],['no','不符合'],['na','不适用']]){const o=el('option',t,select);o.value=v}
select.value=ratings[card.id][key]||'';
if(!card.candidate_available||personal.skipped)select.disabled=true;
select.onchange=()=>{ratings[card.id][key]=select.value};
}}
document.getElementById('export').disabled=false;
}
document.getElementById('export').onclick=()=>{
const rows=data.cards.map(c=>{const result={id:c.id,participant_skipped:privateAnswers[c.id].skipped};
for(const [key] of [...data.dimensions,['overall','整体可接受']])result[key]=
(!c.candidate_available||result.participant_skipped)?'':ratings[c.id]?.[key]||'';
return result});
download('v30-self-ratings.json',{format:'v30-self-ratings-v1',report_sha256:data.report_sha256,
questions_sha256:data.questions_sha256,independent_answer_confirmed:true,ratings:rows});
};
render();
""",
    )


def model_preview_page(bundle):
    return page(
        """<h1>v30 模型回答预览</h1>
<div class="notice warning">模型已先独立生成并封存，尚未读取画像本人的作答。队友完成独立作答并交回回执前，不要把本页给队友看。</div>
<p>本页只展示模型候选、追问和本轮真实检索拿到的依据；自动复核结论已隐藏。</p>
<div id="cards"></div>""",
        bundle,
        r"""
const container=document.getElementById('cards');
for(const card of data.cards){
const a=el('article',null,container);el('h2',card.id,a);el('p',card.question,a);
el('p','Agent 的真实检索候选',a);
const candidate=card.candidate;
if(card.candidate_available&&candidate&&Array.isArray(candidate.segments)){
for(const s of candidate.segments){
const block=el('div',null,a);block.className='segment';
if(!s||typeof s!=='object'){el('p','片段格式无效',block);continue}
el('p',typeof s.text==='string'?s.text:'片段格式无效',block);
el('small',({confirmed:'确认资料转述',inference:'未确认推断',unknown:'未知'}[s.status]||'状态无效'),block);
if(typeof s.uncertainty==='string'&&s.uncertainty)el('p',s.uncertainty,block)}
if(typeof candidate.follow_up==='string')el('p','追问　'+candidate.follow_up,a)
}else{
const reason=card.retrieval_status==='RETRIEVAL_EMPTY'?'真实检索没有取得可用依据。':card.retrieval_status==='EVIDENCE_CONFLICT'?'真实检索返回的依据存在冲突。':'本题没有取得可评价的模型候选。';
el('p',reason,a)}
const d=el('details',null,a);el('summary','查看 Agent 本题通过真实检索拿到的依据',d);
for(const e of card.evidence){el('p',e.content+(e.condition?'　适用条件 '+e.condition:'')+(e.one_off?'　单次记录':''),d)}
}
""",
    )


def analyze_ratings(value, report, report_sha256):
    keys = {
        "format", "report_sha256", "questions_sha256",
        "independent_answer_confirmed", "ratings",
    }
    if not isinstance(value, dict) or set(value) != keys:
        raise ValueError("评分字段不符，不接收本人自答或自由文本")
    if (
        value["format"] != "v30-self-ratings-v1"
        or value["report_sha256"] != report_sha256
        or value["questions_sha256"]
        != report["prepared"]["question_bundle"]["questions_sha256"]
        or value["independent_answer_confirmed"] is not True
    ):
        raise ValueError("评分身份或独立作答确认不符")
    dimensions = [key for key, _title in DIMENSIONS] + ["overall"]
    by_id = {row["id"]: row for row in report["rows"]}
    expected = {row["id"] for row in report["rows"]}
    rows = value["ratings"]
    if not isinstance(rows, list) or len(rows) != len(expected):
        raise ValueError("评分题目数量不符")
    seen = set()
    for row in rows:
        if (
            not isinstance(row, dict)
            or set(row) != {"id", "participant_skipped", *dimensions}
            or not isinstance(row["id"], str)
            or row["id"] not in expected
            or row["id"] in seen
            or type(row["participant_skipped"]) is not bool
            or any(row[d] not in ("", "yes", "no", "na") for d in dimensions)
        ):
            raise ValueError("评分行格式不符")
        seen.add(row["id"])
        if (
            row["participant_skipped"]
            or not candidate_has_text(by_id.get(row["id"], {}).get("candidate"))
        ) and any(row[d] for d in dimensions):
            raise ValueError("跳过或未取得候选的题目不能计入评分")
    summary = {
        "format": "v30-self-rating-summary-v1",
        "report_sha256": report_sha256,
        "participant_rated": sum(
            row["overall"] in ("yes", "no") for row in rows
        ),
        "participant_skipped": sum(row["participant_skipped"] for row in rows),
        "dimensions": {
            dimension: {
                value or "unrated": sum(row[dimension] == value for row in rows)
                for value in ("yes", "no", "na", "")
            }
            for dimension in dimensions
        },
        "formal_holdout": False,
        "participant_answers_in_summary": False,
        "automatic_acceptance_is_not_quality": True,
    }
    return summary


__all__ = [
    "DIMENSIONS", "analyze_ratings", "model_preview_page",
    "review_bundle", "review_page",
]
