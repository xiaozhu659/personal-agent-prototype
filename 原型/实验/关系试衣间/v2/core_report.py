"""Render a self-contained audit report for the v2 personal-core adapter."""

from __future__ import annotations

from html import escape

import core_adapter  # noqa: F401 - initializes the shared v1 module path
from engine import RelationshipRoom


STATE_LABELS = {
    "confirmed": "本人已确认",
    "inference": "有限推断",
    "unknown": "尚未确认",
    "confirmed_rule": "已确认规则",
}
STATUS_LABELS = {
    "pending": "待确认",
    "partially_approved": "待另一方确认",
    "confirmed": "双方已确认",
    "rejected": "已驳回",
}
KIND_LABELS = {
    "initial": "事件首轮",
    "reenactment": "按规则重演",
}


def _e(value: object) -> str:
    return escape(str(value), quote=True)


def adapter_summary(room: RelationshipRoom) -> dict[str, object]:
    keys = (
        "respond_questions",
        "negotiation_questions",
        "rule_applications",
        "local_template_outcomes",
        "external_model_calls",
    )
    per_agent: dict[str, dict[str, int]] = {}
    for owner_id, agent in room.agents.items():
        stats = getattr(agent, "stats", {})
        per_agent[owner_id] = {key: int(stats.get(key, 0)) for key in keys}
    totals = {key: sum(item[key] for item in per_agent.values()) for key in keys}
    return {
        "mode": "existing_local_core_without_model_adapter",
        "synthetic_only": True,
        "separate_in_memory_stores": True,
        "totals": totals,
        "per_agent": per_agent,
    }


def _render_timeline(snapshot: dict[str, object], room: RelationshipRoom) -> str:
    events = {item["event_id"]: item for item in snapshot["events"]}
    blocks: list[str] = []
    for event_id, event in events.items():
        rounds = [
            item for item in snapshot["trajectories"] if item["event_id"] == event_id
        ]
        if not rounds:
            continue
        rendered_rounds: list[str] = []
        for trajectory in rounds:
            responses: list[str] = []
            for response in trajectory["responses"]:
                owner_id = response["owner_id"]
                positions = []
                for position in response["positions"]:
                    follow = (
                        f'<p class="follow"><b>核心追问</b>{_e(position["follow_up"])}</p>'
                        if position["follow_up"]
                        else ""
                    )
                    positions.append(
                        f"""<li><div class="position-head">
                        <strong>{_e(position["label"])}</strong>
                        <span class="state {_e(position["state"])}">
                        {_e(STATE_LABELS[position["state"]])}</span></div>
                        <p>{_e(position["statement"])}</p>{follow}</li>"""
                    )
                responses.append(
                    f"""<article class="agent">
                    <h4>{_e(room.profiles[owner_id].display_name)}</h4>
                    <ul>{''.join(positions)}</ul></article>"""
                )
            rendered_rounds.append(
                f"""<div class="round">
                <div class="round-title"><span>{_e(KIND_LABELS[trajectory["kind"]])}</span>
                <strong>第 {trajectory["round_number"]} 轮</strong></div>
                <div class="agents">{''.join(responses)}</div></div>"""
            )
        blocks.append(
            f"""<article class="event"><p class="eyebrow">连续宿舍事件</p>
            <h3>{_e(event["title"])}</h3><p>{_e(event["description"])}</p>
            {''.join(rendered_rounds)}</article>"""
        )
    return f"""<section class="band"><div class="inner">
      <p class="eyebrow">02 · 个人核心实际输出</p>
      <h2>每轮由各自的内存画像库检索，规则确认后直接复用</h2>
      <p class="section-lead">下表是现有个人核心经过本地检索、模板和校验后的原文。它不是新训练的模型，也不是本人相似度评分。</p>
      {''.join(blocks)}
    </div></section>"""


def _render_negotiation(snapshot: dict[str, object], room: RelationshipRoom) -> str:
    messages = snapshot["messages"]
    rows = "".join(
        f"""<li><div><strong>{_e(room.profiles[item["sender_id"]].display_name)}</strong>
        <span>{_e(item["kind"])} · {_e(item["topic"])}</span></div>
        <p>{_e(item["text"])}</p></li>"""
        for item in messages
    )
    return f"""<section class="band tinted"><div class="inner">
      <p class="eyebrow">03 · 公开协商</p>
      <h2>只有本人允许本轮使用的补充才会进入公开消息</h2>
      <p class="section-lead">协商由个人核心回答公开问题，再由 v1 状态机按顺序发布；另一位 Agent 看不到未获许可的私人补充。</p>
      <ol class="messages">{rows}</ol>
    </div></section>"""


def _render_rules(snapshot: dict[str, object]) -> str:
    rows: list[str] = []
    for rule in snapshot["rules"]:
        current = rule["versions"][-1]
        rows.append(
            f"""<li><div><strong>{_e(current["title"])}</strong>
            <span>{_e(rule["rule_id"])}@v{rule["current_version"]} ·
            {_e(STATUS_LABELS[rule["status"]])}</span></div>
            <p>{_e(current["text"])}</p></li>"""
        )
    manual = snapshot["manual"]
    return f"""<section class="band"><div class="inner">
      <p class="eyebrow">04 · 真人确认与重演</p>
      <h2>Agent 只拟合并表达，规则仍由两位真人确认</h2>
      <p class="section-lead">修改先生成新版本并使旧批准失效。重演遇到已确认主题时直接引用规则版本，不再调用个人核心检索。</p>
      <ol class="rules">{''.join(rows)}</ol>
      <div class="manual"><strong>关系使用说明书</strong>
      <span>已确认模拟条款 {len(manual["confirmed_rules"])} 条；仍待本人处理
      {manual["pending_clarifications"]} 条；待审画像候选
      {manual["pending_profile_candidates"]} 条。</span>
      <p>所有条款均仅用于模拟，不会自动进入现实承诺或自动写回个人画像。</p></div>
    </div></section>"""


def render_report(room: RelationshipRoom) -> str:
    snapshot = room.snapshot()
    summary = adapter_summary(room)
    totals = summary["totals"]
    store_rows = "".join(
        f"""<tr><td data-label="参与者">{_e(room.profiles[owner_id].display_name)}</td>
        <td data-label="编号"><code>{_e(owner_id)}</code></td>
        <td data-label="存储">独立内存库</td>
        <td data-label="公开回答">{_e(agent.stats["respond_questions"])}</td>
        <td data-label="协商问题">{_e(agent.stats["negotiation_questions"])}</td>
        <td data-label="规则应用">{_e(agent.stats["rule_applications"])}</td></tr>"""
        for owner_id, agent in room.agents.items()
    )
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>关系试衣间 v2 · 个人核心适配</title>
<style>
*{{box-sizing:border-box}} body{{margin:0;background:#f3f5f2;color:#17231f;font:15px/1.68 "Microsoft YaHei UI","PingFang SC",system-ui,sans-serif;overflow-wrap:anywhere}}
h1,h2,h3,h4,p{{margin-top:0}} h1{{font-size:36px;line-height:1.25;max-width:980px}} h2{{font-size:27px;line-height:1.35}} h3{{font-size:20px}}
.inner{{width:min(1120px,calc(100% - 40px));margin:auto}} .top{{background:#173b4a;color:white}} .top .inner{{display:flex;justify-content:space-between;gap:16px;padding:14px 0;flex-wrap:wrap}}
.brand{{font-weight:800}} .meta{{display:flex;gap:8px;flex-wrap:wrap}} .meta span{{border:1px solid #78939d;border-radius:999px;padding:3px 10px;font-size:12px}}
.hero{{background:#173b4a;color:white;padding:46px 0 40px}} .hero p{{max-width:820px;color:#d4e0e3;font-size:17px}} .eyebrow{{color:#176b64;font-size:12px;font-weight:800;text-transform:uppercase;letter-spacing:.08em}}
.hero .eyebrow{{color:#9fd0ca}} .metrics{{display:grid;grid-template-columns:repeat(4,1fr);gap:18px;margin-top:28px;padding-top:22px;border-top:1px solid #506d78}}
.metrics strong{{display:block;font-size:29px;line-height:1.2}} .metrics span{{color:#bed0d5;font-size:13px}}
.band{{padding:52px 0;border-bottom:1px solid #d8dfda}} .band.tinted{{background:#e9f0ed}} .section-lead{{max-width:780px;color:#52615c}}
.wiring{{display:grid;grid-template-columns:repeat(4,1fr);gap:18px;margin:24px 0}} .step{{border-top:3px solid #176b64;padding-top:14px}} .step b{{display:block;color:#176b64}}
.fact-grid{{display:grid;grid-template-columns:1.2fr .8fr;gap:34px;align-items:start}} table{{width:100%;border-collapse:collapse;background:white}} th,td{{padding:11px 10px;border-bottom:1px solid #dce3df;text-align:left;vertical-align:top;overflow-wrap:anywhere}}
th{{font-size:12px;color:#52615c;background:#e8eeeb}} code{{font-size:12px}}
.boundary{{background:white;border-left:4px solid #9a5a17;padding:18px}} .boundary ul,.event ul,.messages,.rules{{padding-left:20px}} .bandnote{{color:#5e6d67;font-size:13px}}
.event{{background:white;border:1px solid #d8dfda;border-radius:8px;padding:24px;margin-top:18px}} .event>p:not(.eyebrow){{max-width:860px;color:#4c5c57}} .round{{border-top:1px solid #dce3df;margin-top:20px;padding-top:18px}}
.round-title{{display:flex;justify-content:space-between;gap:10px;color:#52615c}} .agents{{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-top:12px}} .agent{{border:1px solid #dce3df;border-radius:8px;padding:16px;background:#f8faf8}}
.agent h4{{margin-bottom:8px}} .agent ul{{list-style:none;padding:0;margin:0}} .agent li{{padding:11px 0;border-top:1px solid #e2e8e4}} .position-head{{display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap}}
.state{{font-size:12px;font-weight:800;border-radius:999px;padding:2px 8px;background:#e5e9e7}} .state.confirmed{{background:#dcece6;color:#155d53}} .state.inference{{background:#dce9f1;color:#23587a}} .state.unknown{{background:#f5e8d4;color:#81480e}} .state.confirmed_rule{{background:#e3e0f2;color:#4b3e79}}
.follow{{border-left:3px solid #81a7a0;padding-left:10px;color:#3e554d;font-size:13px;overflow-wrap:anywhere}} .follow b{{display:block;color:#176b64;font-size:11px}}
.messages,.rules{{list-style:none;padding:0;display:grid;gap:12px}} .messages li,.rules li{{background:white;border:1px solid #d8dfda;border-radius:8px;padding:16px}} .messages span,.rules span{{color:#5e6d67;font-size:12px;margin-left:8px}} .messages p,.rules p{{margin:7px 0 0;overflow-wrap:anywhere}}
.manual{{margin-top:22px;padding:20px;border:1px solid #c5d2d5;border-top:4px solid #176b64;background:#f9fbfa}} .manual strong,.manual span{{display:block}} .manual span{{color:#52615c;margin:5px 0 10px}}
footer{{padding:24px 0 34px;color:#5e6d67;font-size:12px}}
@media(max-width:800px){{.inner{{width:calc(100% - 28px)}} h1{{font-size:29px}} h2{{font-size:23px}} .metrics{{grid-template-columns:1fr 1fr}} .wiring,.fact-grid,.agents{{grid-template-columns:1fr}} .band{{padding:40px 0}} table,tbody,tr,td{{display:block;width:100%}} thead{{display:none}} tr{{background:white;border:1px solid #d8dfda;border-radius:8px;margin-bottom:10px;padding:8px 12px}} td{{display:grid;grid-template-columns:92px minmax(0,1fr);gap:8px;border:0;padding:6px 0}} td::before{{content:attr(data-label);color:#52615c;font-size:12px;font-weight:700}}}}
</style></head><body>
<div class="top"><div class="inner"><div class="brand">关系试衣间 · 隔离原型 v2</div>
<div class="meta"><span>现有个人核心</span><span>独立内存合成画像</span><span>外部模型调用 0</span></div></div></div>
<header class="hero"><div class="inner"><p class="eyebrow">从合成端口推进到受控个人核心适配</p>
<h1>个人 Agent 核心已经接入多 Agent 的提议、澄清、协商与重演状态机。</h1>
<p>本报告由两个独立的内存合成画像库和现有本地检索／模板路径生成。它证明接线与上下文隔离，不证明本人相似度、自然协商质量或真实模型行为。</p>
<div class="metrics"><div><strong>2</strong><span>独立内存画像库</span></div>
<div><strong>{totals["respond_questions"]}</strong><span>核心公开问题回答</span></div>
<div><strong>{totals["rule_applications"]}</strong><span>规则直接应用次数</span></div>
<div><strong>{totals["external_model_calls"]}</strong><span>外部模型调用</span></div></div></div></header>
<main><section class="band"><div class="inner">
<p class="eyebrow">01 · 接线与证据</p><h2>沿用原有个人核心，不复制一套画像回答器</h2>
<div class="wiring"><div class="step"><b>独立画像</b><span>每位 Agent 只绑定自己的合成 Storage。</span></div>
<div class="step"><b>本地回答</b><span>调用现有 answer_question，不传模型适配器。</span></div>
<div class="step"><b>状态转换</b><span>把用户确认、模型推断和未知映射到公开立场。</span></div>
<div class="step"><b>多 Agent 编排</b><span>继续使用 v1 的真人授权、规则版本与退出机制。</span></div></div>
<div class="fact-grid"><div><table><thead><tr><th>合成参与者</th><th>参与者编号</th><th>存储</th>
<th>公开回答</th><th>协商问题</th><th>规则应用</th></tr></thead><tbody>{store_rows}</tbody></table>
<p class="bandnote">“规则应用”表示个人核心没有再次收到该主题的问题，而是由状态机直接写入当前确认规则及版本。</p></div>
<aside class="boundary"><h3>本轮明确没有做</h3><ul><li>没有读取真实画像、私人答案或保存的 Key。</li>
<li>没有调用模型或访问网络。</li><li>没有改变生产入口或个人核心代码。</li>
<li>没有把 Agent 协商写成现实承诺。</li></ul></aside></div></div></section>
{_render_timeline(snapshot, room)}{_render_negotiation(snapshot, room)}{_render_rules(snapshot)}
<section class="band tinted"><div class="inner"><p class="eyebrow">05 · 能力边界</p><h2>这次证明了什么，也明确没证明什么</h2>
<div class="fact-grid"><div><h3>已证明</h3><p>现有个人核心可以在受控端口下输出已确认、有限推断和未知；未知可触发暂停与追问；两个 Agent 使用不同内存库；公开协商只带本人明确允许的补充；确认规则能绕过重复检索并进入重演。</p></div>
<div class="boundary"><h3>仍未证明</h3><p>场景探针和规则草案仍由合成夹具编写；个人核心的回答是本地模板形态；没有模型自主规划话题或生成协商策略，也没有真人质量评分。</p></div></div></div></section>
</main><footer><div class="inner">v2 是个人核心到多 Agent 编排的离线接线验收，不是完整产品框架、正式留出评测或阶段 D 入口。</div></footer>
</body></html>"""
