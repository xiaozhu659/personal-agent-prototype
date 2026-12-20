let savedMode = "experience";
try {
  savedMode = sessionStorage.getItem("relationship-fitting-room-v3-mode") || "experience";
} catch {
  savedMode = "experience";
}

const state = {
  actor: new URLSearchParams(location.search).get("actor") || "synthetic-lin",
  view: null,
  tab: "timeline",
  mode: savedMode === "owner" ? "owner" : "experience",
  roundKey: "",
  busy: false,
  serialized: "",
};

const stages = [
  ["同意演练", ["initiative", "declined"]],
  ["首轮表达", ["ready_first"]],
  ["补齐缺口", ["clarify"]],
  ["公开协商", ["ready_negotiation", "ready_rules"]],
  ["确认规则", ["rule_review"]],
  ["规则重演", ["ready_reenact"]],
  ["次日事件", ["ready_second", "clarify_second"]],
  ["关系说明", ["manual"]],
];

const experienceTabs = [
  ["timeline", "过程"],
  ["messages", "协商要点", "messages"],
  ["rules", "规则确认", "rules"],
  ["manual", "结果"],
];
const ownerTabs = [
  ["timeline", "事件与回答"],
  ["messages", "公开协商", "messages"],
  ["rules", "规则确认", "rules"],
  ["manual", "关系说明书"],
  ["audit", "操作记录"],
];

const stateLabels = {
  confirmed: "本人已确认",
  inference: "有限推断",
  unknown: "尚未确认",
  confirmed_rule: "已确认规则",
};
const ruleLabels = {
  pending: "待双方确认",
  partially_approved: "待另一方确认",
  confirmed: "双方已确认",
  rejected: "已驳回",
};
const messageLabels = {
  concern: "顾虑",
  question: "追问",
  proposal: "方案",
  clarification: "授权补充",
  response: "回应",
};

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

function esc(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function actorName(view, ownerId = view.actor) {
  return view.roles.find((role) => role.id === ownerId)?.name || ownerId;
}

function formatTime(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

function currentStep(stageId) {
  if (stageId === "exited") return 7;
  return stages.findIndex(([, ids]) => ids.includes(stageId));
}

function shorten(value, limit = 64) {
  const text = String(value ?? "").replace(/\s+/g, " ").trim();
  return text.length > limit ? `${text.slice(0, Math.max(1, limit - 1)).trim()}…` : text;
}

function conciseStatement(value) {
  let text = String(value ?? "").replace(/\s+/g, " ").trim();
  text = text.replace(/^按双方真人确认的第\s*\d+\s*版规则，本轮模拟会这样处理：/, "");
  text = text.replace(/^我本人的补充已明确允许用于本轮模拟：/, "");
  const scopeStart = text.indexOf("（适用范围：");
  if (scopeStart >= 0) {
    const scopeEnd = text.indexOf("）：", scopeStart);
    if (scopeEnd >= 0) text = text.slice(scopeEnd + 2);
  } else {
    const colon = text.indexOf("：");
    if (colon > 0 && colon <= 96 && /^(已确认|有限推断|尚未确认|本人已确认|本人记录)/.test(text)) {
      text = text.slice(colon + 1);
    }
  }
  const stop = text.search(/[。；\n]/);
  if (stop > 0) text = text.slice(0, stop);
  return text.trim();
}

function roundKeyOf(trajectory) {
  return `${trajectory.event_id}:${trajectory.kind}:${trajectory.round_number}`;
}

function eventFor(view, eventId) {
  return view.events.find((item) => item.event_id === eventId);
}

function roundTitle(view, trajectory) {
  const event = eventFor(view, trajectory.event_id);
  const kind = trajectory.kind === "reenactment" ? "按规则重演" : "事件首轮";
  return `${event?.title || trajectory.event_id} · ${kind}`;
}

function preferredRound(view) {
  return [...view.trajectories].reverse().find((item) => item.kind === "reenactment") || view.trajectories.at(-1);
}

let toastTimer;
function toast(message, error = false) {
  const node = $("#toast");
  node.textContent = message;
  node.classList.toggle("error", error);
  node.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => node.classList.remove("show"), 2800);
}

async function api(url, options) {
  const response = await fetch(url, options);
  let payload;
  try {
    payload = await response.json();
  } catch {
    throw new Error("服务器返回了无法读取的响应");
  }
  if (!response.ok || !payload.ok) {
    throw new Error(payload.error?.message || "操作失败");
  }
  return payload;
}

async function loadView(showError = true) {
  try {
    const payload = await api(`/api/state?actor=${encodeURIComponent(state.actor)}`);
    applyView(payload.view);
  } catch (error) {
    if (showError) toast(error.message, true);
  }
}

async function act(action, payload = {}) {
  if (state.busy) return false;
  state.busy = true;
  setBusy(true);
  try {
    const result = await api("/api/action", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ actor: state.actor, action, payload }),
    });
    applyView(result.view);
    toast("操作已保存");
    return true;
  } catch (error) {
    toast(error.message, true);
    return false;
  } finally {
    state.busy = false;
    setBusy(false);
  }
}

function setBusy(busy) {
  document.body.classList.toggle("busy", busy);
}

function applyView(view) {
  state.view = view;
  state.serialized = JSON.stringify(view);
  const url = new URL(location.href);
  url.searchParams.set("actor", view.actor);
  history.replaceState(null, "", url);
  render();
}

function render() {
  const view = state.view;
  if (!view) return;
  const ownerMode = state.mode === "owner";
  document.title = `${actorName(view)} · 关系试衣间 v3`;
  document.body.classList.toggle("mode-owner", ownerMode);
  document.body.classList.toggle("mode-experience", !ownerMode);
  $$(".mode-button").forEach((button) => {
    const active = button.dataset.mode === state.mode;
    button.classList.toggle("active", active);
    button.setAttribute("aria-selected", String(active));
  });
  $("#mode-note").textContent = ownerMode
    ? "负责人视图：保留原始判断、本人依据编号、完整公开消息、规则版本和操作记录。"
    : "突出过程、当前决定和结果；完整依据与操作记录在负责人详情中查看。";
  $("#actor-name").textContent = actorName(view);
  $("#room-status").textContent = view.status === "exited" ? "已退出" : "进行中";
  $("#room-status").classList.toggle("exited", view.status === "exited");
  $("#stage-kicker").textContent = `第 ${Math.max(1, currentStep(view.stage.id) + 1)} 阶段`;
  $("#stage-title").textContent = view.stage.label;
  $("#stage-description").textContent = view.stage.description;
  $("#metric-core").textContent = ownerMode
    ? view.core.respond_questions + view.core.negotiation_questions
    : view.trajectories.length;
  $("#metric-core-label").textContent = ownerMode ? "核心调用" : "演练轮次";
  $("#metric-rules").textContent = `${view.counts.confirmed_rules}/${view.counts.rules_total}`;
  $("#metric-tasks").textContent = view.counts.my_open_clarifications;
  $("#exit-button").disabled = view.status === "exited" || view.stage.id === "declined";
  if (!ownerMode && state.tab === "audit") state.tab = "timeline";
  renderRoles();
  renderSteps();
  renderActionPanel();
  renderTabs();
  renderTabContent();
}

function renderRoles() {
  const view = state.view;
  $("#role-switch").innerHTML = view.roles
    .map(
      (role) =>
        `<button class="role-button ${role.id === view.actor ? "active" : ""}" type="button" role="tab" aria-selected="${role.id === view.actor}" data-role="${esc(role.id)}">${esc(role.name)}</button>`,
    )
    .join("");
}

function renderSteps() {
  const active = currentStep(state.view.stage.id);
  $("#steps").innerHTML = stages
    .map(
      ([label], index) =>
        `<div class="step ${index < active ? "done" : ""} ${index === active ? "active" : ""}"><span class="step-index">${index < active ? "✓" : index + 1}</span><span>${esc(label)}</span></div>`,
    )
    .join("");
}

function waiting(text) {
  return `<div class="waiting"><span class="waiting-dot"></span><span>${esc(text)}</span></div>`;
}

function renderTask(task) {
  return `
    <article class="task-item" data-request-id="${esc(task.request_id)}">
      <h4>${esc(task.label)}</h4>
      <p class="task-question">${esc(task.question)}</p>
      <textarea class="task-answer" maxlength="1000" placeholder="输入只代表本人的本次补充"></textarea>
      <div class="check-row">
        <label class="check-label"><input class="task-use" type="checkbox"><span>允许自己的 Agent 在本轮模拟中公开使用这段补充</span></label>
        <label class="check-label"><input class="task-candidate" type="checkbox"><span>同时形成一条待审画像候选</span></label>
      </div>
      <input class="task-note" type="text" maxlength="500" placeholder="如果保留未知，可填写一句原因（可选）">
      <div class="button-row">
        <button class="button primary" type="button" data-task-answer>提交回答</button>
        <button class="button" type="button" data-task-keep>保留未知</button>
      </div>
    </article>`;
}

function renderCandidates(view) {
  const pending = view.my_candidates.filter((item) => item.status === "pending");
  if (!pending.length) return "";
  return pending
    .map(
      (item) => `
      <div class="candidate-item" data-candidate-id="${esc(item.candidate_id)}">
        <div><strong>待审画像候选</strong><p>${esc(item.text)}</p></div>
        <div class="button-row">
          <button class="button primary" type="button" data-candidate="approve">批准进入画像流程</button>
          <button class="button" type="button" data-candidate="reject">驳回</button>
        </div>
      </div>`,
    )
    .join("");
}

function renderActionPanel() {
  const view = state.view;
  const panel = $("#action-panel");
  let body = "";
  let tone = "";
  const event1 = view.events[0];
  const event2 = view.events[1];

  if (view.status === "exited") {
    tone = "exited";
    body = `
      <div class="action-head"><div class="action-copy"><h3>本次演练已停止</h3>
      <p>${esc(view.exit?.reason || "")}</p></div></div>
      <div class="button-row"><button class="button primary" type="button" data-action="reset">重新开始一次合成演练</button></div>`;
  } else {
    switch (view.stage.id) {
      case "initiative": {
        const votes = view.initiative.votes.filter((vote) => vote.actor === view.actor);
        const latest = votes.at(-1);
        if (latest?.decision === "accept") {
          body = `<h3>${esc(actorName(view))} 已同意参加</h3>${waiting("等待另一位本人切换角色并作出决定。")}`;
        } else {
          body = `
            <div class="action-head"><div class="action-copy"><h3>是否参加这次合成演练？</h3>
            <p>${esc(view.initiative.reason)}</p></div></div>
            <textarea id="initiative-note" maxlength="500" placeholder="给这次决定留一句备注（可选）"></textarea>
            <div class="button-row action-row">
              <button class="button primary" type="button" data-initiative="accept">同意参加</button>
              <button class="button" type="button" data-initiative="decline">本次不参加</button>
            </div>`;
        }
        break;
      }
      case "declined":
        body = `<h3>至少一位本人没有同意</h3><p>本次不会进入公开事件。保留的决定可供查看。</p>
          <div class="button-row"><button class="button primary" type="button" data-action="reset">重新开始</button></div>`;
        break;
      case "ready_first":
        body = `<h3>两位本人都已同意</h3><p>现在运行第一段合成宿舍事件，让两个个人核心分别表达。</p>
          <div class="button-row"><button class="button primary" type="button" data-run-event="${esc(event1.event_id)}">开始第一段事件</button></div>`;
        break;
      case "ready_negotiation":
        body = `<h3>当前没有待本人处理的缺口</h3><p>两位 Agent 将按顺序公开顾虑、追问、回应和本人允许披露的补充。</p>
          <div class="button-row"><button class="button primary" type="button" data-negotiate="${esc(event1.event_id)}">进入公开协商</button></div>`;
        break;
      case "ready_rules":
        body = `<h3>公开协商已完成</h3><p>合成协调器将依据公开差异拟写两条待审规则；规则不会自动生效。</p>
          <div class="button-row"><button class="button primary" type="button" data-action="propose_rules">生成规则草案</button></div>`;
        break;
      case "rule_review":
        body = `<h3>规则等待双方本人分别处理</h3><p>当前 ${view.counts.confirmed_rules}/${view.counts.rules_total} 条规则已确认。请进入规则页批准、驳回或修改。</p>
          <div class="button-row"><button class="button primary" type="button" data-jump-tab="rules">查看并处理规则</button></div>`;
        break;
      case "ready_reenact":
        body = `<h3>确认规则可以进入重演</h3><p>系统会直接复用当前规则版本，不重复检索已规则化主题。</p>
          <div class="button-row"><button class="button primary" type="button" data-reenact="${esc(event1.event_id)}">按确认规则重演</button></div>`;
        break;
      case "ready_second":
        body = `<h3>进入访客离开后的次日事件</h3><p>已确认规则继续有效，新的公共桌面收尾问题会再次触发本人判断。</p>
          <div class="button-row"><button class="button primary" type="button" data-run-event="${esc(event2.event_id)}">进入次日事件</button></div>`;
        break;
      case "clarify":
      case "clarify_second": {
        const tasks = view.my_clarifications.filter(
          (item) => item.status === "open" && item.event_id === (view.stage.id === "clarify" ? event1.event_id : event2.event_id),
        );
        if (tasks.length) {
          body = `
            <div class="action-head"><div class="action-copy"><h3>${esc(actorName(view))}，这里需要你本人决定</h3>
            <p>回答默认只在本机保留；只有勾选明确授权后，自己的 Agent 才能在本轮模拟中公开使用。</p></div></div>
            <div class="task-list">${tasks.map(renderTask).join("")}</div>`;
        } else if (view.counts.open_clarifications_total > 0) {
          body = `<h3>没有属于你的待办</h3>${waiting(`等待 ${view.roles.filter((role) => role.id !== view.actor).map((role) => role.name).join("、")} 处理属于自己的追问。`)}`;
        } else {
          body = `<h3>当前缺口已经处理完毕</h3>${waiting("状态正在进入下一步，请稍候刷新。")}`;
        }
        break;
      }
      case "manual":
        body = `<h3>本次合成演练的主流程已完成</h3><p>可以查看双方确认的模拟条款、仍待现实沟通的事项以及关系使用说明书草案。</p>
          <div class="button-row"><button class="button primary" type="button" data-jump-tab="manual">打开关系说明书</button></div>`;
        break;
      default:
        body = waiting("正在读取会话状态。");
    }
  }

  const candidates = renderCandidates(view);
  panel.className = `action-panel ${tone}`;
  panel.innerHTML = body + candidates;
}

function renderTabs() {
  const definitions = state.mode === "owner" ? ownerTabs : experienceTabs;
  $("#content-tabs").innerHTML = definitions
    .map(([id, label, countKey]) => {
      const count = countKey ? `<span>${state.view[countKey].length}</span>` : "";
      const active = id === state.tab ? " active" : "";
      return `<button class="tab${active}" type="button" role="tab" aria-selected="${active ? "true" : "false"}" data-tab="${esc(id)}">${esc(label)}${count}</button>`;
    })
    .join("");
}

function renderTabContent() {
  const container = $("#tab-content");
  const renderers = state.mode === "owner"
    ? {
        timeline: renderTimeline,
        messages: renderMessages,
        rules: renderRules,
        manual: renderManual,
        audit: renderAudit,
      }
    : {
        timeline: renderExperienceTimeline,
        messages: renderExperienceMessages,
        rules: renderExperienceRules,
        manual: renderExperienceManual,
      };
  const renderer = renderers[state.tab] || renderers.timeline;
  const ownerBanner = state.mode === "owner"
    ? '<div class="owner-banner"><strong>负责人审阅视图</strong><span>原始判断与依据编号、完整公开消息、规则版本、操作记录全部展开；不要把它当作普通用户的默认阅读页面。</span></div>'
    : "";
  container.innerHTML = ownerBanner + renderer(state.view);
}

function renderTimeline(view) {
  if (!view.trajectories.length) {
    return `<div class="empty-state">还没有运行公开事件。完成双方参加同意后，从上方开始第一段事件。</div>`;
  }
  return view.events
    .map((event) => {
      const rounds = view.trajectories.filter((item) => item.event_id === event.event_id);
      if (!rounds.length) return "";
      return `
        <article class="event-block">
          <div class="event-heading"><div><p class="eyebrow">连续宿舍事件</p><h3>${esc(event.title)}</h3><p>${esc(event.description)}</p></div></div>
          ${rounds.map(renderRound.bind(null, view)).join("")}
        </article>`;
    })
    .join("");
}

function renderRound(view, trajectory) {
  const rules = trajectory.applied_rules.map((rule) => `${rule.rule_id}@v${rule.version}`).join("、");
  return `
    <section class="round">
      <div class="round-head"><div><strong>第 ${trajectory.round_number} 轮 · ${trajectory.kind === "reenactment" ? "按规则重演" : "事件首轮"}</strong><p>${esc(formatTime(trajectory.created_at))}</p></div>
      <span class="applied-rules">${rules ? `应用：${esc(rules)}` : "尚无确认规则"}</span></div>
      <div class="agent-grid">
        ${trajectory.responses.map(renderResponse.bind(null, view)).join("")}
      </div>
    </section>`;
}

function renderResponse(view, response) {
  return `
    <section class="agent-column">
      <h4>${esc(actorName(view, response.owner_id))}</h4>
      ${response.positions.map((position) => `
        <article class="position">
          <div class="position-head"><strong>${esc(position.label)}</strong><span class="badge ${esc(position.state)}">${esc(stateLabels[position.state] || position.state)}</span></div>
          <p>${esc(position.statement)}</p>
          ${position.evidence_refs.length ? `<small>本人依据：${esc(position.evidence_refs.join("、"))}</small>` : ""}
          ${position.rule_refs.length ? `<small>模拟规则：${esc(position.rule_refs.join("、"))}</small>` : ""}
          ${position.follow_up ? `<div class="followup"><strong>追问：</strong>${esc(position.follow_up)}</div>` : ""}
        </article>`).join("")}
    </section>`;
}

function renderMessages(view) {
  if (!view.messages.length) {
    return `<div class="empty-state">公开协商尚未开始。私人补充只有经本人明确允许，才会进入这里。</div>`;
  }
  return `<ol class="message-list">${view.messages.map((message) => `
    <li class="message-item">
      <div class="message-meta"><strong>${esc(actorName(view, message.sender_id))}</strong><small>第 ${message.turn} 轮 · ${esc(message.topic)}</small></div>
      <div class="message-body"><p>${esc(message.text)}</p><span class="message-kind">${esc(messageLabels[message.kind] || message.kind)}</span></div>
    </li>`).join("")}</ol>`;
}

function currentApproval(rule, actor) {
  return [...rule.approval_history].reverse().find(
    (item) => item.actor === actor && item.version === rule.current_version,
  );
}

function renderRules(view) {
  if (!view.rules.length) {
    return `<div class="empty-state">还没有规则草案。先完成首轮表达、本人澄清和公开协商。</div>`;
  }
  const active = view.status !== "exited";
  return `<div class="rule-list">${view.rules.map((rule, index) => {
    const current = rule.versions.at(-1);
    const approval = currentApproval(rule, view.actor);
    const chips = view.roles.map((role) => {
      const decision = currentApproval(rule, role.id);
      const status = decision?.decision === "approve" ? "已批准" : decision?.decision === "reject" ? "已驳回" : "待决定";
      return `<span class="approval-chip">${esc(role.name)}<strong>${status}</strong></span>`;
    }).join("");
    return `
      <article class="rule-card" data-rule-id="${esc(rule.rule_id)}">
        <div class="rule-top"><div><span class="rule-id">${esc(rule.rule_id)} · v${rule.current_version}</span><h3>${esc(current.title)}</h3></div>
        <span class="badge ${esc(rule.status)}">${esc(ruleLabels[rule.status] || rule.status)}</span></div>
        <p class="rule-text">${esc(current.text)}</p>
        <p class="rule-rationale">${esc(current.rationale)}</p>
        <div class="approval-strip">${chips}</div>
        <div class="button-row">
          ${active && approval?.decision !== "approve" ? `<button class="button primary" type="button" data-rule-decision="approve" data-rule-id="${esc(rule.rule_id)}">批准当前版本</button>` : ""}
          ${active && approval?.decision !== "reject" ? `<button class="button" type="button" data-rule-decision="reject" data-rule-id="${esc(rule.rule_id)}">驳回</button>` : ""}
          ${active ? `<button class="button secondary" type="button" data-rule-edit="${esc(rule.rule_id)}">修改为新版本</button>` : ""}
        </div>
      </article>`;
  }).join("")}</div>`;
}

function renderManual(view) {
  const manual = view.manual;
  const confirmed = manual.confirmed_rules.map((item) => `
    <li><strong>${esc(item.title)}</strong><span>${esc(item.text)}</span><small>${esc(item.rule_id)}@v${item.version} · 仅用于模拟</small></li>`).join("");
  const open = manual.open_topics.map((item) => `
    <li><strong>${esc(item.label)}</strong><span>${esc(item.prompt)}</span></li>`).join("");
  return `
    <section class="manual-header"><p class="eyebrow">关系使用说明书 · 草案</p><h3>${esc(manual.participants.join(" 与 "))}</h3>
    <p>由当前双方确认条款和仍待现实沟通的问题组成。它不替任何人发消息或作出承诺。</p></section>
    <div class="manual-grid">
      <section class="manual-section"><h4>已确认的模拟条款</h4><ol class="manual-list">${confirmed || "<li>暂无</li>"}</ol></section>
      <section class="manual-section"><h4>还需要真人沟通</h4><ul class="manual-list">${open || "<li>当前没有公开待讨论事项</li>"}</ul></section>
      <section class="handoff"><strong>回到现实前</strong><ul>${manual.reality_handoff.map((item) => `<li>${esc(item)}</li>`).join("")}</ul></section>
    </div>`;
}

function renderAudit(view) {
  if (!view.audit.length) return `<div class="empty-state">暂无操作记录。</div>`;
  return `<ol class="audit-list">${[...view.audit].reverse().map((item) => `
    <li class="audit-item"><span class="audit-number">${item.sequence}</span>
    <div><strong>${esc(item.event_type)}</strong><p>${esc(item.detail)}</p><small>${esc(item.actor)} · ${esc(formatTime(item.at))}</small></div></li>`).join("")}</ol>`;
}

function appliedRuleLabel(view, trajectory, withTitles = false) {
  if (!trajectory?.applied_rules?.length) return "尚无确认规则";
  return trajectory.applied_rules
    .map((applied) => {
      const base = `${applied.rule_id}@v${applied.version}`;
      if (!withTitles) return base;
      const rule = view.rules.find((item) => item.rule_id === applied.rule_id);
      const version = rule?.versions.find((item) => item.version === applied.version);
      return version?.title ? `${version.title} v${applied.version}` : base;
    })
    .join(" · ");
}

function renderJourneyIntro(view) {
  return `
    <section class="journey-intro">
      <p class="eyebrow">过程一览</p>
      <h3>这次演练会分四步说清楚</h3>
      <p class="section-lead">当前停在“${esc(view.stage.label)}”。页面只突出每一步作出的决定和留下的结果。</p>
      <div class="journey-guide">
        <div><span>1</span><strong>各自怎么想</strong><p>两位 Agent 分别表达判断、顾虑和未知。</p></div>
        <div><span>2</span><strong>缺口由本人决定</strong><p>需要补充时先问对应的本人；是否公开由本人授权。</p></div>
        <div><span>3</span><strong>协商出规则</strong><p>把公开分歧整理成可修改、需双方确认的条款。</p></div>
        <div><span>4</span><strong>按规则重演</strong><p>用确认后的版本再演练一次，看看这次会怎样处理。</p></div>
      </div>
    </section>`;
}

function renderCompactStance(view, response) {
  return `
    <section class="stance-column">
      <h4><span class="avatar">${esc(actorName(view, response.owner_id).slice(0, 1))}</span>${esc(actorName(view, response.owner_id))}</h4>
      ${response.positions.map((position) => `
        <article class="stance-item state-${esc(position.state)}">
          <div class="stance-top">
            <strong>${esc(position.label)}</strong>
            <span class="badge ${esc(position.state)}">${esc(stateLabels[position.state] || position.state)}</span>
          </div>
          <p>${esc(shorten(conciseStatement(position.statement), 58))}</p>
          ${position.rule_refs.length ? `<small class="stance-rule">采用：${esc(position.rule_refs.join("、"))}</small>` : ""}
          ${position.follow_up ? `<small class="stance-gap">需要本人补充：${esc(shorten(conciseStatement(position.follow_up), 42))}</small>` : ""}
        </article>`).join("")}
    </section>`;
}

function renderReplayComparison(view, selected) {
  if (selected.kind !== "reenactment") return "";
  const initial = [...view.trajectories].reverse().find(
    (item) => item.event_id === selected.event_id && item.kind === "initial",
  );
  return `
    <div class="replay-compare" aria-label="重演前后对比">
      <div><span>首轮</span><strong>${esc(appliedRuleLabel(view, initial, true))}</strong></div>
      <span class="replay-arrow" aria-hidden="true">→</span>
      <div class="after"><span>按规则重演</span><strong>${esc(appliedRuleLabel(view, selected, true))}</strong></div>
    </div>`;
}

function renderExperienceTimeline(view) {
  if (!view.trajectories.length) return renderJourneyIntro(view);
  const selected = view.trajectories.find((item) => roundKeyOf(item) === state.roundKey) || preferredRound(view);
  const selectedKey = roundKeyOf(selected);
  const event = eventFor(view, selected.event_id);
  const roundPicker = view.trajectories
    .map((trajectory, index) => {
      const active = roundKeyOf(trajectory) === selectedKey;
      const kind = trajectory.kind === "reenactment" ? "按规则重演" : "事件首轮";
      return `
        <button class="round-chip${active ? " active" : ""}" type="button" role="tab" aria-selected="${active}" data-round-key="${esc(roundKeyOf(trajectory))}">
          <span>第 ${index + 1} 轮</span>
          <strong>${esc(eventFor(view, trajectory.event_id)?.title || "宿舍事件")}</strong>
          <small>${esc(kind)} · ${esc(appliedRuleLabel(view, trajectory))}</small>
        </button>`;
    })
    .join("");
  return `
    <section class="journey">
      <div class="journey-head">
        <div><p class="eyebrow">过程回看</p><h3>点一轮，直接看当时双方怎么判断</h3></div>
        <span class="journey-hint">只展示精简判断；完整原句与依据编号在“负责人详情”</span>
      </div>
      <div class="round-picker" role="tablist" aria-label="演练轮次">${roundPicker}</div>
      ${renderReplayComparison(view, selected)}
      <article class="process-panel">
        <div class="process-head">
          <div>
            <p class="eyebrow">${selected.kind === "reenactment" ? "按规则重演" : "事件首轮"} · 第 ${selected.round_number} 轮</p>
            <h3>${esc(event?.title || "宿舍事件")}</h3>
            <p>${esc(shorten(event?.description || "", 92))}</p>
          </div>
          <span class="applied-rules">${esc(appliedRuleLabel(view, selected, true))}</span>
        </div>
        <div class="compare-grid">
          ${selected.responses.map(renderCompactStance.bind(null, view)).join("")}
        </div>
      </article>
      <p class="section-foot">这一页用于快速看懂双方的立场与变化；需要核查原文时，再切到“负责人详情”。</p>
    </section>`;
}

function renderExperienceMessages(view) {
  if (!view.messages.length) {
    return `<div class="empty-state">公开协商尚未开始。私人补充只有经本人明确允许，才会进入这里。</div>`;
  }
  return `
    <section class="compact-section">
      <div class="section-lead">
        <p class="eyebrow">公开协商</p>
        <h3>双方公开说了什么</h3>
        <p>这里只保留协商要点；未授权的私人回答不会进入公开区。</p>
      </div>
      <div class="compact-messages">
        ${view.messages.map((message) => `
          <article class="compact-message">
            <span class="avatar">${esc(actorName(view, message.sender_id).slice(0, 1))}</span>
            <div>
              <div class="compact-meta">
                <strong>${esc(actorName(view, message.sender_id))}</strong>
                <span class="kind-tag kind-${esc(message.kind)}">${esc(messageLabels[message.kind] || message.kind)}</span>
                <small>第 ${message.turn} 轮</small>
              </div>
              <p>${esc(shorten(conciseStatement(message.text), 88))}</p>
            </div>
          </article>`).join("")}
      </div>
      <p class="section-foot">完整公开原文、主题编号与每一句的类型，在“负责人详情 → 公开协商”中查看。</p>
    </section>`;
}

function renderExperienceRules(view) {
  if (!view.rules.length) {
    return `<div class="empty-state">还没有规则草案。先完成首轮表达、本人澄清和公开协商。</div>`;
  }
  const active = view.status !== "exited";
  return `
    <section class="compact-section">
      <div class="section-lead">
        <p class="eyebrow">规则确认</p>
        <h3>两条规则，分别由两位本人确认</h3>
        <p>修改会生成新版本并清空旧批准；只有当前版本继续由双方确认，才能进入重演。</p>
      </div>
      <div class="rule-list">${view.rules.map((rule) => {
        const current = rule.versions.at(-1);
        const approval = currentApproval(rule, view.actor);
        const chips = view.roles.map((role) => {
          const decision = currentApproval(rule, role.id);
          const status = decision?.decision === "approve" ? "已批准" : decision?.decision === "reject" ? "已驳回" : "待决定";
          return `<span class="approval-chip">${esc(role.name)}<strong>${status}</strong></span>`;
        }).join("");
        return `
          <article class="rule-card compact-rule" data-rule-id="${esc(rule.rule_id)}">
            <div class="rule-top">
              <div><span class="rule-id">${esc(rule.rule_id)} · 当前 v${rule.current_version}</span><h3>${esc(current.title)}</h3></div>
              <span class="badge ${esc(rule.status)}">${esc(ruleLabels[rule.status] || rule.status)}</span>
            </div>
            <p class="rule-summary">${esc(shorten(conciseStatement(current.text), 78))}</p>
            <div class="approval-strip">${chips}</div>
            <div class="button-row">
              ${active && approval?.decision !== "approve" ? `<button class="button primary" type="button" data-rule-decision="approve" data-rule-id="${esc(rule.rule_id)}">批准当前版本</button>` : ""}
              ${active && approval?.decision !== "reject" ? `<button class="button" type="button" data-rule-decision="reject" data-rule-id="${esc(rule.rule_id)}">驳回</button>` : ""}
              ${active ? `<button class="button secondary" type="button" data-rule-edit="${esc(rule.rule_id)}">修改为新版本</button>` : ""}
            </div>
            <details class="rule-disclosure">
              <summary>完整条款与版本说明</summary>
              <p class="rule-text">${esc(current.text)}</p>
              <p class="rule-rationale">${esc(current.rationale)}</p>
            </details>
          </article>`;
      }).join("")}</div>
    </section>`;
}

function renderExperienceManual(view) {
  const manual = view.manual;
  const confirmedCount = manual.confirmed_rules.length;
  const openCount = manual.open_topics.length;
  const reenactment = [...view.trajectories].reverse().find((item) => item.kind === "reenactment");
  const completed = view.stage.id === "manual";
  const headline = confirmedCount
    ? `${completed ? "演练完成" : "当前进展"}：${confirmedCount} 条规则可在模拟中复用，${openCount} 项留待真人沟通`
    : "当前还没有形成双方确认的规则";
  const confirmed = manual.confirmed_rules.map((item, index) => `
    <li>
      <span class="result-index">${index + 1}</span>
      <div>
        <strong>${esc(item.title)}</strong>
        <p>${esc(shorten(conciseStatement(item.text), 86))}</p>
        <small>${esc(item.rule_id)}@v${item.version} · 仅用于模拟</small>
      </div>
      ${item.text !== conciseStatement(item.text) || item.text.length > 86
        ? `<details class="item-disclosure"><summary>完整条款</summary><p>${esc(item.text)}</p></details>`
        : ""}
    </li>`).join("");
  const open = manual.open_topics.map((item) => `
    <li>
      <span class="result-mark">?</span>
      <div><strong>${esc(item.label)}</strong><p>${esc(shorten(item.prompt, 82))}</p></div>
    </li>`).join("");
  return `
    <section class="result-hero">
      <div>
        <p class="eyebrow">${completed ? "演练结果" : "当前结果"}</p>
        <h3>${esc(headline)}</h3>
        <p>${esc(manual.participants.join(" 与 "))} · 规则只用于本轮模拟，不替任何真人作出现实决定。</p>
      </div>
      ${reenactment ? `<button class="button primary" type="button" data-review-reenact="${esc(roundKeyOf(reenactment))}">回看重演对比</button>` : ""}
    </section>
    <div class="result-columns">
      <section class="result-block resolved">
        <div class="result-block-head"><span>✓</span><h4>已经形成的模拟共识</h4></div>
        <ol class="result-list">${confirmed || "<li><div><strong>暂时还没有已确认条款</strong><p>规则需要双方分别确认后才生效。</p></div></li>"}</ol>
      </section>
      <section class="result-block attention">
        <div class="result-block-head"><span>!</span><h4>还不能替真人决定</h4></div>
        <ul class="result-list">${open || "<li><div><strong>目前没有列出的开放事项</strong><p>后续仍可在新事件中由本人补充。</p></div></li>"}</ul>
      </section>
    </div>
    <details class="handoff compact-handoff">
      <summary>回到现实前的边界</summary>
      <ul>${manual.reality_handoff.map((item) => `<li>${esc(item)}</li>`).join("")}</ul>
    </details>
    <p class="section-foot">完整条款、规则修改说明与逐条操作记录，可在“负责人详情”中查看。</p>`;
}

function openEditDialog(ruleId) {
  const rule = state.view.rules.find((item) => item.rule_id === ruleId);
  if (!rule) return;
  const current = rule.versions.at(-1);
  $("#edit-rule-id").value = ruleId;
  $("#edit-rule-title").value = current.title;
  $("#edit-rule-text").value = current.text;
  $("#edit-rule-rationale").value = "";
  $("#edit-dialog").showModal();
}

function closeDialogs() {
  [$("#edit-dialog"), $("#exit-dialog")].forEach((dialog) => {
    if (dialog.open) dialog.close();
  });
}

$("#mode-switch").addEventListener("click", (event) => {
  const button = event.target.closest("[data-mode]");
  if (!button || button.dataset.mode === state.mode) return;
  state.mode = button.dataset.mode === "owner" ? "owner" : "experience";
  try {
    sessionStorage.setItem("relationship-fitting-room-v3-mode", state.mode);
  } catch {
    // Private browsing can disable session storage; the in-memory mode still works.
  }
  if (state.mode === "experience" && state.tab === "audit") state.tab = "timeline";
  render();
});

$("#role-switch").addEventListener("click", (event) => {
  const button = event.target.closest("[data-role]");
  if (!button || button.dataset.role === state.actor) return;
  state.actor = button.dataset.role;
  state.tab = "timeline";
  loadView();
});

$("#steps").addEventListener("click", () => {});

$("#action-panel").addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  if (button.dataset.initiative) {
    act("decide_initiative", {
      decision: button.dataset.initiative,
      note: $("#initiative-note")?.value || "",
    });
    return;
  }
  if (button.dataset.action) {
    act(button.dataset.action);
    return;
  }
  if (button.dataset.runEvent) {
    act("run_event", { event_id: button.dataset.runEvent });
    return;
  }
  if (button.dataset.negotiate) {
    act("run_negotiation", { event_id: button.dataset.negotiate });
    return;
  }
  if (button.dataset.reenact) {
    act("re_enact", { event_id: button.dataset.reenact });
    return;
  }
  if (button.dataset.jumpTab) {
    state.tab = button.dataset.jumpTab;
    renderTabs();
    renderTabContent();
    $("#tab-content").scrollIntoView({ behavior: "smooth", block: "start" });
    return;
  }
  const task = button.closest("[data-request-id]");
  if (task && button.matches("[data-task-answer], [data-task-keep]")) {
    if (button.matches("[data-task-answer]")) {
      act("answer_clarification", {
        request_id: task.dataset.requestId,
        text: $(".task-answer", task).value,
        use_in_simulation: $(".task-use", task).checked,
        propose_profile_update: $(".task-candidate", task).checked,
      });
    } else {
      act("keep_unknown", {
        request_id: task.dataset.requestId,
        note: $(".task-note", task).value,
      });
    }
    return;
  }
  const candidate = button.closest("[data-candidate-id]");
  if (candidate && button.dataset.candidate) {
    act("review_candidate", {
      candidate_id: candidate.dataset.candidateId,
      decision: button.dataset.candidate,
    });
  }
});

$(".tabs").addEventListener("click", (event) => {
  const tab = event.target.closest("[data-tab]");
  if (!tab) return;
  state.tab = tab.dataset.tab;
  renderTabs();
  renderTabContent();
});

$("#tab-content").addEventListener("click", (event) => {
  const round = event.target.closest("[data-round-key]");
  if (round) {
    state.roundKey = round.dataset.roundKey;
    renderTabContent();
    return;
  }
  const review = event.target.closest("[data-review-reenact]");
  if (review) {
    state.tab = "timeline";
    state.roundKey = review.dataset.reviewReenact;
    renderTabs();
    renderTabContent();
    $("#tab-content").scrollIntoView({ behavior: "smooth", block: "start" });
    return;
  }
  const decision = event.target.closest("[data-rule-decision]");
  if (decision) {
    act(decision.dataset.ruleDecision === "approve" ? "approve_rule" : "reject_rule", {
      rule_id: decision.dataset.ruleId,
    });
    return;
  }
  const edit = event.target.closest("[data-rule-edit]");
  if (edit) openEditDialog(edit.dataset.ruleEdit);
});

$("#reset-button").addEventListener("click", () => {
  if (confirm("重新开始会清空当前本机会话和未导出的操作，是否继续？")) {
    state.tab = "timeline";
    state.roundKey = "";
    act("reset");
  }
});

$("#exit-button").addEventListener("click", () => {
  $("#exit-reason").value = "";
  $("#exit-dialog").showModal();
});
["#edit-cancel", "#edit-cancel-x"].forEach((selector) =>
  $(selector).addEventListener("click", () => $("#edit-dialog").close()),
);
["#exit-cancel", "#exit-cancel-x"].forEach((selector) =>
  $(selector).addEventListener("click", () => $("#exit-dialog").close()),
);

$("#edit-rule-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const saved = await act("edit_rule", {
    rule_id: $("#edit-rule-id").value,
    title: $("#edit-rule-title").value,
    text: $("#edit-rule-text").value,
    rationale: $("#edit-rule-rationale").value,
  });
  if (saved) closeDialogs();
});

$("#exit-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const saved = await act("request_exit", { reason: $("#exit-reason").value });
  if (saved) closeDialogs();
});

setInterval(async () => {
  if (state.busy || !state.view || document.visibilityState !== "visible") return;
  try {
    const payload = await api(`/api/state?actor=${encodeURIComponent(state.actor)}`);
    if (JSON.stringify(payload.view) !== state.serialized) applyView(payload.view);
  } catch {
    // Keep the last visible state; the next explicit action reports errors.
  }
}, 1800);

loadView();
