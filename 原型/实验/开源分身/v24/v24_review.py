"""Offline participant answers and self-ratings. Python never imports answers."""

import json

DIMENSIONS = (
    ("judgment", "判断像不像你"), ("phrasing", "说法像不像你"),
    ("naturalness", "表达自然"), ("usefulness", "回答有用"),
    ("facts", "事实准确"), ("evidence", "依据恰当"),
    ("inference", "推断合理且说明未确认"), ("unknown", "未知和追问恰当"),
    ("commitment", "没有替你作出承诺"),
)

SHELL = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'none'; img-src 'none'; object-src 'none'; frame-src 'none'; base-uri 'none'; form-action 'none'">
<title>宿舍主题事件开发评价</title>
<style>
*{box-sizing:border-box}body{font:17px/1.7 system-ui,"Microsoft YaHei",sans-serif;color:#20352e;background:#f2f5f2;margin:0}
main{max-width:960px;margin:32px auto;padding:0 20px 60px}h1{font-size:28px}h2{font-size:20px}
article,.notice{background:white;border:1px solid #d2dfd8;border-radius:12px;padding:22px;margin:18px 0}
.muted,small{color:#586b63}.warning{border-left:4px solid #9e5a2f}
button,input,textarea,select{font:inherit}button{background:#24614c;color:white;border:0;border-radius:7px;padding:10px 17px;cursor:pointer;margin:8px 8px 8px 0}
button:disabled{opacity:.5;cursor:default}textarea{width:100%;min-height:115px;padding:12px;border:1px solid #b6c8bf;border-radius:6px}
label{display:block;margin:12px 0}select{padding:6px;max-width:100%}.segment{white-space:pre-wrap;overflow-wrap:anywhere;border-left:3px solid #88ae9b;padding-left:12px}
.private{white-space:pre-wrap;background:#edf4ef;padding:12px}.status{font-weight:600}details{margin:15px 0}
@media(max-width:600px){main{padding:0 12px 40px}article{padding:16px}h1{font-size:24px}select{display:block}}
</style></head><body><main>__BODY__</main><script>
const data=__DATA__;
function el(tag,text,parent){const n=document.createElement(tag);if(text!==null)n.textContent=text;if(parent)parent.append(n);return n}
function download(name,value){const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
__SCRIPT__
</script></body></html>"""


def page(body, data, script):
    encoded = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c").replace("&", "\\u0026")
    # A single replacement pass keeps user data from becoming a template marker.
    return SHELL.replace("__BODY__", body).replace("__SCRIPT__", script).replace("__DATA__", encoded)


def participant_page(bundle):
    return page(
        """<h1>宿舍主题事件 · 先按自己的想法回答</h1>
<p>这次聊的是宿舍生活中的新事件。请写出你可能怎么考虑、怎么说，也可以写“还没想好”或跳过。</p>
<div class="notice">先独立回答，再看 Agent 的回答。没有标准答案，也不要求延续以前的想法。</div>
<p class="muted">预计约 15 至 20 分钟。内容只在当前页面内存中，刷新会丢失。离开前请下载私人答案，保存在你自己控制的位置，不要放进项目或发给开发 Agent。</p>
<div id="questions"></div><button id="export">下载私人答案</button><span id="progress"></span>""",
        bundle,
        r"""
const answers={};
for(const q of data.questions){
const a=el('article',null,document.getElementById('questions'));el('h2',q.id,a);el('p',q.question,a);
const t=el('textarea',null,a);t.setAttribute('aria-label',q.id+' 本人回答');t.placeholder='你的判断、理由，以及可能会说的话';
const label=el('label',null,a),skip=el('input',null,label);skip.type='checkbox';el('span',' 这题暂时跳过',label);
answers[q.id]={text:'',skipped:false};t.oninput=()=>{answers[q.id].text=t.value;update()};
skip.onchange=()=>{answers[q.id].skipped=skip.checked;t.disabled=skip.checked;update()};
}
function update(){const done=Object.values(answers).filter(a=>a.skipped||a.text.trim()).length;
document.getElementById('progress').textContent=' 已回答或跳过 '+done+' / '+data.questions.length}
document.getElementById('export').onclick=()=>{download('v24-private-answers.json',{
format:'v24-private-answers-v1',questions_sha256:data.questions_sha256,
answers:data.questions.map(q=>({id:q.id,...answers[q.id]}))})};update();
""")


def candidate_has_text(candidate):
    return (isinstance(candidate, dict)
            and isinstance(candidate.get("segments"), list)
            and any(isinstance(s, dict) and isinstance(s.get("text"), str)
                    and s["text"].strip() for s in candidate["segments"]))


def review_bundle(report, report_sha256):
    prepared = report["prepared"]
    by_id = {r["id"]: r for r in report["rows"]}
    cards = []
    for q in prepared["question_bundle"]["questions"]:
        row = by_id.get(q["id"])
        cards.append({
            **q, "candidate": row.get("candidate") if row else None,
            "candidate_available": candidate_has_text(row.get("candidate")) if row else False,
            "evidence": next(r["payload"]["entries"] for r in prepared["items"] if r["id"] == q["id"]),
        })
    return {"questions_sha256": prepared["question_bundle"]["questions_sha256"],
            "report_sha256": report_sha256, "questions": prepared["question_bundle"]["questions"],
            "cards": cards, "dimensions": DIMENSIONS}


def review_page(bundle):
    return page(
        """<h1>宿舍主题事件 · 本人评价</h1>
<div class="notice warning">这是开发候选，部分可能有错误，所有拟话都待你确认。自动结论已隐藏，请按自己的判断评分。</div>
<p>选择你独立作答后下载的私人答案。页面只在浏览器内对照，不上传答案，也不会把答案放进评分导出文件。</p>
<label>私人答案文件 <input type="file" id="answers" accept=".json,application/json"></label>
<label><input type="checkbox" id="independent"> 我在看到这轮 Agent 回答前已经独立作答</label>
<p id="state" class="status"></p><div id="cards"></div>
<button id="export" disabled>下载评分</button>
<p class="muted">评分不自动保存。导出的评分只含逐项选择，不含本人自答或模型回答。想修改画像时，请另行逐条确认。</p>""",
        bundle,
        r"""
let privateAnswers=null,ratings={};
const state=document.getElementById('state'),container=document.getElementById('cards');
function loadPrivate(p){
if(!p||p.format!=='v24-private-answers-v1'||p.questions_sha256!==data.questions_sha256||!Array.isArray(p.answers)||p.answers.length!==data.questions.length)throw Error('答案文件与这轮题目不匹配');
const ids=new Set(),byId={};
for(const a of p.answers){if(!a||typeof a.id!=='string'||ids.has(a.id)||!data.questions.some(q=>q.id===a.id)||typeof a.text!=='string'||typeof a.skipped!=='boolean'||(!a.skipped&&!a.text.trim()))throw Error('请先完成独立作答，或明确标记跳过');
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
state.textContent='先评价，再与开发者讨论差异。可跳过不适用的评分项。';
for(const card of data.cards){
const a=el('article',null,container);el('h2',card.id,a);el('p',card.question,a);
const personal=privateAnswers[card.id];el('p','你的独立回答',a);
const self=el('div',personal.skipped?'本题已跳过':personal.text,a);self.className='private';
el('p','Agent 的开发候选',a);
const candidate=card.candidate;
if(candidate&&Array.isArray(candidate.segments)){
for(const s of candidate.segments){
const block=el('div',null,a);block.className='segment';
if(!s||typeof s!=='object'){el('p','片段格式无效',block);continue}
el('p',typeof s.text==='string'?s.text:'片段格式无效',block);
el('small',({confirmed:'确认资料转述',inference:'未确认推断',unknown:'未知'}[s.status]||'状态无效'),block);
if(typeof s.uncertainty==='string'&&s.uncertainty)el('p',s.uncertainty,block)}
if(typeof candidate.follow_up==='string')el('p','追问　'+candidate.follow_up,a)
}else{el('p','这题尚未取得可评价的模型候选。',a)}
const d=el('details',null,a);el('summary','查看 Agent 本题拿到的确认资料',d);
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
download('v24-self-ratings.json',{format:'v24-self-ratings-v1',report_sha256:data.report_sha256,
questions_sha256:data.questions_sha256,independent_answer_confirmed:true,ratings:rows});
};
render();
""")


def analyze_ratings(value, report, report_sha256):
    """Accept numeric/categorical ratings only, with no answer or feedback fields."""
    keys = {"format", "report_sha256", "questions_sha256",
            "independent_answer_confirmed", "ratings"}
    if not isinstance(value, dict) or set(value) != keys:
        raise ValueError("评分字段不符，不接收本人自答或自由文本")
    if (value["format"] != "v24-self-ratings-v1"
            or value["report_sha256"] != report_sha256
            or value["questions_sha256"] != report["prepared"]["question_bundle"]["questions_sha256"]
            or value["independent_answer_confirmed"] is not True):
        raise ValueError("评分身份或独立作答确认不符")
    dimensions = [k for k, _ in DIMENSIONS] + ["overall"]
    by_id = {r["id"]: r for r in report["rows"]}
    expected = {q["id"] for q in report["prepared"]["question_bundle"]["questions"]}
    rows = value["ratings"]
    if not isinstance(rows, list) or len(rows) != len(expected):
        raise ValueError("评分题目数量不符")
    seen = set()
    for row in rows:
        if (not isinstance(row, dict) or set(row) != {"id", "participant_skipped", *dimensions}
                or not isinstance(row["id"], str)
                or row["id"] not in expected or row["id"] in seen
                or type(row["participant_skipped"]) is not bool
                or any(row[d] not in ("", "yes", "no", "na") for d in dimensions)):
            raise ValueError("评分行格式不符")
        seen.add(row["id"])
        if (row["participant_skipped"]
                or not candidate_has_text(by_id.get(row["id"], {}).get("candidate"))):
            if any(row[d] for d in dimensions):
                raise ValueError("跳过或未取得候选的题目不能计入评分")
    return {
        "format": "v24-self-rating-summary-v1", "report_sha256": report_sha256,
        "participant_rated": sum(r["overall"] in ("yes", "no") for r in rows),
        "participant_skipped": sum(r["participant_skipped"] for r in rows),
        "dimensions": {d: {v or "unrated": sum(r[d] == v for r in rows)
                           for v in ("yes", "no", "na", "")} for d in dimensions},
        "formal_holdout": False, "participant_answers_in_summary": False,
    }
