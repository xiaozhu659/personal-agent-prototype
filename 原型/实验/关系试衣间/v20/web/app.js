/* Autonomous timeline UI. Offline synthetic data only; no third-party calls. */
(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const ESCAPES = {
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  };
  const esc = (value) =>
    String(value ?? "").replace(/[&<>"']/g, (char) => ESCAPES[char]);
  const icon = (name) => `<i data-lucide="${esc(name)}" aria-hidden="true"></i>`;

  const STATUS_LABELS = {
    resolved: "已处理",
    open: "仍开放",
    simulated_arrangement: "形成模拟内试行安排",
    continued_with_boundary: "保留边界，继续运行",
    resolved_by_arrangement: "由先前的模拟安排解决",
    plan_recorded: "计划已由 Agent 自主决定",
    resolved_by_plan: "由上午的自主计划解决",
    protected_exit: "触发公平检查与保护性退出",
    resolved_by_exit: "既有模拟内退出继续生效",
    plan_adjusted: "已主动调整当日模拟计划",
    plan_kept: "评估后保留原计划",
    alternative_announced: "已提出并送达有边界的备选",
    resolved_by_reschedule: "按主动调整后的计划兑现",
  };
  const KIND_LABELS = {
    direct_action: "自主行动",
    message: "主动表达",
    observe: "没有行动",
    proposal: "提出方案",
    simulated_accept: "模拟内接受",
    counterproposal: "调整方案",
    decline: "没有接受",
    continue: "继续原做法",
    boundary_hold: "硬边界",
    rule_followed: "按模拟安排行动",
    rule_breach: "没有遵循模拟安排",
    plan: "自主规划",
    plan_observation: "计划兑现观察",
    fairness_check: "公平性检查",
    exit_notice: "退出通知",
    reschedule: "主动改期",
    offer_alternative: "提出备选",
    acknowledge_alternative: "确认收到备选",
  };
  const BRANCH_PRESETS = {
    tang_high_cooperation: {
      label: "提高唐遥公平与配合倾向，观察提出有边界的备选",
      changes: [
        {
          actor_id: "synthetic-tang",
          traits: { fairness: 0.85, generosity: 0.85 },
        },
      ],
    },
    tang_low_cooperation: {
      label: "降低唐遥后续配合倾向",
      changes: [
        {
          actor_id: "synthetic-tang",
          traits: { fairness: 0.05, generosity: 0.05 },
        },
      ],
    },
    tang_high_structure: {
      label: "提高唐遥规划与条理倾向，观察主动改约自己的任务",
      changes: [
        {
          actor_id: "synthetic-tang",
          traits: { order: 0.95, planning: 0.95 },
        },
      ],
    },
    shen_low_raise: {
      label: "降低沈宁后续主动提出的倾向",
      changes: [
        {
          actor_id: "synthetic-shen",
          traits: { quiet_sensitivity: 0.12, initiative: 0.1 },
        },
      ],
    },
  };

  let rootRun = null;
  let currentRun = null;
  let mode = "simple";
  let expandedNode = null;
  let busy = false;
  let toastTimer = null;

  function refreshIcons() {
    try {
      if (window.lucide && typeof window.lucide.createIcons === "function") {
        window.lucide.createIcons({ attrs: { "aria-hidden": "true" } });
      }
    } catch (_error) {
      /* Icons are decorative. */
    }
  }

  function showToast(message) {
    const toast = $("toast");
    toast.textContent = message;
    toast.hidden = false;
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => {
      toast.hidden = true;
    }, 3600);
  }

  async function api(path, options = {}) {
    const response = await fetch(path, {
      credentials: "same-origin",
      ...options,
      headers: {
        Accept: "application/json",
        ...(options.body ? { "Content-Type": "application/json" } : {}),
        ...(options.headers || {}),
      },
    });
    let payload;
    try {
      payload = await response.json();
    } catch (_error) {
      throw new Error("本机服务返回了无法读取的响应");
    }
    if (!response.ok || !payload.ok) {
      throw new Error(
        (payload.error && payload.error.message) || `请求失败（${response.status}）`,
      );
    }
    return payload;
  }

  function setBusy(value) {
    busy = value;
    $("start-button").disabled = busy;
    $("new-run").disabled = busy;
    document.querySelectorAll(".branch-button").forEach((button) => {
      button.disabled = busy;
    });
  }

  async function startRun() {
    if (busy) return;
    setBusy(true);
    $("launch-status").textContent = "Agent 正在自主经历模拟时段…";
    try {
      const payload = await api("/api/runs", {
        method: "POST",
        body: JSON.stringify({
          config: {
            proactive_scenario: $("scenario-select").value,
          },
        }),
      });
      rootRun = payload.run;
      currentRun = payload.run;
      expandedNode = null;
      renderRun();
    } catch (error) {
      $("launch-status").textContent = `没有启动：${error.message}`;
      showToast(error.message);
    } finally {
      setBusy(false);
    }
  }

  function statusClass(status) {
    if (status === "continued_with_boundary") return "is-boundary";
    if (["open", "continued_with_boundary"].includes(status)) return "is-open";
    return "";
  }

  function markerInfo(node) {
    if (node.category === "不可代理边界") {
      return { icon: "shield-alert", className: "marker-boundary" };
    }
    if (["重复冲突升级", "保护性退出后的后续"].includes(node.category)) {
      return { icon: "shield-alert", className: "marker-boundary" };
    }
    if (node.category === "自主计划") {
      return { icon: "calendar-range", className: "marker-plan" };
    }
    if (node.category === "日程变化与主动调整") {
      return { icon: "calendar-clock", className: "marker-plan" };
    }
    if (node.category === "主动改期的后续") {
      return { icon: "calendar-check", className: "marker-plan" };
    }
    if (
      ["simulated_arrangement", "resolved_by_arrangement"].includes(
        node.outcome.status,
      )
    ) {
      return { icon: "handshake", className: "marker-arrangement" };
    }
    if (node.category === "共同家务") {
      return { icon: "trash-2", className: "" };
    }
    if (node.rule_applied) {
      return { icon: "book-check", className: "marker-arrangement" };
    }
    if (node.category.includes("摩擦")) {
      return { icon: "message-circle-warning", className: "" };
    }
    return { icon: "sparkles", className: "" };
  }

  function adaptBrief(node) {
    const text = node.outcome.summary || "";
    return text.length > 76 ? `${text.slice(0, 76)}…` : text;
  }

  function renderStats(run) {
    const stats = run.result.stats;
    const items = [
      [stats.simulated_hours, "模拟小时"],
      [stats.planned_days, "自主计划天数"],
      [stats.agent_actions, "自主行动"],
      [`${stats.max_conflict_escalation}/3`, "冲突升级级别"],
      [stats.simulated_arrangements.length, "模拟内安排"],
      [stats.pending_human_items, "待本人确认"],
    ];
    $("stats-grid").innerHTML = items
      .map(
        ([value, label]) =>
          `<div class="stat"><strong>${esc(value)}</strong><span>${esc(label)}</span></div>`,
      )
      .join("");
  }

  function renderPlanMix(run) {
    const choices = run.result.stats.plan_choices || {};
    $("plan-mix").innerHTML = Object.entries(choices)
      .map(
        ([label, count]) =>
          `<span class="plan-chip"><strong>${esc(count)}</strong> 天 · ${esc(label)}</span>`,
      )
      .join("");
  }

  function renderSource(source) {
    const score =
      source.retrieval_score == null
        ? ""
        : `<span class="retrieval-score">检索分 ${esc(Number(source.retrieval_score).toFixed(3))}</span>`;
    return `<li><span class="source-id">${esc(source.id)}</span>${esc(source.text)}${score}</li>`;
  }

  function renderAction(action) {
    const actorClass = action.actor_id.includes("tang") ? "tang" : "shen";
    const initial = Array.from(action.actor_name)[0] || "?";
    const kind = KIND_LABELS[action.kind] || action.kind;
    let owner = "";
    if (mode === "owner") {
      const sources = (action.sources || [])
        .map(renderSource)
        .join("");
      const scores = action.decision_trace && action.decision_trace.scores;
      const contract = action.structured_action;
      const typed =
        contract &&
        contract.expression &&
        contract.expression.typed_validation;
      const typedLine = typed
        ? `<div class="contract-line">v38 复核 ${typed.validated ? "通过" : "未通过"} · ${esc(typed.validator)} · 依据 ${esc((typed.source_evidence_ids || []).join(", "))}</div>
           <div class="contract-line">决定绑定 ${esc(String(typed.decision_digest || "").slice(0, 12))} · 验证摘要 ${esc(String(typed.validation_digest || "").slice(0, 12))}</div>
           <div class="contract-payload">${esc(JSON.stringify(typed.segments || []))}</div>`
        : "";
      const audit = typed && typed.provider_audit;
      const auditLine = audit
        ? `<div class="contract-line">生成审计 ${esc(audit.kind)}${audit.model_id ? ` · 模型 ${esc(audit.model_id)}` : ""} · 生成 ${esc(audit.generation_calls)} 次 · 外调 ${esc(audit.external_model_calls)} 次</div>
           <div class="contract-payload">请求摘要 ${esc(String(audit.request_digest || "").slice(0, 12))} · 响应摘要 ${esc(String(audit.response_digest || "").slice(0, 12))}</div>`
        : "";
      const contractLine = contract
        ? `<div class="contract-line"><span>${esc(contract.action_type)}</span> · ${esc(contract.scope)} · 承诺级别 ${esc(contract.commitment)} · 现实执行前需真人确认</div>
           <div class="contract-line">决定来源 ${esc(contract.decision && contract.decision.provider)} · 表达来源 ${esc(contract.expression && contract.expression.provider)}</div>
           ${typedLine}
           ${auditLine}
           <div class="contract-payload">${esc(JSON.stringify(contract.payload))}</div>`
        : "";
      const scoreText =
        scores && Object.keys(scores).length
          ? `<div class="score-line">${esc(
              Object.entries(scores)
                .map(([key, value]) => `${key}=${Number(value).toFixed(3)}`)
                .join(" · "),
            )}</div>`
          : "";
      owner = `
        <div class="owner-box">
          <strong>选择原因与可见来源</strong>
          <p>${esc(action.private_reason)}</p>
          <ul class="source-list">${sources}</ul>
          ${scoreText}
          ${contractLine}
        </div>`;
    }
    return `
      <article class="action">
        <div class="action-head">
          <span class="action-actor ${actorClass}" aria-hidden="true">${esc(initial)}</span>
          <span>${esc(action.actor_name)}</span>
          <span class="action-label">${esc(action.label)}</span>
          <span class="action-kind">${esc(kind)}</span>
        </div>
        <p class="action-public">${esc(action.public_text)}</p>
        ${owner}
      </article>`;
  }

  function renderBranchBox(node, isLast) {
    if (mode !== "owner" || isLast) return "";
    const options = Object.entries(BRANCH_PRESETS)
      .map(
        ([key, preset]) =>
          `<option value="${esc(key)}">${esc(preset.label)}</option>`,
      )
      .join("");
    return `
      <div class="branch-box">
        <label for="branch-${esc(node.id)}">从 ${esc(node.time_label)} 之后修改条件，生成新的后续</label>
        <div class="branch-controls">
          <select id="branch-${esc(node.id)}">${options}</select>
          <button class="secondary-button branch-button" type="button" data-node="${esc(node.id)}">
            ${icon("git-branch")} 重新推演
          </button>
        </div>
      </div>`;
  }

  function renderTimeline() {
    const nodes = currentRun.nodes;
    if (!nodes.length) {
      $("timeline").innerHTML = '<p class="empty-text">这次没有产生时间节点。</p>';
      return;
    }
    $("timeline").innerHTML = nodes
      .map((node, index) => {
        const open = expandedNode === node.id;
        const marker = markerInfo(node);
        const actions = node.actions.map(renderAction).join("");
        const changes = (node.state_changes || [])
          .map((item) => `<li>${esc(item)}</li>`)
          .join("");
        const statusLabel =
          STATUS_LABELS[node.outcome.status] || node.outcome.status;
        return `
          <article class="timeline-node" data-node="${esc(node.id)}">
            <span class="node-marker ${marker.className}" aria-hidden="true">${icon(marker.icon)}</span>
            <div class="node-card ${open ? "is-open" : ""}">
              <button class="node-summary" type="button" data-toggle-node="${esc(node.id)}" aria-expanded="${open}">
                <span>
                  <span class="node-time">${esc(node.time_label)} · ${esc(node.category)}</span>
                  <span class="node-title">${esc(node.title)}</span>
                  <span class="node-brief">${esc(adaptBrief(node))}</span>
                </span>
                <span class="node-chevron" aria-hidden="true">${icon("chevron-down")}</span>
              </button>
              ${
                open
                  ? `<div class="node-detail">
                      <p class="public-event">${esc(node.public_event)}</p>
                      <p class="node-cause">${esc(node.cause)}${node.rule_applied ? ` · 应用 ${esc(node.rule_applied)}` : ""}</p>
                      <div class="action-list">${actions}</div>
                      <div class="node-outcome ${statusClass(node.outcome.status)}">
                        <strong>${esc(statusLabel)}</strong> · ${esc(node.outcome.summary)}
                        ${changes ? `<ul class="state-change-list">${changes}</ul>` : ""}
                      </div>
                      ${renderBranchBox(node, index === nodes.length - 1)}
                    </div>`
                  : ""
              }
            </div>
          </article>`;
      })
      .join("");
  }

  function renderArrangements(result) {
    const items = result.simulated_arrangements;
    $("arrangement-count").textContent = String(items.length);
    $("arrangements").innerHTML = items.length
      ? items
          .map(
            (item) => `
              <article class="arrangement">
                <h3>${esc(item.title)}</h3>
                <p>${esc(item.terms)}</p>
                <small>${esc(item.id)} · 仅本次模拟 · 真人在现实中确认后才可试行</small>
              </article>`,
          )
          .join("")
      : '<p class="empty-text">这次没有形成双方都接受的模拟内安排。</p>';
  }

  function renderEscalation(result) {
    const escalation = result.escalation;
    const exits = escalation.exit_actions || [];
    const checks = escalation.fairness_checks || [];
    $("escalation-count").textContent = String(escalation.max_level);
    const finding = checks.length
      ? `<p class="fairness-line"><strong>${esc(checks[0].id)}</strong> · 已尝试 ${esc(checks[0].attempts)} 次 · ${esc(checks[0].finding)}</p>`
      : "";
    const exitItems = exits.length
      ? exits
          .map(
            (item) => `
              <article class="exit-item">
                <h3>${esc(item.id)} · ${esc(item.public_description)}</h3>
                <p>${esc(escalation.reality_boundary)}</p>
                <small>${esc(item.node_id)} · ${esc(item.source_action_id)} · 可逆且仅限模拟</small>
              </article>`,
          )
          .join("")
      : '<p class="empty-text">这次没有触发保护性退出。</p>';
    $("escalation").innerHTML = `
      <div class="escalation-summary">
        <strong>${esc(escalation.max_level_label)}</strong>
        <p>${esc(escalation.summary)}</p>
        ${finding}
      </div>
      ${exitItems}`;
  }

  const PROACTIVE_DECISION_LABELS = {
    reschedule_self_headphones: "主动改用耳机",
    offer_bounded_alternative: "提出有时段与空间的备选",
    move_own_speaking_task: "改约自己的开麦任务",
    keep_original_noisy: "评估后保留原外放计划",
  };
  const FINAL_PLAN_LABELS = {
    tang_headphones: "耳机线上活动",
    tang_quiet_study: "安静自习",
    tang_noisy_online: "外放线上活动",
  };
  const SEVERITY_LABELS = {
    low: "低",
    moderate: "中",
    high: "高",
    high_for_owner: "对本人高",
  };

  function renderProactive(result) {
    const proactive = result.proactive;
    if (!proactive) return;
    const decisions = proactive.decisions || [];
    const offers = proactive.alternative_offers || [];
    const scenario =
      (proactive.schedule_update && proactive.schedule_update.notice) || {};
    const severity = scenario.severity || {};
    $("proactive-count").textContent = String((proactive.applied_changes || []).length);
    const offerNotes = offers
      .map(
        (item) => `
          <article class="proactive-item is-offer">
            <strong>${esc(item.id)} · 有边界的备选</strong>
            <p>${esc(item.preferred_window.start)}–${esc(item.preferred_window.end)} 在${esc(item.preferred_window.location)}${esc(item.preferred_window.mode)}；${esc(item.fallback_window.after)} 后如未结束，转到${esc(item.fallback_window.location)}，${esc(item.fallback_window.ends_by)} 前结束且不外放。</p>
            <small>沈宁确认收到 · 无需她改变计划 · 仅在本次模拟有效</small>
          </article>`,
      )
      .join("");
    const decisionNotes = decisions
      .map((item) => {
        const label = PROACTIVE_DECISION_LABELS[item.decision] || item.decision;
        const consequence = item.applied
          ? `已写回当日模拟计划：${FINAL_PLAN_LABELS[item.to_plan] || item.to_plan}`
          : "没有改动当日计划；晚间仍按原有冲突升级规则判断后果";
        return `
          <article class="proactive-item">
            <strong>${esc(item.id)} · ${esc(label)}</strong>
            <p>${esc(consequence)}</p>
            <small>${item.applied ? "下午的主动决定，晚间只观察兑现" : "主动评估不等于调整，也不等于对方已经同意"}</small>
          </article>`;
      })
      .join("");
    const body = decisions.length
      ? decisionNotes + offerNotes
      : '<p class="empty-text">这条路径没有出现需要唐遥重新评估的临时日程变化。</p>';
    $("proactive-activity").innerHTML = `
      <div class="proactive-summary">
        <strong>${decisions.length ? "先评估，再决定是否修订自己的计划" : "本轮未触发主动改期"}</strong>
        ${scenario.display_name ? `<p>${esc(scenario.display_name)} · 严重程度 ${esc(SEVERITY_LABELS[severity.level] || severity.level)} · 可调整资源 ${esc((scenario.resources || []).length)} 项</p>` : ""}
        <p>${esc(proactive.summary)}</p>
      </div>
      ${body}`;
  }

  function renderPending(result) {
    const items = result.pending_human_decisions;
    $("pending-count").textContent = String(items.length);
    $("pending-human").innerHTML = items.length
      ? items
          .map(
            (item) => `
              <article class="pending-item">
                <h3>${esc(item.question)}</h3>
                <p>${esc(item.context)}</p>
                <p>${esc(item.simulation_default)}</p>
                <small>${esc(item.id)} · ${esc(item.time)} · 运行结束后再问本人</small>
              </article>`,
          )
          .join("")
      : '<p class="empty-text">这次没有产生需要现实本人决定的遗留事项。</p>';
  }

  function renderOpen(result) {
    const items = result.open_items;
    $("open-count").textContent = String(items.length);
    $("open-items").innerHTML = items.length
      ? items
          .map(
            (item) => `
              <article class="open-item">
                <strong>${esc(item.title)}</strong>
                <p>${esc(item.summary)}</p>
              </article>`,
          )
          .join("")
      : '<p class="empty-text">原轨迹里，模拟内出现的摩擦都有后续处理。</p>';
  }

  function renderRun() {
    const run = currentRun;
    if (!run) return;
    $("launch-view").hidden = true;
    $("run-view").hidden = false;
    $("run-title").textContent = run.parent
      ? "条件改变后的主动调整与生活时间线"
      : "主动改期与结构化生活时间线";
    $("run-period").textContent = `${run.result.period} · ${run.engine_version}`;
    $("outcome-headline").textContent = run.result.headline;
    $("outcome-overview").textContent = run.result.overview;
    $("branch-label").hidden = !run.parent;
    $("back-root").hidden = !run.parent || currentRun === rootRun;
    $("branch-label").textContent = run.parent
      ? `从 ${run.parent.run_id} 的 ${run.parent.branch_from_node_id} 分支`
      : "对比分支";
    $("trace-digest").textContent = `trace ${run.trace_sha256.slice(0, 12)}`;
    $("trace-digest").title = run.trace_sha256;
    $("reality-boundary").textContent = run.result.reality_boundary;
    $("mode-note").textContent =
      mode === "owner"
        ? "私有选择原因、画像与记忆来源、决策分数、结构化行动合同和分支条件。"
        : "先看事件、行动和结果；需要核对依据与行动合同细节时再切换到负责人详情。";
    renderStats(run);
    renderPlanMix(run);
    renderTimeline();
    renderArrangements(run.result);
    renderProactive(run.result);
    renderEscalation(run.result);
    renderPending(run.result);
    renderOpen(run.result);
    refreshIcons();
  }

  async function createBranch(button) {
    if (busy) return;
    const nodeId = button.dataset.node;
    const box = button.closest(".branch-box");
    const select = box && box.querySelector("select");
    const preset = select && BRANCH_PRESETS[select.value];
    if (!preset) {
      showToast("没有找到这个分支条件");
      return;
    }
    setBusy(true);
    button.disabled = true;
    const originalLabel = button.textContent;
    button.textContent = "正在推演…";
    try {
      const payload = await api(`/api/runs/${encodeURIComponent(currentRun.run_id)}/branches`, {
        method: "POST",
        body: JSON.stringify({
          from_node: nodeId,
          changes: preset.changes,
        }),
      });
      currentRun = payload.run;
      expandedNode = nodeId;
      renderRun();
      showToast("已生成一条新的后续轨迹，原轨迹保留不变");
    } catch (error) {
      button.textContent = originalLabel;
      showToast(error.message);
    } finally {
      setBusy(false);
    }
  }

  function bindEvents() {
    $("start-button").addEventListener("click", startRun);
    $("new-run").addEventListener("click", startRun);
    $("back-root").addEventListener("click", () => {
      if (!rootRun) return;
      currentRun = rootRun;
      expandedNode = null;
      renderRun();
    });
    $("mode-simple").addEventListener("click", () => setMode("simple"));
    $("mode-owner").addEventListener("click", () => setMode("owner"));
    $("timeline").addEventListener("click", (event) => {
      const toggle = event.target.closest("[data-toggle-node]");
      if (toggle) {
        const id = toggle.dataset.toggleNode;
        expandedNode = expandedNode === id ? null : id;
        renderTimeline();
        refreshIcons();
        return;
      }
      const branch = event.target.closest(".branch-button");
      if (branch) createBranch(branch);
    });
  }

  function setMode(nextMode) {
    if (!["simple", "owner"].includes(nextMode) || mode === nextMode) return;
    mode = nextMode;
    $("mode-simple").classList.toggle("is-active", mode === "simple");
    $("mode-owner").classList.toggle("is-active", mode === "owner");
    $("mode-simple").setAttribute("aria-pressed", String(mode === "simple"));
    $("mode-owner").setAttribute("aria-pressed", String(mode === "owner"));
    renderRun();
  }

  bindEvents();
  refreshIcons();
})();
