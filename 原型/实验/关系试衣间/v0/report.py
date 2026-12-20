"""Render a self-contained, read-only HTML audit report."""

from __future__ import annotations

from html import escape

from engine import RelationshipRoom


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
RULE_LABELS = {
    "pending": "待双方确认",
    "partially_approved": "待另一方确认",
    "confirmed": "双方已确认",
    "rejected": "已驳回",
}
CLASS_LABELS = {
    "aligned": "公开立场一致",
    "disagreement": "仍有差异",
    "missing_information": "缺少信息",
    "shared_unknown": "双方未知",
    "missing": "尚未作答",
}
CLASS_TONES = {
    "aligned": "good",
    "disagreement": "warn",
    "missing_information": "info",
    "shared_unknown": "neutral",
    "missing": "bad",
}
AUDIT_LABELS = {
    "initial_round": "分别表达",
    "rule_proposed": "提出草案",
    "rule_approve": "本人批准",
    "rule_reject": "本人驳回",
    "rule_edited": "本人修改",
    "reenactment": "按规则重演",
    "session_exited": "退出演练",
}


def _e(value: object) -> str:
    return escape(str(value), quote=True)


def _display_actor(actor: str, names: dict[str, str]) -> str:
    if actor in names:
        return names[actor]
    return {
        "synthetic-coordinator": "合成协调器",
        "orchestrator": "离线编排器",
    }.get(actor, actor)


def _badge(label: str, tone: str = "neutral") -> str:
    return f'<span class="badge {tone}">{_e(label)}</span>'


def _render_event(snapshot: dict[str, object]) -> str:
    event = snapshot["event"]
    assert isinstance(event, dict)
    return f"""
    <section class="band">
      <div class="inner event-grid">
        <div>
          <p class="eyebrow">当前公开事件</p>
          <h2>{_e(event["title"])}</h2>
          <p class="lead">{_e(event["description"])}</p>
        </div>
        <aside class="scope-note" aria-label="可见范围">
          <strong>两条隔离边界</strong>
          <p>每位 Agent 只拿到自己的画像、这份公开事件和已确认规则。首轮不读取对方的回答或私人资料。</p>
        </aside>
      </div>
    </section>"""


def _render_positions(response: dict[str, object], names: dict[str, str]) -> str:
    owner = str(response["owner_id"])
    rows: list[str] = []
    for position in response["positions"]:
        state = str(position["state"])
        tone = {
            "confirmed": "good",
            "inference": "info",
            "unknown": "neutral",
            "confirmed_rule": "rule",
        }[state]
        follow_up = (
            f'<p class="follow-up"><span>追问</span>{_e(position["follow_up"])}</p>'
            if position["follow_up"]
            else ""
        )
        basis = "来自本人画像；具体记录不向另一位 Agent 公开。"
        if state == "unknown":
            basis = "没有可用的已确认信息，保留为未知。"
        elif state == "confirmed_rule":
            refs = "、".join(position["rule_refs"])
            basis = f"本轮只应用已确认规则 {_e(refs)}。"
        rows.append(
            f"""
            <article class="position">
              <div class="position-head">
                <h4>{_e(position["label"])}</h4>
                <div>{_badge(STATE_LABELS[state], tone)}{_badge(STANCE_LABELS[position["stance"]], "plain")}</div>
              </div>
              <p>{_e(position["statement"])}</p>
              <p class="basis">{basis}</p>
              {follow_up}
            </article>"""
        )
    return f"""
      <div class="agent-panel">
        <header><span class="avatar">{_e(names[owner][:1])}</span><div><h3>{_e(names[owner])}</h3><small>独立 Agent 实例</small></div></header>
        <div class="position-list">{"".join(rows)}</div>
      </div>"""


def _render_comparison(
    snapshot: dict[str, object],
    names: dict[str, str],
) -> str:
    trajectory = snapshot["trajectories"][-1]
    first_owner, second_owner = snapshot["participants"]
    first_name = names[first_owner].removesuffix("（合成）")
    second_name = names[second_owner].removesuffix("（合成）")
    rows: list[str] = []
    for item in trajectory["items"]:
        classification = str(item["classification"])
        rows.append(
            f"""
            <article class="difference">
              <div class="difference-head">
                <h3>{_e(item["label"])}</h3>
                {_badge(CLASS_LABELS[classification], CLASS_TONES[classification])}
              </div>
              <div class="views">
                <p><span>{_e(first_name)}</span>{_e(item["first_view"])}</p>
                <p><span>{_e(second_name)}</span>{_e(item["second_view"])}</p>
              </div>
              <p class="prompt">{_e(item["prompt_to_owners"])}</p>
            </article>"""
        )
    return f"""
    <section class="band tinted">
      <div class="inner">
        <div class="section-heading">
          <div><p class="eyebrow">公开差异</p><h2>先整理要沟通的事，不替双方下结论</h2></div>
          <p>比较只读取 Agent 的公开表达，不读取两人的私人画像记录。分歧、未知和暂未作答会进入待沟通清单。</p>
        </div>
        <div class="difference-grid">{"".join(rows)}</div>
      </div>
    </section>"""


def _render_rules(snapshot: dict[str, object], names: dict[str, str]) -> str:
    rules = snapshot["rules"]
    if not rules:
        return ""
    blocks: list[str] = []
    for rule in rules:
        status = str(rule["status"])
        versions = rule["versions"]
        current = versions[-1]
        approvals = rule["approval_history"]
        current_approvals = [
            item for item in approvals if item["version"] == current["version"]
        ]
        approval_rows = "".join(
            f"""<tr><td>{_e(_display_actor(item["actor"], names))}</td>
            <td>v{_e(item["version"])}</td>
            <td>{_e("批准" if item["decision"] == "approve" else "驳回")}</td>
            <td>{_e(item["note"] or "未附备注")}</td></tr>"""
            for item in reversed(approvals)
        )
        older = "".join(
            f"""<li><strong>v{_e(item["version"])} · {_e(item["title"])}</strong>
            <span>{_e(item["text"])}</span><small>修改者：{_e(_display_actor(item["created_by"], names))}</small></li>"""
            for item in reversed(versions[:-1])
        )
        history = (
            f'<details><summary>查看 {len(versions) - 1} 个旧版本</summary><ol class="version-list">{older}</ol></details>'
            if older
            else ""
        )
        approval_text = (
            "；".join(
                f"{_display_actor(item['actor'], names)} {'批准' if item['decision'] == 'approve' else '驳回'}"
                for item in current_approvals
            )
            or "尚无本人批准"
        )
        blocks.append(
            f"""
            <article class="rule-card">
              <div class="rule-top">
                <div><p class="rule-id">{_e(rule["rule_id"])} · v{_e(rule["current_version"])}</p><h3>{_e(current["title"])}</h3></div>
                {_badge(RULE_LABELS[status], "rule" if status == "confirmed" else "plain")}
              </div>
              <blockquote>{_e(current["text"])}</blockquote>
              <p class="rationale">{_e(current["rationale"])}</p>
              <p class="approval-summary">当前版本：{_e(approval_text)}</p>
              {history}
              <details open><summary>批准与修改记录</summary>
                <div class="table-wrap"><table><thead><tr><th>操作人</th><th>版本</th><th>决定</th><th>备注</th></tr></thead>
                <tbody>{approval_rows or '<tr><td colspan="4">尚无记录</td></tr>'}</tbody></table></div>
              </details>
            </article>"""
        )
    return f"""
    <section class="band">
      <div class="inner">
        <div class="section-heading">
          <div><p class="eyebrow">规则草案与真人确认</p><h2>Agent 可以提议，只有本人能批准</h2></div>
          <p>任何修改都会生成新版本并清空旧批准。只有当前版本得到双方本人批准，才会进入下一次重演。</p>
        </div>
        <div class="rule-stack">{"".join(blocks)}</div>
      </div>
    </section>"""


def _render_replay(snapshot: dict[str, object], names: dict[str, str]) -> str:
    rounds = snapshot["trajectories"]
    rendered: list[str] = []
    for trajectory in rounds:
        is_replay = trajectory["kind"] == "reenactment"
        label = "重演" if is_replay else "首轮"
        applied = (
            "、".join(
                f'{item["rule_id"]}@v{item["version"]}' for item in trajectory["applied_rules"]
            )
            or "无规则"
        )
        panels = "".join(
            _render_positions(response, names) for response in trajectory["responses"]
        )
        rendered.append(
            f"""
            <article class="round-block">
              <header class="round-head">
                <div><span class="round-number">{_e(trajectory["round_number"])}</span><div><p class="eyebrow">{_e(label)}</p><h3>{"按确认规则再演练" if is_replay else "先分别说出判断"}</h3></div></div>
                <span class="rule-stamp">应用规则：{_e(applied)}</span>
              </header>
              <div class="agent-grid">{panels}</div>
            </article>"""
        )
    return f"""
    <section class="band tinted">
      <div class="inner">
        <div class="section-heading">
          <div><p class="eyebrow">演练轨迹</p><h2>同样的公开事件，在不同规则下重新回答</h2></div>
          <p>旧轨迹不会被覆盖。重演只说明“按本轮规则会怎样表达”，不会把一次模拟升级成本人的长期事实或现实承诺。</p>
        </div>
        {"".join(rendered)}
      </div>
    </section>"""


def _render_audit(snapshot: dict[str, object], names: dict[str, str]) -> str:
    rows = "".join(
        f"""
        <li>
          <span class="audit-index">{_e(item["sequence"])}</span>
          <div><strong>{_e(AUDIT_LABELS.get(item["event_type"], item["event_type"]))}</strong>
          <p>{_e(item["detail"])}</p><small>{_e(_display_actor(item["actor"], names))} · {_e(item["at"])}</small></div>
        </li>"""
        for item in snapshot["audit"]
    )
    exit_record = snapshot["exit"]
    exit_text = (
        f'本次演练已由 {_e(_display_actor(exit_record["actor"], names))} 退出：{_e(exit_record["reason"])}。历史仍然保留。'
        if exit_record
        else "当前未退出。任意一方都可以随时说明原因并退出；退出后不能继续修改、批准或重演，但历史不会被删除。"
    )
    return f"""
    <section class="band">
      <div class="inner two-column">
        <div>
          <p class="eyebrow">可追溯记录</p><h2>每一步都留下来源与操作者</h2>
          <ol class="audit-list">{rows}</ol>
        </div>
        <aside class="exit-panel">
          <p class="eyebrow">始终可退出</p>
          <h3>关系协议不是锁</h3>
          <p>{exit_text}</p>
        </aside>
      </div>
    </section>"""


def render_report(room: RelationshipRoom) -> str:
    snapshot = room.snapshot()
    names = {owner: room.profiles[owner].display_name for owner in room.participants}
    confirmed = len(room.confirmed_rules())
    first_items = room.trajectories[0].items
    open_first = sum(1 for item in first_items if item.needs_conversation)
    open_latest = sum(1 for item in room.latest_trajectory.items if item.needs_conversation)
    status_text = "已退出，记录保留" if room.exited else "演练进行中"
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>关系试衣间 · 多 Agent 协议演练</title>
  <style>
    :root {{
      --ink: #17241f; --muted: #5d6d66; --line: #d8dfdb; --paper: #f7f8f6;
      --band: #eef3f0; --green: #176b5f; --green-soft: #dcece6; --amber: #a45d14;
      --amber-soft: #f5e8d5; --blue: #245f8a; --blue-soft: #dfeaf2; --coral: #a84337;
      --coral-soft: #f5e1dd; --rule: #3e5b88;
    }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; color: var(--ink); background: var(--paper);
      font: 15px/1.65 "Microsoft YaHei UI", "PingFang SC", system-ui, sans-serif; }}
    h1, h2, h3, h4, p {{ margin-top: 0; }}
    h1 {{ font-size: 34px; line-height: 1.25; letter-spacing: 0; margin-bottom: 12px; }}
    h2 {{ font-size: 27px; line-height: 1.3; letter-spacing: 0; margin-bottom: 12px; }}
    h3 {{ font-size: 19px; line-height: 1.4; letter-spacing: 0; }}
    h4 {{ font-size: 15px; line-height: 1.45; margin-bottom: 6px; }}
    .topbar {{ background: #173b34; color: #f5f8f6; }}
    .topbar .inner {{ padding-top: 14px; padding-bottom: 14px; display: flex; align-items: center; justify-content: space-between; gap: 16px; }}
    .brand {{ font-weight: 700; font-size: 16px; }}
    .top-meta {{ display: flex; flex-wrap: wrap; gap: 8px; justify-content: flex-end; }}
    .top-meta span {{ border: 1px solid #6f998e; border-radius: 999px; padding: 3px 10px; font-size: 12px; }}
    .hero {{ background: #173b34; color: #f5f8f6; padding: 44px 0 38px; }}
    .hero .intro {{ max-width: 760px; color: #d6e4df; font-size: 17px; }}
    .metrics {{ display: grid; grid-template-columns: repeat(4, 1fr); border-top: 1px solid #496c63; margin-top: 30px; }}
    .metric {{ padding: 20px 18px 0 0; }}
    .metric strong {{ display: block; font-size: 28px; color: white; line-height: 1.2; }}
    .metric span {{ color: #b8ccc5; font-size: 13px; }}
    .inner {{ width: min(1120px, calc(100% - 40px)); margin: 0 auto; }}
    .band {{ padding: 54px 0; border-bottom: 1px solid var(--line); }}
    .band.tinted {{ background: var(--band); }}
    .eyebrow {{ margin-bottom: 7px; color: var(--green); font-size: 12px; font-weight: 800; text-transform: uppercase; letter-spacing: .08em; }}
    .lead {{ color: #40534b; font-size: 17px; margin-bottom: 0; }}
    .event-grid {{ display: grid; grid-template-columns: 1.7fr .8fr; gap: 42px; align-items: start; }}
    .scope-note {{ border-left: 4px solid var(--green); padding: 4px 0 4px 18px; color: #44564f; }}
    .scope-note p {{ margin: 6px 0 0; }}
    .section-heading {{ display: flex; justify-content: space-between; gap: 36px; align-items: end; margin-bottom: 30px; }}
    .section-heading > p {{ max-width: 390px; margin-bottom: 2px; color: var(--muted); }}
    .badge {{ display: inline-block; padding: 3px 8px; border-radius: 999px; font-size: 12px; font-weight: 700; white-space: nowrap; }}
    .badge.good {{ background: var(--green-soft); color: #14594f; }}
    .badge.info, .badge.rule {{ background: var(--blue-soft); color: #245475; }}
    .badge.warn {{ background: var(--amber-soft); color: #82490d; }}
    .badge.bad {{ background: var(--coral-soft); color: #8a352b; }}
    .badge.neutral, .badge.plain {{ background: #e6eae8; color: #415049; }}
    .difference-grid {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }}
    .difference {{ background: white; border: 1px solid var(--line); border-radius: 8px; padding: 20px; }}
    .difference-head {{ display: flex; justify-content: space-between; align-items: start; gap: 12px; }}
    .difference-head h3 {{ font-size: 17px; margin-bottom: 12px; }}
    .views {{ border-left: 2px solid #c6d0cb; padding-left: 14px; }}
    .views p {{ margin-bottom: 8px; }}
    .views span {{ display: inline-block; min-width: 28px; color: var(--muted); font-size: 12px; font-weight: 800; }}
    .prompt {{ margin: 14px 0 0; border-top: 1px solid #e3e7e5; padding-top: 12px; color: #415049; font-size: 13px; }}
    .rule-stack {{ display: grid; gap: 18px; }}
    .rule-card {{ border: 1px solid var(--line); border-top: 4px solid var(--rule); border-radius: 8px; background: white; padding: 24px; }}
    .rule-top {{ display: flex; justify-content: space-between; gap: 20px; }}
    .rule-id {{ margin-bottom: 3px; color: var(--muted); font-size: 12px; font-weight: 700; }}
    blockquote {{ margin: 18px 0 10px; background: #f2f5f3; border-left: 4px solid var(--green); padding: 15px 18px; font-size: 16px; }}
    .rationale, .approval-summary {{ color: var(--muted); font-size: 13px; }}
    .approval-summary {{ color: #2f5148; font-weight: 700; }}
    details {{ margin-top: 14px; border-top: 1px solid #e2e7e4; padding-top: 12px; }}
    summary {{ cursor: pointer; color: #2d5449; font-weight: 700; }}
    .version-list {{ margin-bottom: 0; padding-left: 22px; color: var(--muted); }}
    .version-list li {{ margin: 9px 0; }}
    .version-list span, .version-list small {{ display: block; }}
    .table-wrap {{ overflow-x: auto; margin-top: 10px; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13px; text-align: left; }}
    th, td {{ border-bottom: 1px solid #e4e8e6; padding: 8px 10px; vertical-align: top; }}
    th {{ color: var(--muted); font-size: 12px; white-space: nowrap; }}
    .round-block {{ margin-top: 20px; padding: 24px; border: 1px solid var(--line); border-radius: 8px; background: #f9faf8; }}
    .round-head {{ display: flex; justify-content: space-between; align-items: center; gap: 20px; margin-bottom: 18px; }}
    .round-head > div {{ display: flex; gap: 12px; align-items: center; }}
    .round-head h3 {{ margin-bottom: 0; }}
    .round-number {{ display: grid; place-items: center; width: 38px; height: 38px; border-radius: 50%; background: #173b34; color: white; font-weight: 800; }}
    .rule-stamp {{ background: #e7ece9; border-radius: 6px; padding: 7px 10px; color: #43534c; font-size: 12px; }}
    .agent-grid {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }}
    .agent-panel {{ border: 1px solid var(--line); border-radius: 8px; background: white; overflow: hidden; }}
    .agent-panel > header {{ display: flex; align-items: center; gap: 10px; padding: 15px 17px; background: #edf2ef; border-bottom: 1px solid var(--line); }}
    .agent-panel h3 {{ margin: 0; font-size: 16px; }}
    .agent-panel small {{ color: var(--muted); }}
    .avatar {{ display: grid; place-items: center; width: 32px; height: 32px; border-radius: 50%; background: #2f6d61; color: white; font-weight: 800; }}
    .position-list {{ padding: 0 17px; }}
    .position {{ padding: 16px 0; border-bottom: 1px solid #e4e8e6; }}
    .position:last-child {{ border-bottom: 0; }}
    .position-head {{ display: flex; align-items: start; justify-content: space-between; gap: 10px; }}
    .position-head > div {{ display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 5px; }}
    .position p {{ margin-bottom: 8px; }}
    .basis {{ color: var(--muted); font-size: 12px; }}
    .follow-up {{ border-left: 3px solid #9ab6ad; padding-left: 10px; color: #3d544c; font-size: 13px; }}
    .follow-up span {{ display: block; color: var(--green); font-size: 11px; font-weight: 800; }}
    .two-column {{ display: grid; grid-template-columns: 1.5fr .75fr; gap: 42px; align-items: start; }}
    .audit-list {{ list-style: none; padding: 0; margin: 24px 0 0; }}
    .audit-list li {{ display: grid; grid-template-columns: 28px 1fr; gap: 12px; padding: 0 0 20px; }}
    .audit-index {{ display: grid; place-items: center; width: 26px; height: 26px; border-radius: 50%; background: #dce7e2; color: #24584c; font-size: 12px; font-weight: 800; }}
    .audit-list p {{ margin: 2px 0; }}
    .audit-list small {{ color: var(--muted); }}
    .exit-panel {{ position: sticky; top: 20px; border: 1px solid #b8cbc4; border-radius: 8px; background: #edf4f1; padding: 22px; }}
    .exit-panel h3 {{ font-size: 21px; }}
    .exit-panel p:last-child {{ margin-bottom: 0; color: #37544b; }}
    footer {{ padding: 24px 0 34px; color: var(--muted); font-size: 12px; }}
    @media (max-width: 760px) {{
      .inner {{ width: min(100% - 28px, 1120px); }}
      .topbar .inner {{ align-items: flex-start; flex-direction: column; }}
      .top-meta {{ justify-content: flex-start; }}
      h1 {{ font-size: 28px; }} h2 {{ font-size: 23px; }}
      .hero {{ padding-top: 30px; }}
      .metrics {{ grid-template-columns: repeat(2, 1fr); gap: 12px 0; }}
      .event-grid, .two-column, .agent-grid, .difference-grid {{ grid-template-columns: 1fr; }}
      .event-grid, .two-column {{ gap: 24px; }}
      .section-heading {{ display: block; }}
      .section-heading > p {{ margin-top: 8px; }}
      .band {{ padding: 40px 0; }}
      .round-head {{ align-items: flex-start; flex-direction: column; }}
      .rule-top {{ align-items: flex-start; flex-direction: column; gap: 8px; }}
      .exit-panel {{ position: static; }}
    }}
  </style>
</head>
<body>
  <div class="topbar"><div class="inner">
    <div class="brand">关系试衣间 · 隔离原型 v0</div>
    <div class="top-meta"><span>大学宿舍 · 单一合成事件</span><span>离线状态机</span><span>外部模型调用 0</span></div>
  </div></div>
  <header class="hero"><div class="inner">
    <p class="eyebrow">两个私人 Agent，一个共同演练场</p>
    <h1>先表达，再找出差异；真人确认规则后，才重新演练。</h1>
    <p class="intro">这是一份可追溯的编排骨架，不是模型能力成绩。两位参与者、画像、事件、规则和推理均由合成夹具提供。</p>
    <div class="metrics">
      <div class="metric"><strong>2</strong><span>相互隔离的合成 Agent</span></div>
      <div class="metric"><strong>{len(room.trajectories)}</strong><span>保留的演练轮次</span></div>
      <div class="metric"><strong>{confirmed}/{len(room.rules)}</strong><span>双方确认的当前规则</span></div>
      <div class="metric"><strong>{open_first} → {open_latest}</strong><span>首轮 → 当前待沟通主题</span></div>
    </div>
    <p class="eyebrow" style="margin-top:22px;color:#b8ccc5">{_e(status_text)}</p>
  </div></header>
  <main>
    {_render_event(snapshot)}
    {_render_comparison(snapshot, names)}
    {_render_rules(snapshot, names)}
    {_render_replay(snapshot, names)}
    {_render_audit(snapshot, names)}
  </main>
  <footer><div class="inner">v0 验证的是数据隔离、真人确认、版本、重演和退出语义；它不证明个人 Agent 的本人相似度，也不代表多 Agent 协商质量已经通过评测。</div></footer>
</body>
</html>"""
