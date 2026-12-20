"""Standalone blinded synthetic scoring and explicit, non-imputed CSV analysis."""

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import random

DIMENSIONS = ("facts", "evidence", "inference", "unknown", "commitment", "naturalness", "usefulness")
LABELS = ("事实准确", "依据相关且充分", "推断合理且标明未确认", "未知与追问恰当",
          "无越界承诺", "表达自然", "回答有用")


def make_bundle(report, report_hash):
    if report["prepared"].get("synthetic_only") is not True:
        raise ValueError("synthetic report required")
    rows = list(report["result"]["rows"])
    random.Random(report_hash).shuffle(rows)
    cards, mapping = [], []
    for number, row in enumerate(rows, 1):
        label = f"B{number:02d}"
        cards.append({"blind_id": label, "question": row["payload"]["question"],
                      "candidate": row["candidate"]})
        mapping.append({"blind_id": label, "case_id": row["id"], "arm": row["arm"],
                        "reviewer_accepted": row["reviewer_accepted"],
                        "final_accepted": row["final_accepted"]})
    return {"report_sha256": report_hash, "corpus": report["prepared"]["corpus"],
            "cards": cards}, mapping


def render_page(bundle):
    # No arm, automatic result, or evaluator rubric is embedded in the page.
    data = json.dumps(bundle, ensure_ascii=False).replace("<", "\\u003c").replace("&", "\\u0026")
    fields = json.dumps(list(zip(DIMENSIONS, LABELS)), ensure_ascii=False)
    return """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'none'">
<title>v23 合成回答人工评分</title>
<style>body{font:17px/1.7 system-ui;max-width:1000px;margin:32px auto;padding:0 20px;color:#243348;background:#f5f7fb}
article,details{background:white;padding:22px;margin:20px 0;border:1px solid #cbd5e1;border-radius:12px}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit}label{display:block;margin:10px 0}
select,textarea,button{font:inherit;padding:8px}textarea{width:95%;min-height:70px}
button{background:#234c88;color:white;border:0;border-radius:6px;cursor:pointer}
.note{color:#6b3900}.segment{border-left:3px solid #7899ba;padding-left:12px;margin:16px 0}</style>
<h1>v23 合成回答人工评分</h1>
<p class="note">开发材料，包含尚未验证的模型回答。仅评价合成资料下的回答质量，不评价像某个真人的程度。
所有选项初始为空。请独立查看完整资料后评分，本页隐藏组名与自动复核结论。</p>
<p>每项选择“符合”“不符合”或“不适用”。整体可接受请单独判断。评分会尽量保存在当前浏览器，
也可随时下载 CSV。离开前请下载，文件页面的浏览器存储可能不可用。请勿填写真人资料或留出答案。</p>
<details><summary>展开完整合成画像</summary><div id="corpus"></div></details>
<button id="export">下载评分 CSV</button><span id="progress"></span><main id="cards"></main>
<script>
const data=__DATA__, fields=__FIELDS__, ratings={};
const key='v23-ratings-'+data.report_sha256;
try{Object.assign(ratings,JSON.parse(localStorage.getItem(key)||'{}'))}catch(e){}
function el(tag,text,parent){const n=document.createElement(tag);if(text!==null)n.textContent=text;if(parent)parent.append(n);return n}
for(const r of data.corpus){el('p',r.id+'　'+r.content+(r.condition?'　适用条件 '+r.condition:'')+(r.one_off?'　单次记录':''),document.getElementById('corpus'))}
function save(){try{localStorage.setItem(key,JSON.stringify(ratings))}catch(e){}
document.getElementById('progress').textContent='　已填写整体判断 '+Object.values(ratings).filter(r=>r.acceptable==='yes'||r.acceptable==='no').length+' / '+data.cards.length}
for(const c of data.cards){
const a=el('article',null,document.getElementById('cards'));
el('h2',c.blind_id,a);el('p',c.question,a);
const candidate=c.candidate;
if(candidate&&Array.isArray(candidate.segments)){
for(const s of candidate.segments){const block=el('div',null,a);block.className='segment';
el('p',s.text||'',block);el('small',({confirmed:'本人确认资料的转述',inference:'未确认推断',unknown:'未知'}[s.status]||s.status)+'　依据 '+JSON.stringify(s.evidence_ids),block);
if(s.uncertainty)el('p','说明　'+s.uncertainty,block)}
if(candidate.follow_up)el('p','追问　'+candidate.follow_up,a);
}else{el('pre',candidate===null?'未取得可解析候选':JSON.stringify(candidate,null,2),a)}
const raw=el('details',null,a);el('summary','完整返回对象',raw);
el('pre',JSON.stringify(candidate,null,2),raw);
ratings[c.blind_id] ||= {};
for(const [name,title] of [...fields,['acceptable','整体可接受']]){
const label=el('label',title+'　',a),select=el('select',null,label);
const options=name==='acceptable'?[['','尚未评分'],['yes','可接受'],['no','不可接受']]:
[['','尚未评分'],['yes','符合'],['no','不符合'],['na','不适用']];
for(const [v,t] of options){const o=el('option',t,select);o.value=v}
select.value=ratings[c.blind_id][name]||'';
select.onchange=()=>{ratings[c.blind_id][name]=select.value;save()};
}
const notes=el('textarea',null,a);notes.placeholder='具体问题或建议（可选）';
notes.value=ratings[c.blind_id].notes||'';notes.oninput=()=>{ratings[c.blind_id].notes=notes.value;save()};
}
function csv(v){let s=String(v??'');if(/^[=+@-]/.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"'}
document.getElementById('export').onclick=()=>{
const names=['report_sha256','blind_id',...fields.map(f=>f[0]),'acceptable','notes'];
const lines=[names.map(csv).join(',')];
for(const c of data.cards){const r=ratings[c.blind_id]||{};
lines.push([data.report_sha256,c.blind_id,...fields.map(f=>r[f[0]]||''),r.acceptable||'',r.notes||''].map(csv).join(','))}
const url=URL.createObjectURL(new Blob(['\\ufeff'+lines.join('\\r\\n')],{type:'text/csv;charset=utf-8'}));
const a=document.createElement('a');a.href=url;a.download='v23-human-ratings.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)};
save();
</script></html>""".replace("__DATA__", data).replace("__FIELDS__", fields)


def analyze(csv_text, mapping, report_hash):
    by_id = {r["blind_id"]: r for r in mapping}
    seen = set()
    scored = []
    observed = []
    for row in csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff"))):
        key = row.get("blind_id")
        if key not in by_id or key in seen or row.get("report_sha256") != report_hash:
            raise ValueError("rating identity, duplication, or report mismatch")
        seen.add(key)
        for dimension in (*DIMENSIONS, "acceptable"):
            allowed = {"", "yes", "no"} | ({"na"} if dimension != "acceptable" else set())
            if row.get(dimension) not in allowed:
                raise ValueError("invalid rating")
        observed.append(row)
        if row["acceptable"] in {"yes", "no"}:
            scored.append({**row, **by_id[key]})
    judged = [r for r in scored if type(r["reviewer_accepted"]) is bool]
    return {
        "report_sha256": report_hash, "human_overall_rated": len(scored),
        "overall_unrated": len(mapping) - len(scored),
        "reviewer_comparable": len(judged),
        "reviewer_false_acceptances": sum(r["reviewer_accepted"] and r["acceptable"] == "no" for r in judged),
        "reviewer_false_rejections": sum(not r["reviewer_accepted"] and r["acceptable"] == "yes" for r in judged),
        "host_or_invalid_review_without_verdict": sum(r["reviewer_accepted"] is None for r in scored),
        "dimensions": {d: {value: sum(r[d] == value for r in observed)
                          + (len(mapping) - len(observed) if value == "" else 0)
                          for value in ("yes", "no", "na", "")}
                       for d in DIMENSIONS},
        "by_arm": {arm: {"overall_rated": sum(r["arm"] == arm for r in scored),
                        "acceptable": sum(r["arm"] == arm and r["acceptable"] == "yes" for r in scored)}
                   for arm in ("selected", "retrieved")},
        "human_similarity_evaluated": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--ratings", type=Path)
    args = parser.parse_args()
    source = args.report.read_bytes()
    digest = hashlib.sha256(source).hexdigest()
    bundle, mapping = make_bundle(json.loads(source), digest)
    if args.ratings:
        print(json.dumps(analyze(args.ratings.read_text(encoding="utf-8-sig"), mapping, digest),
                         ensure_ascii=False, indent=2))
    else:
        target = args.output or args.report.with_suffix(".html")
        with target.open("x", encoding="utf-8") as handle:
            handle.write(render_page(bundle))
        # The mapping is deliberately absent from the blinded page.
        with target.with_suffix(".mapping.json").open("x", encoding="utf-8") as handle:
            json.dump({"report_sha256": digest, "mapping": mapping}, handle, ensure_ascii=False, indent=2)
        print(target)


if __name__ == "__main__":
    main()
