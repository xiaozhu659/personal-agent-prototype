"""Render a self-contained, read-only audit report for relationship room v1."""

from __future__ import annotations

from html import escape

from engine import RelationshipRoom


RULE_LABELS = {
    "pending": "待双方确认",
    "partially_approved": "待另一方确认",
    "confirmed": "双方已确认",
    "rejected": "已驳回",
}
STATE_LABELS = {
    "confirmed": "本人已确认",
    "inference": "有限推断",
    "unknown": "尚未确认",
    "confirmed_rule": "已确认规则",
}
STANCE_LABELS = {
    "support": "支持",
    "conditional": "有条件",
    "concern": "有顾虑",
    "oppose": "反对",
    "unsure": "不确定",
}
CLASS_LABELS = {
    "aligned": "公开立场一致",
    "disagreement": "仍有差异",
    "missing_information": "缺少信息",
    "shared_unknown": "双方未知",
    "missing": "尚未作答",
}
INITIATIVE_LABELS = {
    "pending": "等待双方本人决定",
    "partially_accepted": "一方愿意参加",
    "accepted": "双方同意演练",
    "declined": "已有人拒绝",
}
CLARIFY_LABELS = {
    "open": "等待本人",
    "answered": "本人已回答",
    "kept_unknown": "明确保留未知",
}
MESSAGE_LABELS = {
    "concern": "表达顾虑",
    "question": "公开追问",
    "proposal": "提出方案",
    "clarification": "披露本人允许的补充",
    "response": "回应对方",
}
RULE_STATUS_LABELS = {
    "pending": "待确认",
    "partially_approved": "待另一方确认",
    "confirmed": "双方已确认",
    "rejected": "已驳回",
}


def _e(value: object) -> str:
    return escape(str(value), quote=True)


def _badge(label: str, tone: str = "neutral") -> str:
    return f'<span class="badge {tone}">{_e(label)}</span>'


def _name(owner: str, room: RelationshipRoom) -> str:
    return room.profiles[owner].display_name


def _actor(actor: str, room: RelationshipRoom) -> str:
    return {
        "orchestrator": "离线编排器",
        "agents": "双方合成 Agent",
        "synthetic-coordinator": "合成协调器",
    }.get(actor, _name(actor, room) if actor in room.profiles else actor)


def _render_overview(snapshot: dict[str, object], room: RelationshipRoom) -> str:
    initiative = snapshot["initiatives"][-1]
    votes = "".join(
        f"<li><strong>{_e(_actor(vote['actor'], room))}</strong>"
        f"{_badge('同意参加' if vote['decision'] == 'accept' else '不参加', 'good' if vote['decision'] == 'accept' else 'danger')}"
        f"<span>{_e(vote['note'] or '未附备注')}</span></li>"
        for vote in initiative["votes"]
    )
    return f"""
    <section class="band emphasis">
      <div class="inner split">
        <div>
          <p class="eyebrow">01 · 主动发起</p>
          <h2>Agent 发现信息缺口，可以提出“先演练一次”</h2>
          <p class="lead">{_e(_actor(initiative["proposer_id"], room))} 提议：{_e(initiative["title"])}</p>
          <p class="reason">{_e(initiative["reason"])}</p>
          <p class="fine">Agent 只能提出演练建议；只有两位真人分别同意，公开事件才会进入模拟。</p>
        </div>
        <aside class="decision-box">
          <div class="box-head"><span>演练提议</span>{_badge(INITIATIVE_LABELS[initiative["status"]], "blue")}</div>
          <h3>{_e(initiative["title"])}</h3>
          <ul class="vote-list">{votes}</ul>
        </aside>
      </div>
    </section>"""


def _render_positions(response: dict[str, object], room: RelationshipRoom) -> str:
    owner = str(response["owner_id"])
    cards: list[str] = []
    for position in response["positions"]:
        state = str(position["state"])
        tone = {
            "confirmed": "good",
            "inference": "blue",
            "unknown": "amber",
            "confirmed_rule": "rule",
        }[state]
        follow = (
            f'<p class="follow"><b>需要本人确认</b>{_e(position["follow_up"])}</p>'
            if position["follow_up"]
            else ""
        )
        cards.append(
            f"""<article class="position">
              <div class="position-top"><h4>{_e(position["label"])}</h4>
              <div>{_badge(STATE_LABELS[state], tone)}{_badge(STANCE_LABELS[position["stance"]], "plain")}</div></div>
              <p>{_e(position["statement"])}</p>{follow}
            </article>"""
        )
    return f"""
        <div class="agent-panel">
          <header><span class="avatar">{_e(_name(owner, room)[:1])}</span>
          <div><h3>{_e(_name(owner, room))}</h3><small>只接收自己的画像与本轮公开信息</small></div></header>
          {"".join(cards)}
        </div>"""


def _render_timeline(snapshot: dict[str, object], room: RelationshipRoom) -> str:
    events = {item["event_id"]: item for item in snapshot["events"]}
    trajectories = snapshot["trajectories"]
    clarifications = snapshot["clarifications"]
    blocks: list[str] = []
    for event_id, event in events.items():
        rounds = [item for item in trajectories if item["event_id"] == event_id]
        gaps = [item for item in clarifications if item["event_id"] == event_id]
        round_html = []
        for trajectory in rounds:
            applied = "、".join(
                f"{item['rule_id']}@v{item['version']}"
                for item in trajectory["applied_rules"]
            ) or "尚无确认规则"
            round_html.append(
                f"""<article class="round">
                  <div class="round-head"><div><span class="round-index">{trajectory["round_number"]}</span>
                  <div><p class="eyebrow">{"按规则重演" if trajectory["kind"] == "reenactment" else "事件首轮"}</p>
                  <h3>{_e(event["title"])}</h3></div></div><code>{_e(applied)}</code></div>
                  <div class="agents">{''.join(_render_positions(item, room) for item in trajectory["responses"])}</div>
                </article>"""
            )
        gap_html = "".join(
            f"""<li><div><strong>{_e(_name(item["owner_id"], room))} · {_e(item["label"])}</strong>
            <p>{_e(item["question"])}</p></div>{_badge(CLARIFY_LABELS[item["status"]], "amber" if item["status"] == "open" else "green")}</li>"""
            for item in gaps
        )
        pause = (
            f'<div class="pause"><h4>需要本人补充时暂停</h4><ul>{gap_html}</ul>'
            '<p class="fine">公开报告只记录“谁已回答、是否允许本轮使用”；本人补充原文和被追问的私人资料不会出现在其他 Agent 的上下文里。</p></div>'
            if gaps
            else ""
        )
        blocks.append(
            f"""<section class="event-block">
              <div class="event-copy"><span class="event-sequence">生活轨迹 · {len(blocks) + 1}</span>
              <h2>{_e(event["title"])}</h2><p>{_e(event["description"])}</p></div>
              {"".join(round_html)}{pause}
            </section>"""
        )
    return f"""
    <section class="band">
      <div class="inner">
        <div class="section-head"><div><p class="eyebrow">02 · 连续事件与生活轨迹</p>
        <h2>不是一道孤题：规则确认后，进入下一件真实会发生的事</h2></div>
        <p>每个新事件重新观察，不把上一轮当作永久人格结论。Agent 只收到公开事件摘要、自己的资料和已确认规则。</p></div>
        {"".join(blocks)}
      </div>
    </section>"""


def _render_negotiation(snapshot: dict[str, object], room: RelationshipRoom) -> str:
    messages = snapshot["messages"]
    rows = "".join(
        f"""<li class="message">
          <div class="message-meta"><strong>{_e(_actor(item["sender_id"], room))}</strong>
          {_badge(MESSAGE_LABELS[item["kind"]], "blue" if item["kind"] in ("proposal", "question") else "plain")}
          <small>第 {item["turn"]} 轮 · {_e(item["topic"])}</small></div>
          <p>{_e(item["text"])}</p>
          {f'<small>回应 {_e(item["reply_to"])}</small>' if item["reply_to"] else ''}
        </li>"""
        for item in messages
    )
    return f"""
    <section class="band tinted">
      <div class="inner">
        <div class="section-head"><div><p class="eyebrow">03 · 公开协商</p>
        <h2>双方 Agent 先交换顾虑、追问和方案</h2></div>
        <p>这些消息是公开表达，不是私人画像同步。Agent 可以提出和回应，但不能代替本人批准规则或作出真实承诺。</p></div>
        <ol class="message-list">{rows or '<li class="empty">尚无公开协商消息</li>'}</ol>
      </div>
    </section>"""


def _render_comparison(snapshot: dict[str, object], room: RelationshipRoom) -> str:
    comparisons = snapshot["comparisons"]
    if not comparisons:
        return ""
    delta = comparisons[0]
    return f"""
    <section class="band">
      <div class="inner compare-grid">
        <div><p class="eyebrow">04 · 比较重演结果</p><h2>规则改变了什么，一眼看见</h2>
        <p>比较只统计公开主题的待沟通数量，不生成“契合度分数”。仍然开放的事项继续保留。</p></div>
        <div class="numbers">
          <div><strong>{delta["open_before"]} → {delta["open_after"]}</strong><span>待沟通主题</span></div>
          <div><strong>{delta["aligned_before"]} → {delta["aligned_after"]}</strong><span>公开一致主题</span></div>
          <div class="wide"><span>新变为一致</span><b>{_e("、".join(delta["newly_aligned_topics"]) or "暂无")}</b></div>
          <div class="wide"><span>仍然开放</span><b>{_e("、".join(delta["remaining_open_topics"]) or "暂无")}</b></div>
        </div>
      </div>
    </section>"""


def _render_rules(snapshot: dict[str, object], room: RelationshipRoom) -> str:
    rules = snapshot["rules"]
    cards: list[str] = []
    for rule in rules:
        status = str(rule["status"])
        current = rule["versions"][-1]
        history = "".join(
            f"<li><b>v{item['version']} · {_e(item['title'])}</b><span>{_e(item['text'])}</span>"
            f"<small>{_e(_actor(item['created_by'], room))}</small></li>"
            for item in reversed(rule["versions"])
        )
        cards.append(
            f"""<article class="rule-card">
              <div class="rule-head"><div><span>{_e(rule["rule_id"])} · v{rule["current_version"]}</span>
              <h3>{_e(current["title"])}</h3></div>{_badge(RULE_STATUS_LABELS[status], "green" if status == "confirmed" else "amber")}</div>
              <blockquote>{_e(current["text"])}</blockquote>
              <p class="fine">{_e(current["rationale"])}</p>
              <details><summary>查看版本与修改记录（{len(rule["approval_history"])} 次本人操作）</summary>
              <ol class="version-list">{history}</ol></details>
            </article>"""
        )
    return f"""
    <section class="band tinted">
      <div class="inner">
        <div class="section-head"><div><p class="eyebrow">05 · 真人确认与版本</p>
        <h2>Agent 拟草案，真人决定是否写入关系协议</h2></div>
        <p>一方批准不生效；任何修改都会生成新版本并让旧批准失效。</p></div>
        <div class="rules">{''.join(cards) or '<p class="empty">尚无规则草案</p>'}</div>
      </div>
    </section>"""


def _render_manual(snapshot: dict[str, object], room: RelationshipRoom) -> str:
    manual = snapshot["manual"]
    confirmed = "".join(
        f"<li><strong>{_e(item['title'])}</strong><span>{_e(item['text'])}</span>"
        f"<small>{_e(item['rule_id'])}@v{item['version']} · 仅用于模拟</small></li>"
        for item in manual["confirmed_rules"]
    )
    open_topics = "".join(
        f"<li><strong>{_e(item['label'])}</strong><span>{_e(item['prompt'])}</span></li>"
        for item in manual["open_topics"]
    )
    handoff = "".join(f"<li>{_e(item)}</li>" for item in manual["reality_handoff"])
    return f"""
    <section class="band">
      <div class="inner manual">
        <div class="manual-title"><p class="eyebrow">06 · 可带走的关系说明</p>
        <h2>关系使用说明书 <small>草案</small></h2>
        <p>由当前双方确认规则与尚未解决的问题组成。它不改写现实关系，也不替任何人发出消息。</p></div>
        <div class="manual-grid">
          <article><h3>已确认的模拟条款</h3><ol>{confirmed or '<li>暂无</li>'}</ol></article>
          <article><h3>还需要真人沟通</h3><ul>{open_topics or '<li>当前无公开待讨论事项</li>'}</ul></article>
          <article><h3>回到现实前</h3><ul>{handoff}</ul><p class="fine">待审画像候选 {manual["pending_profile_candidates"]} 条；即使本人同意进入正式画像流程，本版本也不会自动写入个人 Agent。</p></article>
        </div>
      </div>
    </section>"""


def _render_audit(snapshot: dict[str, object], room: RelationshipRoom) -> str:
    rows = "".join(
        f"""<li><span>{item["sequence"]}</span><div><strong>{_e(item["event_type"])}</strong>
        <p>{_e(item["detail"])}</p><small>{_e(_actor(item["actor"], room))} · {_e(item["at"])}</small></div></li>"""
        for item in snapshot["audit"]
    )
    return f"""
    <section class="band audit-band">
      <div class="inner split">
        <div><p class="eyebrow">07 · 可追溯与退出</p><h2>每一次提议、补充、修改和重演都有记录</h2>
        <ol class="audit">{rows}</ol></div>
        <aside class="exit"><h3>始终保留退出权</h3><p>任意一方都可说明原因退出。退出后停止新的澄清、协商、修改和重演，既有记录不删除。</p></aside>
      </div>
    </section>"""


def render_report(room: RelationshipRoom) -> str:
    snapshot = room.snapshot()
    initiative = snapshot["initiatives"][-1]
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
  <title>关系试衣间 v1 · 多 Agent 生活轨迹演练</title>
  <style>
    :root {{ --ink:#17231f; --muted:#5e6d67; --paper:#f7f7f3; --line:#d9ded9; --navy:#173b4a; --teal:#176b64; --blue:#265f88; --amber:#9a5a17; --red:#9c3f36; --soft:#edf2ef; }}
    *{{box-sizing:border-box}} body{{margin:0;background:var(--paper);color:var(--ink);font:15px/1.68 "Microsoft YaHei UI","PingFang SC",system-ui,sans-serif}}
    h1,h2,h3,h4,p{{margin-top:0}} h1{{font-size:36px;line-height:1.22;margin-bottom:14px;letter-spacing:0}} h2{{font-size:27px;line-height:1.3;margin-bottom:12px;letter-spacing:0}} h3{{font-size:18px;line-height:1.4}} h4{{font-size:15px;margin-bottom:6px}}
    .inner{{width:min(1160px,calc(100% - 40px));margin:auto}} .topbar{{background:var(--navy);color:white}} .topbar .inner{{display:flex;align-items:center;justify-content:space-between;gap:18px;padding:14px 0}} .brand{{font-weight:800}} .meta{{display:flex;flex-wrap:wrap;gap:8px}} .meta span{{border:1px solid #7e9aa3;border-radius:999px;padding:3px 10px;font-size:12px}}
    .hero{{background:var(--navy);color:white;padding:42px 0 38px}} .hero p{{max-width:800px;color:#d6e1e4;font-size:17px}} .eyebrow{{color:var(--teal);font-size:12px;text-transform:uppercase;letter-spacing:.08em;font-weight:800;margin-bottom:7px}} .hero .eyebrow{{color:#9fc9c5}}
    .metrics{{display:grid;grid-template-columns:repeat(4,1fr);gap:18px;border-top:1px solid #4f6c77;margin-top:28px;padding-top:22px}} .metrics strong{{display:block;font-size:29px;line-height:1.2}} .metrics span{{font-size:13px;color:#bdd0d5}}
    .band{{padding:54px 0;border-bottom:1px solid var(--line)}} .band.tinted{{background:#eef3f0}} .band.emphasis{{background:#f1f4f6}} .lead{{font-size:18px;color:#304a43}} .reason{{color:#51625d}} .fine{{color:var(--muted);font-size:13px}}
    .split{{display:grid;grid-template-columns:1.45fr .85fr;gap:48px;align-items:start}} .decision-box{{background:white;border:1px solid #c8d3d4;border-top:4px solid var(--blue);border-radius:8px;padding:22px}} .box-head,.rule-head,.position-top,.round-head{{display:flex;align-items:flex-start;justify-content:space-between;gap:14px}} .box-head{{font-weight:800;color:var(--blue)}}
    .badge{{display:inline-block;padding:3px 8px;border-radius:999px;font-size:12px;font-weight:800;white-space:nowrap}} .badge.green,.badge.good{{background:#dcece6;color:#155d53}} .badge.blue,.badge.rule{{background:#dce9f1;color:#23587a}} .badge.amber{{background:#f5e8d4;color:#81480e}} .badge.danger{{background:#f4ddda;color:#8a352c}} .badge.plain,.badge.neutral{{background:#e5e9e7;color:#45534e}}
    .vote-list{{list-style:none;padding:0;margin:16px 0 0}} .vote-list li{{display:grid;grid-template-columns:1fr auto;gap:2px 10px;padding:11px 0;border-top:1px solid #e1e6e5}} .vote-list span{{grid-column:1/-1;color:var(--muted);font-size:13px}}
    .section-head{{display:flex;justify-content:space-between;align-items:end;gap:40px;margin-bottom:30px}} .section-head>p{{max-width:400px;color:var(--muted);margin-bottom:2px}} .event-block{{background:#fff;border:1px solid var(--line);border-radius:8px;padding:25px;margin-top:20px}} .event-copy{{max-width:850px}} .event-sequence{{color:var(--blue);font-size:12px;font-weight:800;text-transform:uppercase;letter-spacing:.08em}}
    .round{{border-top:1px solid var(--line);margin-top:22px;padding-top:20px}} .round-head{{align-items:center;margin-bottom:15px}} .round-head>div{{display:flex;align-items:center;gap:11px}} .round-head h3{{margin:0}} .round-head .eyebrow{{margin:0}} .round-head code{{background:#e8eeec;color:#3e534c;border-radius:6px;padding:6px 9px;font-size:12px}} .round-index{{display:grid;place-items:center;width:35px;height:35px;border-radius:50%;background:var(--navy);color:white;font-weight:800}}
    .agents{{display:grid;grid-template-columns:1fr 1fr;gap:14px}} .agent-panel{{border:1px solid var(--line);border-radius:8px;overflow:hidden;background:#fafbf9}} .agent-panel>header{{display:flex;gap:10px;align-items:center;background:#eaf0ee;padding:13px 16px;border-bottom:1px solid var(--line)}} .agent-panel h3{{font-size:16px;margin:0}} .agent-panel small{{color:var(--muted)}} .avatar{{display:grid;place-items:center;width:31px;height:31px;border-radius:50%;background:var(--teal);color:white;font-weight:800}}
    .position{{padding:15px 16px;border-bottom:1px solid #e4e8e5}} .position:last-child{{border:0}} .position-top>div{{display:flex;flex-wrap:wrap;gap:5px;justify-content:flex-end}} .position p{{margin-bottom:7px}} .follow{{border-left:3px solid #81a7a0;padding-left:10px;color:#3e554d;font-size:13px}} .follow b{{display:block;color:var(--teal);font-size:11px}}
    .pause{{margin-top:18px;background:#fff7e9;border:1px solid #ead4ae;border-radius:8px;padding:18px}} .pause ul{{list-style:none;padding:0;margin:0}} .pause li{{display:flex;justify-content:space-between;gap:15px;padding:9px 0;border-top:1px solid #eedfc5}} .pause p{{margin:5px 0 0;color:#5f605b}}
    .message-list{{list-style:none;padding:0;margin:0;display:grid;grid-template-columns:1fr 1fr;gap:14px}} .message{{background:white;border:1px solid var(--line);border-radius:8px;padding:18px}} .message-meta{{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:8px}} .message-meta small{{color:var(--muted)}} .message p{{margin-bottom:5px}} .empty{{color:var(--muted);padding:18px}}
    .compare-grid{{display:grid;grid-template-columns:.75fr 1.25fr;gap:46px;align-items:center}} .numbers{{display:grid;grid-template-columns:1fr 1fr;gap:12px}} .numbers>div{{background:white;border:1px solid var(--line);border-radius:8px;padding:17px}} .numbers strong{{display:block;font-size:27px;color:var(--blue)}} .numbers span{{color:var(--muted);font-size:12px}} .numbers .wide{{grid-column:1/-1}} .numbers b{{display:block;font-size:14px;margin-top:3px}}
    .rules{{display:grid;gap:16px}} .rule-card{{background:white;border:1px solid var(--line);border-top:4px solid var(--blue);border-radius:8px;padding:22px}} .rule-head span{{color:var(--muted);font-size:12px;font-weight:800}} .rule-head h3{{margin:2px 0 0}} blockquote{{margin:16px 0 8px;background:#eff4f1;border-left:4px solid var(--teal);padding:15px 18px;font-size:16px}} details{{margin-top:13px;border-top:1px solid #e2e7e4;padding-top:11px}} summary{{cursor:pointer;color:#2e594f;font-weight:800}} .version-list{{padding-left:21px;color:var(--muted)}} .version-list li{{margin:8px 0}} .version-list span,.version-list small{{display:block}}
    .manual{{background:#fff;border:1px solid #bdcac7;border-radius:8px;padding:28px}} .manual-title{{max-width:730px}} .manual-title h2 small{{font-size:13px;vertical-align:middle;color:var(--blue);background:#dce9f1;padding:3px 8px;border-radius:999px}} .manual-grid{{display:grid;grid-template-columns:1.1fr 1fr .9fr;gap:18px;margin-top:22px}} .manual-grid article{{border-top:3px solid var(--teal);background:#f5f7f5;padding:18px}} .manual-grid ol,.manual-grid ul{{padding-left:20px}} .manual-grid li{{margin-bottom:12px}} .manual-grid span,.manual-grid small{{display:block;color:#52615c}} .manual-grid span{{margin-top:3px}}
    .audit-band{{background:#eef2f4}} .audit{{list-style:none;padding:0}} .audit li{{display:grid;grid-template-columns:28px 1fr;gap:11px;margin:14px 0}} .audit li>span{{display:grid;place-items:center;width:26px;height:26px;border-radius:50%;background:#d6e4e8;color:#234f62;font-size:12px;font-weight:800}} .audit p{{margin:2px 0}} .audit small{{color:var(--muted)}} .exit{{background:#fff;border:1px solid #c5d2d5;border-top:4px solid var(--amber);border-radius:8px;padding:22px}} footer{{padding:24px 0 34px;color:var(--muted);font-size:12px}}
    @media(max-width:800px){{.inner{{width:min(100% - 28px,1160px)}} .topbar .inner,.section-head{{align-items:flex-start;flex-direction:column}} h1{{font-size:29px}} h2{{font-size:23px}} .metrics{{grid-template-columns:1fr 1fr}} .split,.compare-grid,.agents,.message-list,.manual-grid{{grid-template-columns:1fr}} .split,.compare-grid{{gap:25px}} .band{{padding:41px 0}} .section-head>p{{margin-top:7px}} .manual-grid{{gap:12px}} .pause li{{display:block}}}}
  </style>
</head>
<body>
  <div class="topbar"><div class="inner"><div class="brand">关系试衣间 · 隔离原型 v1</div>
  <div class="meta"><span>大学宿舍 · 连续合成事件</span><span>主动发起与公开协商</span><span>外部模型调用 0</span></div></div></div>
  <header class="hero"><div class="inner"><p class="eyebrow">私人 Agent 主动提议，在共同生活轨迹中预演</p>
  <h1>先发现该问什么，再协商、确认规则，并带着规则进入下一件事。</h1>
  <p>本报告是纯离线状态机与合成夹具的审计产物。它展示产品流程如何落地，不代表模型协商质量、本人相似度或现实关系已经通过验证。</p>
  <div class="metrics"><div><strong>{len(snapshot["events"])}</strong><span>连续公开事件</span></div><div><strong>{len(snapshot["trajectories"])}</strong><span>保留的演练轮次</span></div><div><strong>{len(room.messages)}</strong><span>双方公开协商消息</span></div><div><strong>{len(room.confirmed_rules())}/{len(room.rules)}</strong><span>双方确认的当前规则</span></div></div></div></header>
  <main>{_render_overview(snapshot, room)}{_render_timeline(snapshot, room)}{_render_negotiation(snapshot, room)}{_render_comparison(snapshot, room)}{_render_rules(snapshot, room)}{_render_manual(snapshot, room)}{_render_audit(snapshot, room)}</main>
  <footer><div class="inner">v1 验证主动发起、连续事件、暂停澄清、公开协商、画像候选边界和协议手册的状态机接线；没有接入真实个人 Agent、实际多人身份认证或外部模型。</div></footer>
</body></html>"""
