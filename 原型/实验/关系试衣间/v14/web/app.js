/* Fixture-aware rehearsal UI for the v13 backend. No external calls. */
(() => {
  "use strict";

  const ACTORS = ["synthetic-xu", "synthetic-lu"];
  const MODES = ["experience", "owner"];
  const LIFECYCLE_LABELS = {
    draft: "待启动",
    active: "进行中",
    paused: "已暂停",
    completed: "已完成",
    archived: "已归档",
    exited: "已退出",
    declined: "未启动",
  };
  const STATE_LABELS = {
    confirmed: "本人确认",
    inference: "有限推断",
    unknown: "未知",
    confirmed_rule: "确认规则的应用",
  };
  const STANCE_LABELS = {
    support: "支持",
    conditional: "有条件",
    concern: "顾虑",
    oppose: "反对",
    unsure: "不确定",
  };
  const RULE_STATUS_LABELS = {
    pending: "待确认",
    partially_approved: "待另一方确认",
    confirmed: "双方已确认",
    rejected: "已驳回",
  };
  const DECISION_LABELS = { approve: "已批准", reject: "已驳回" };
  const MESSAGE_KIND_LABELS = {
    concern: "顾虑",
    proposal: "提议",
    response: "回应",
    question: "追问",
  };
  const EXTRA_ACTORS = {
    "evidence-coordinator": "证据协调器",
    orchestrator: "协调器",
    agents: "两位 Agent",
    system: "系统",
  };
  const TABS = {
    experience: [
      { id: "process", label: "过程", icon: "list-tree" },
      { id: "negotiation", label: "协商", icon: "messages-square" },
      { id: "rules", label: "规则", icon: "scroll-text" },
      { id: "result", label: "结果", icon: "clipboard-check" },
      { id: "tasks", label: "我的补充", icon: "message-circle-question" },
    ],
    owner: [
      { id: "positions", label: "判断原文", icon: "scan-text" },
      { id: "messages", label: "公开消息", icon: "messages-square" },
      { id: "rules", label: "规则版本", icon: "history" },
      { id: "manual", label: "说明书全文", icon: "book-open-text" },
      { id: "audit", label: "操作记录", icon: "activity" },
    ],
  };
  const MODE_NOTES = {
    experience: "先看过程与结果；需要核对时再切到负责人详情。",
    owner: "给项目负责人：完整判断原句、依据编号、版本历史、公开消息与审计记录。",
  };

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

  const params = new URLSearchParams(window.location.search);
  let actor = ACTORS.includes(params.get("actor"))
    ? params.get("actor")
    : ACTORS[0];
  let mode = sessionStorage.getItem("fitting-room-v14-mode") || "experience";
  if (!MODES.includes(mode)) mode = "experience";
  let state = null;
  let busy = false;
  let selectedRound = null;
  let activeTab = null;
  let confirmHandler = null;
  let toastTimer = null;
  let loadError = null;

  const icon = (name) =>
    `<i data-lucide="${esc(name)}" aria-hidden="true"></i>`;

  function refreshIcons() {
    try {
      if (window.lucide && typeof window.lucide.createIcons === "function") {
        window.lucide.createIcons({ attrs: { "aria-hidden": "true" } });
      }
    } catch (_error) {
      /* Icons are decorative; the text remains usable if they fail. */
    }
  }

  function roleMap() {
    const map = new Map();
    for (const role of (state && state.roles) || []) map.set(role.id, role.name);
    return map;
  }

  function actorName(id) {
    return roleMap().get(id) || EXTRA_ACTORS[id] || id || "未知";
  }

  function initialOf(name) {
    return Array.from(String(name || "?").trim())[0] || "?";
  }

  function formatTime(value) {
    if (!value) return "";
    return String(value).replace("T", " ").slice(0, 16);
  }

  function currentRole() {
    return ((state && state.roles) || []).find((item) => item.id === actor) || {
      id: actor,
      name: actor,
    };
  }

  function lifecycleState() {
    return (state && state.lifecycle && state.lifecycle.lifecycle_state) || "active";
  }

  function displayLifecycle() {
    if (!state) return "connecting";
    const stage = state.stage.id;
    if (stage === "exited" || stage === "declined") return stage;
    return lifecycleState();
  }

  function isTerminal() {
    if (!state) return false;
    return (
      ["exited", "declined"].includes(state.stage.id) ||
      ["archived"].includes(lifecycleState()) ||
      state.stage.id === "archived"
    );
  }

  function canActOnRules() {
    return Boolean(state) && lifecycleState() === "active" && state.stage.id === "rule_review";
  }

  function currentVersion(rule) {
    const versions = Array.isArray(rule.versions) ? rule.versions : [];
    return (
      versions.find((item) => item.version === rule.current_version) ||
      versions[versions.length - 1] ||
      null
    );
  }

  function currentDecisions(rule) {
    const latest = new Map();
    for (const item of rule.approval_history || []) {
      if (item.version === rule.current_version) latest.set(item.actor, item);
    }
    return latest;
  }

  function trajectoryKind(trajectory) {
    return trajectory.kind === "reenactment" ? "按规则重演" : "首次表达";
  }

  function latestTrajectory(kind = null) {
    const rows = (state && state.trajectories) || [];
    for (let index = rows.length - 1; index >= 0; index -= 1) {
      if (!kind || rows[index].kind === kind) return rows[index];
    }
    return null;
  }

  function hasReenactment() {
    return Boolean(latestTrajectory("reenactment"));
  }

  function openTaskCount() {
    return ((state && state.my_clarifications) || []).filter(
      (item) => item.status === "open",
    ).length;
  }

  function needsTasksTab() {
    if (!state) return false;
    return (
      ["clarify", "clarify_second"].includes(state.stage.id) ||
      ((state.my_clarifications || []).length > 0)
    );
  }

  function availableTabs() {
    return TABS[mode].filter((tab) => tab.id !== "tasks" || needsTasksTab());
  }

  function defaultTab() {
    if (!state) return "process";
    const stage = state.stage.id;
    if (mode === "owner") return stage === "rule_review" && state.rules.length ? "rules" : "positions";
    if (["clarify", "clarify_second"].includes(stage) && openTaskCount() > 0) return "tasks";
    const finishedLooking =
      hasReenactment() &&
      ["manual", "paused", "completing", "completed", "archived", "exited"].includes(stage);
    if (finishedLooking) return "result";
    if (stage === "rule_review" && state.rules.length) return "rules";
    return "process";
  }

  function reconcile() {
    if (!state) return;
    if (loadError) loadError = null;
    const ids = (state.roles || []).map((item) => item.id);
    if (ids.length && !ids.includes(actor)) actor = ids[0];
    const rounds = state.trajectories || [];
    if (!rounds.some((item) => item.trajectory_id === selectedRound)) {
      selectedRound = rounds.length ? rounds[rounds.length - 1].trajectory_id : null;
    }
    const tabs = availableTabs();
    if (!tabs.some((tab) => tab.id === activeTab)) activeTab = defaultTab();
  }

  function stateUrl() {
    return `/api/state?actor=${encodeURIComponent(actor)}`;
  }

  async function api(path, options = {}) {
    let response;
    try {
      response = await fetch(path, {
        cache: "no-store",
        headers: { Accept: "application/json", ...(options.headers || {}) },
        ...options,
      });
    } catch (_error) {
      const error = new Error("无法连接本机后端；请确认服务仍在运行。");
      error.code = "NETWORK_UNAVAILABLE";
      throw error;
    }
    let body = null;
    try {
      body = await response.json();
    } catch (_error) {
      const error = new Error("后端返回了无法识别的响应。");
      error.code = "INVALID_RESPONSE";
      throw error;
    }
    if (!response.ok || !body || body.ok === false) {
      const detail = body && body.error ? body.error : {};
      const error = new Error(detail.message || `请求失败（${response.status}）`);
      error.code = detail.code || `HTTP_${response.status}`;
      throw error;
    }
    return body;
  }

  function setBusy(value) {
    busy = value;
    document.body.classList.toggle("busy", value);
  }

  function showToast(message, kind = "ok") {
    const toast = $("toast");
    toast.textContent = message;
    toast.className = `toast show${kind === "error" ? " error" : ""}`;
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => {
      toast.className = "toast";
    }, 3400);
  }

  async function loadState(options = {}) {
    if (!options.quiet) setBusy(true);
    try {
      const body = await api(stateUrl());
      state = body.view;
      reconcile();
      loadError = null;
      renderAll();
    } catch (error) {
      if (!options.quiet) {
        loadError = error;
        renderAll();
      }
    } finally {
      if (!options.quiet) setBusy(false);
    }
  }

  function afterAction(action) {
    if (action === "reset") {
      selectedRound = null;
      activeTab = null;
      return;
    }
    if (["re_enact"].includes(action)) activeTab = "result";
    if (["run_negotiation"].includes(action)) activeTab = "negotiation";
    if (["run_event"].includes(action)) activeTab = "process";
    if (["propose_rules", "approve_rule", "reject_rule", "edit_rule"].includes(action)) {
      activeTab = "rules";
    }
    if (["answer_clarification", "keep_unknown"].includes(action)) {
      activeTab = openTaskCount() > 0 ? "tasks" : "process";
    }
  }

  async function perform(action, payload, successMessage) {
    if (busy || !state) return false;
    setBusy(true);
    try {
      const body = await api("/api/action", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ actor, action, payload: payload || {} }),
      });
      state = body.view;
      afterAction(action);
      reconcile();
      setBusy(false);
      renderAll();
      const text =
        typeof successMessage === "function" ? successMessage(state) : successMessage;
      if (text) showToast(text);
      return true;
    } catch (error) {
      setBusy(false);
      showToast(error.message || "操作没有完成", "error");
      if (error.code !== "NETWORK_UNAVAILABLE") {
        try {
          const body = await api(stateUrl());
          state = body.view;
          reconcile();
          renderAll();
        } catch (_ignored) {
          /* Keep the last visible state; the toast explains the failure. */
        }
      }
      return false;
    }
  }

  function hasUnsavedDraft() {
    const fields = document.querySelectorAll(
      "#tab-content textarea, #tab-content input[type='text']",
    );
    return Array.from(fields).some((field) => field.value.trim().length > 0);
  }

  async function pollState() {
    if (!state || busy || document.hidden || hasUnsavedDraft()) return;
    if (document.querySelector("dialog[open]")) return;
    try {
      const body = await api(stateUrl());
      const next = body.view;
      if (
        next.room_id !== state.room_id ||
        next.revision !== state.revision ||
        next.actor !== state.actor ||
        (next.stage && next.stage.id) !== (state.stage && state.stage.id) ||
        JSON.stringify(next.lifecycle) !== JSON.stringify(state.lifecycle)
      ) {
        state = next;
        reconcile();
        renderAll();
      }
    } catch (_ignored) {
      /* A transient poll failure stays quiet; explicit actions show errors. */
    }
  }

  function renderAll() {
    if (!state) {
      renderUnavailable();
      refreshIcons();
      return;
    }
    renderChrome();
    renderStage();
    renderActionPanel();
    renderModeBar();
    renderTabs();
    renderTabContent();
    refreshIcons();
  }

  function renderUnavailable() {
    const message = loadError
      ? loadError.message
      : "正在读取房间状态。";
    $("lifecycle-badge").textContent = loadError ? "未连接" : "连接中";
    $("action-panel").dataset.tone = "waiting";
    $("action-panel").innerHTML = `
      <div class="action-main">
        <span class="action-icon">${icon(loadError ? "wifi-off" : "loader-circle")}</span>
        <div class="action-copy">
          <h3>${loadError ? "无法连接本机后端" : "正在载入演练状态"}</h3>
          <p>${esc(message)}</p>
        </div>
      </div>
      <div class="action-buttons">
        <button class="button primary" type="button" data-ui="retry">${icon("refresh-cw")}<span>重试</span></button>
      </div>`;
  }

  function renderChrome() {
    const role = currentRole();
    const roles = state.roles || [];
    $("role-switch").innerHTML = roles
      .map((item) => {
        const selected = item.id === actor;
        return `<button class="role-button${selected ? " active" : ""}" type="button" role="tab"
          aria-selected="${selected}" data-actor="${esc(item.id)}">${esc(item.name)}</button>`;
      })
      .join("");
    $("actor-avatar").textContent = initialOf(role.name);
    $("actor-name").textContent = role.name;
    $("actor-scope").textContent =
      mode === "experience"
        ? "只显示该角色的私人待办与公开过程"
        : "查看该角色可见的完整公开记录";

    const display = displayLifecycle();
    const badge = $("lifecycle-badge");
    badge.dataset.state = display;
    badge.textContent = LIFECYCLE_LABELS[display] || display;
    $("room-short").textContent = state.room_id;
    $("room-id").textContent = state.room_id;
    $("room-origin").textContent =
      "v13 持久化活动指针；本机重启后恢复此房间，旧房间历史继续保留。";

    const life = state.lifecycle || {};
    $("lifecycle-state").textContent = LIFECYCLE_LABELS[display] || display;
    let description = state.stage.description;
    if (life.lifecycle_reason) description += ` 记录原因：${life.lifecycle_reason}`;
    $("lifecycle-description").textContent = description;

    let voters = null;
    let positive = "";
    if (display === "paused") {
      voters = life.resume_votes || [];
      positive = "已同意恢复";
    } else if (state.stage.id === "completing") {
      voters = life.completion_votes || [];
      positive = "已确认完成";
    } else if (life.lifecycle_state === "draft") {
      voters = life.activation_votes || [];
      positive = "已同意启动";
    }
    const rows = [];
    if (voters) {
      for (const item of roles) {
        const voted = voters.includes(item.id);
        rows.push(
          `<div class="vote-row"><span>${esc(item.name)}</span><strong>${voted ? positive : "待决定"}</strong></div>`,
        );
      }
    }
    if (display === "completed") {
      for (const item of roles) {
        rows.push(
          `<div class="vote-row"><span>${esc(item.name)}</span><strong>已确认完成</strong></div>`,
        );
      }
    }
    $("lifecycle-votes").innerHTML = rows.join("");

    renderSteps();
  }

  function progressIndex() {
    const stage = state.stage.id;
    const explicit = {
      initiative: 0,
      declined: 0,
      ready_first: 1,
      clarify: 1,
      ready_negotiation: 2,
      ready_rules: 3,
      rule_review: 3,
      ready_reenact: 4,
      ready_second: 4,
      clarify_second: 4,
      manual: 5,
      exited: 5,
    };
    if (stage in explicit) return explicit[stage];
    if (hasReenactment()) return 5;
    if ((state.rules || []).some((rule) => rule.status === "confirmed")) return 4;
    if ((state.rules || []).length) return 3;
    if ((state.messages || []).length) return 2;
    if ((state.trajectories || []).length) return 1;
    return 0;
  }

  function renderSteps() {
    const labels = ["参加同意", "首次表达", "公开协商", "确认规则", "按规则重演", "查看结果"];
    const current = progressIndex();
    $("steps").innerHTML = labels
      .map((label, index) => {
        const cls = index < current ? "done" : index === current ? "active" : "";
        return `<li class="step ${cls}"${index === current ? ' aria-current="step"' : ""}>
          <span class="step-index">${index < current ? icon("check") : index + 1}</span><span>${label}</span></li>`;
      })
      .join("");
  }

  function renderStage() {
    const life = state.lifecycle || {};
    $("stage-kicker").textContent = `${life.lifecycle_state === "draft" ? "待启动" : LIFECYCLE_LABELS[displayLifecycle()] || "演练"} · 当前阶段`;
    $("stage-title").textContent = state.stage.label;
    $("stage-description").textContent = state.stage.description;
    $("metric-events").textContent = String((state.events || []).length);
    $("metric-rounds").textContent = String((state.trajectories || []).length);
    const rules = state.rules || [];
    const confirmed = rules.filter((rule) => rule.status === "confirmed").length;
    $("metric-rules").textContent = `${confirmed}/${rules.length}`;
    const openTopics = ((state.manual && state.manual.open_topics) || []).length;
    $("metric-open").textContent = String(
      openTopics + Number((state.counts && state.counts.open_clarifications_total) || 0),
    );
  }

  function buttonHtml(item) {
    const className = item.className || "button";
    if (!item.ui && !item.action) {
      return `<button class="${esc(className)}" type="button" disabled>${item.icon ? icon(item.icon) : ""}<span>${esc(item.label)}</span></button>`;
    }
    if (item.ui) {
      const extra = item.tab ? ` data-tab="${esc(item.tab)}"` : "";
      const request = item.requestId ? ` data-request="${esc(item.requestId)}"` : "";
      const disabled = item.disabled ? " disabled" : "";
      return `<button class="${esc(className)}" type="button" data-ui="${esc(item.ui)}"${extra}${request}${disabled}>${item.icon ? icon(item.icon) : ""}<span>${esc(item.label)}</span></button>`;
    }
    const payload = esc(JSON.stringify(item.payload || {}));
    const disabled = item.disabled ? " disabled" : "";
    return `<button class="${esc(className)}" type="button" data-action="${esc(item.action)}" data-payload="${payload}"${disabled}>${item.icon ? icon(item.icon) : ""}<span>${esc(item.label)}</span></button>`;
  }

  function lifecycleButtons(options = {}) {
    const life = state.lifecycle || {};
    const buttons = [];
    if (!isTerminal() && ["active"].includes(life.lifecycle_state) && state.stage.id !== "completing") {
      buttons.push({
        label: "暂停",
        icon: "pause",
        className: "button quiet-dark",
        ui: "pause",
      });
      if (!options.omitComplete) {
        buttons.push({
          label: "确认完成",
          icon: "badge-check",
          className: "button quiet-dark",
          ui: "complete",
        });
      }
    }
    buttons.push({
      label: "新建房间",
      icon: "refresh-cw",
      className: "button quiet-dark",
      ui: "reset",
    });
    return buttons;
  }

  function buildAction() {
    const stage = state.stage.id;
    const life = state.lifecycle || {};
    const roles = state.roles || [];
    const event = (state.events || [])[0] || null;
    const eventId = event ? event.event_id : "";

    if (stage === "declined") {
      return {
        tone: "declined",
        icon: "circle-slash-2",
        title: "本次演练没有启动",
        text: "至少一位本人没有同意参加。本次不会进入公开事件，旧记录仍然保留。",
        buttons: [{ label: "新建房间", icon: "refresh-cw", className: "button primary", ui: "reset" }],
      };
    }
    if (stage === "exited" || life.lifecycle_state === "exited") {
      const exit = state.exit || {};
      return {
        tone: "exited",
        icon: "log-out",
        title: "演练已退出",
        text: `${exit.actor ? `${actorName(exit.actor)}：` : ""}${exit.reason || "本次演练已停止继续操作。"} 历史与结果仍可查看。`,
        buttons: lifecycleButtons(),
      };
    }
    if (stage === "archived" || life.lifecycle_state === "archived") {
      return {
        tone: "archived",
        icon: "archive",
        title: "演练已归档",
        text: "当前房间只读保留。需要继续演练时，可创建一个全新的房间。",
        buttons: lifecycleButtons(),
      };
    }
    if (stage === "completed" || life.lifecycle_state === "completed") {
      return {
        tone: "completed",
        icon: "badge-check",
        title: "双方已确认本次演练完成",
        text: "结果与历史继续保留。归档后本次房间只读，不能再继续事件、协商或规则操作。",
        buttons: [
          { label: "归档本次演练", icon: "archive", className: "button primary", ui: "archive" },
          { label: "新建房间", icon: "refresh-cw", className: "button quiet-dark", ui: "reset" },
        ],
      };
    }
    if (life.lifecycle_state === "paused" || stage === "paused") {
      const voted = (life.resume_votes || []).includes(actor);
      if (voted) {
        return {
          tone: "paused",
          icon: "hourglass",
          title: "你已同意恢复，等待对方",
          text: "双方分别同意恢复后，演练会自动回到暂停前的阶段。",
          buttons: lifeButtonsForPaused(true),
        };
      }
      return {
        tone: "paused",
        icon: "pause",
        title: "演练已暂停，等待双方同意恢复",
        text: life.lifecycle_reason
          ? `暂停原因：${life.lifecycle_reason}`
          : "暂停期间不能继续事件、协商或规则动作。",
        buttons: [
          { label: "同意恢复", icon: "play", className: "button primary", action: "resume_protocol", payload: {} },
          { label: "新建房间", icon: "refresh-cw", className: "button quiet-dark", ui: "reset" },
        ],
      };
    }
    if (stage === "completing") {
      const voted = (life.completion_votes || []).includes(actor);
      if (voted) {
        return {
          tone: "completing",
          icon: "hourglass",
          title: "你已确认完成，等待对方独立确认",
          text: "双方都确认后，本次演练才会标记为已完成。",
          buttons: [
            { label: "等待对方确认", icon: "hourglass", className: "button primary", disabled: true },
            { label: "新建房间", icon: "refresh-cw", className: "button quiet-dark", ui: "reset" },
          ],
        };
      }
      return {
        tone: "completing",
        icon: "badge-check",
        title: "对方已确认完成",
        text: "只有你也独立认可本次模拟可以结束，才提交你的完成确认。",
        buttons: [
          { label: "确认完成", icon: "badge-check", className: "button primary", ui: "complete" },
          { label: "新建房间", icon: "refresh-cw", className: "button quiet-dark", ui: "reset" },
        ],
      };
    }

    if (stage === "initiative") {
      const accepted = (state.initiative && state.initiative.votes || []).some(
        (vote) => vote.actor === actor && vote.decision === "accept",
      );
      if (accepted) {
        return {
          tone: "waiting",
          icon: "hourglass",
          title: "你已同意参加，等待对方",
          text: "双方本人都同意后，才进入工作日晚间公共插线板事件。",
          buttons: [
            { label: "等待对方同意", icon: "hourglass", className: "button primary", disabled: true },
            { label: "新建房间", icon: "refresh-cw", className: "button quiet-dark", ui: "reset" },
          ],
        };
      }
      const initiative = state.initiative || {};
      return {
        tone: "action",
        icon: "handshake",
        title: initiative.title || "是否参加本次合成演练",
        text: `${initiative.reason || state.stage.description}${event ? ` 待演练事件：${event.title}。` : ""}`,
        buttons: [
          {
            label: "同意参加",
            icon: "check",
            className: "button primary",
            action: "decide_initiative",
            payload: { decision: "accept" },
          },
          {
            label: "暂不参加",
            icon: "x",
            className: "button quiet-dark",
            ui: "decline",
          },
          { label: "新建房间", icon: "refresh-cw", className: "button quiet-dark", ui: "reset" },
        ],
      };
    }

    const baseLifecycle = lifecycleButtons();
    if (stage === "ready_first" && event) {
      return {
        tone: "action",
        icon: "play",
        title: `开始事件：${event.title}`,
        text: "两位本人都已同意参加。先让许、陆两个合成 Agent 分别作首次表达。",
        buttons: [
          { label: "运行首次事件", icon: "play", className: "button primary", action: "run_event", payload: { event_id: eventId } },
          ...baseLifecycle,
        ],
      };
    }
    if (["clarify", "clarify_second"].includes(stage)) {
      const count = openTaskCount();
      if (count > 0) {
        return {
          tone: "waiting",
          icon: "message-circle-question",
          title: `你有 ${count} 项信息待补充`,
          text: "只需处理属于你的追问。可以回答，也可以明确保留未知；不会把未知当成已确认。",
          buttons: [
            { label: "处理我的补充", icon: "arrow-right", className: "button primary", ui: "tab", tab: "tasks" },
            ...baseLifecycle,
          ],
        };
      }
      return {
        tone: "waiting",
        icon: "hourglass",
        title: "等待对方本人补充",
        text: "当前信息缺口属于另一位本人的私人待办，你不需要替对方回答。",
        buttons: [
          { label: "等待对方", icon: "hourglass", className: "button primary", disabled: true },
          ...baseLifecycle,
        ],
      };
    }
    if (stage === "ready_negotiation" && event) {
      return {
        tone: "action",
        icon: "messages-square",
        title: "进入公开协商",
        text: "两位合成 Agent 将围绕当前事件公开表达顾虑、提议和回应，再由协调器整理为待审规则。",
        buttons: [
          { label: "开始公开协商", icon: "messages-square", className: "button primary", action: "run_negotiation", payload: { event_id: eventId } },
          ...baseLifecycle,
        ],
      };
    }
    if (stage === "ready_rules" && event) {
      return {
        tone: "action",
        icon: "file-plus-2",
        title: "形成规则草案",
        text: "公开协商已完成。协调器将依据公开表达拟写模拟规则，随后交由两位本人分别确认。",
        buttons: [
          { label: "生成待审规则", icon: "file-plus-2", className: "button primary", action: "propose_rules", payload: { event_id: eventId } },
          ...baseLifecycle,
        ],
      };
    }
    if (stage === "rule_review") {
      return {
        tone: "waiting",
        icon: "stamp",
        title: "规则等待真人确认",
        text: "每条规则都要得到双方本人分别批准。修改规则会生成新版本，并让旧版本上的批准失效。",
        buttons: [
          { label: "去确认规则", icon: "arrow-right", className: "button primary", ui: "tab", tab: "rules" },
          ...baseLifecycle,
        ],
      };
    }
    if (stage === "ready_reenact" && event) {
      const confirmedRules = (state.rules || [])
        .filter((rule) => rule.status === "confirmed")
        .map((rule) => `${rule.rule_id}@v${rule.current_version}`)
        .join("、");
      return {
        tone: "action",
        icon: "rotate-ccw",
        title: "按确认规则重演",
        text: `双方已确认 ${confirmedRules}。下一轮会按这个精确版本重演同一事件，不会临时改写规则。`,
        buttons: [
          { label: "重演同一事件", icon: "rotate-ccw", className: "button primary", action: "re_enact", payload: { event_id: eventId } },
          ...baseLifecycle,
        ],
      };
    }
    if (stage === "ready_second" && state.events && state.events[1]) {
      const second = state.events[1];
      return {
        tone: "action",
        icon: "play",
        title: `继续下一段事件：${second.title || second.event_id}`,
        text: "当前事件已按确认规则重演，可以继续运行已登记的下一段事件。",
        buttons: [
          { label: "运行下一段事件", icon: "play", className: "button primary", action: "run_event", payload: { event_id: second.event_id } },
          ...baseLifecycle,
        ],
      };
    }
    if (stage === "manual") {
      return {
        tone: hasReenactment() ? "action" : "waiting",
        icon: "clipboard-check",
        title: hasReenactment() ? "已按规则重演，可以核对结果" : "查看本次演练结果",
        text: "简明体验直接看模拟约定和仍待真人决定的事项；项目负责人可在详情层核对原句、依据和版本。",
        buttons: [
          { label: "查看结果", icon: "arrow-right", className: "button primary", ui: "tab", tab: "result" },
          ...baseLifecycle,
        ],
      };
    }
    return {
      tone: "waiting",
      icon: "info",
      title: state.stage.label,
      text: state.stage.description,
      buttons: baseLifecycle,
    };
  }

  function lifeButtonsForPaused(voted) {
    return [
      {
        label: voted ? "等待对方恢复" : "同意恢复",
        icon: voted ? "hourglass" : "play",
        className: "button primary",
        disabled: voted,
        ...(voted ? {} : { action: "resume_protocol", payload: {} }),
      },
      { label: "新建房间", icon: "refresh-cw", className: "button quiet-dark", ui: "reset" },
    ];
  }

  function renderActionPanel() {
    const panel = $("action-panel");
    if (!state) {
      renderUnavailable();
      return;
    }
    const action = buildAction();
    panel.dataset.tone = action.tone;
    panel.innerHTML = `
      <div class="action-main">
        <span class="action-icon">${icon(action.icon)}</span>
        <div class="action-copy">
          <p class="eyebrow">${mode === "experience" ? "现在可以做什么" : "当前阶段操作"}</p>
          <h3>${esc(action.title)}</h3>
          <p>${esc(action.text)}</p>
        </div>
      </div>
      <div class="action-buttons">${action.buttons.map(buttonHtml).join("")}</div>`;
  }

  function renderModeBar() {
    const container = $("view-mode");
    for (const button of container.querySelectorAll("[data-mode]")) {
      const selected = button.dataset.mode === mode;
      button.classList.toggle("active", selected);
      button.setAttribute("aria-selected", String(selected));
    }
    $("mode-note").textContent = MODE_NOTES[mode];
  }

  function tabCount(tabId) {
    if (!state) return "";
    if (tabId === "process" || tabId === "positions") return (state.trajectories || []).length;
    if (tabId === "negotiation" || tabId === "messages") return (state.messages || []).length;
    if (tabId === "rules") return (state.rules || []).length;
    if (tabId === "manual") return ((state.manual && state.manual.confirmed_rules) || []).length;
    if (tabId === "audit") return (state.audit || []).length;
    if (tabId === "tasks") return openTaskCount();
    return "";
  }

  function renderTabs() {
    const tabs = availableTabs();
    $("content-tabs").innerHTML = tabs
      .map((tab) => {
        const selected = tab.id === activeTab;
        const count = tabCount(tab.id);
        return `<button class="tab${selected ? " active" : ""}" type="button" role="tab"
          aria-selected="${selected}" data-tab="${esc(tab.id)}">${icon(tab.icon)}<span>${esc(tab.label)}</span>${
            count === "" ? "" : `<span class="tab-count">${esc(count)}</span>`
          }</button>`;
      })
      .join("");
  }

  function renderTabContent() {
    const container = $("tab-content");
    if (!state) {
      container.innerHTML = "";
      return;
    }
    const renderers = {
      process: renderProcess,
      negotiation: () => renderMessages(false),
      messages: () => renderMessages(true),
      rules: () => (mode === "owner" ? renderOwnerRules() : renderExperienceRules()),
      result: renderResult,
      tasks: renderTasks,
      positions: renderOwnerPositions,
      manual: renderOwnerManual,
      audit: renderOwnerAudit,
    };
    container.innerHTML = (renderers[activeTab] || renderProcess)();
  }

  function emptyPanel(title, text) {
    return `<div class="empty-panel"><strong>${esc(title)}</strong><span>${esc(text)}</span></div>`;
  }

  function renderProcess() {
    const rows = state.trajectories || [];
    if (!rows.length) {
      return emptyPanel(
        "还没有开始首次表达",
        "两位本人同意参加后，点击运行首次事件，许、陆两个合成 Agent 会分别公开表达。",
      );
    }
    const selected = rows.find((item) => item.trajectory_id === selectedRound) || rows[rows.length - 1];
    const responses = selected.responses || [];
    const roles = roleMap();
    const actual = selected.kind === "reenactment";
    const comparison = (state.comparisons || []).find((item) => item.after_id === selected.trajectory_id);
    const switcher = rows
      .map((trajectory) => {
        const active = trajectory.trajectory_id === selected.trajectory_id;
        const event = (state.events || []).find((item) => item.event_id === trajectory.event_id);
        return `<button class="round-choice${active ? " active" : ""}" type="button" data-round="${esc(trajectory.trajectory_id)}" aria-pressed="${active}">
          <span class="round-number">${esc(trajectory.round_number || "·")}</span>
          <span><strong>${esc(trajectoryKind(trajectory))}</strong><small>${esc(event ? event.title : trajectory.event_id)}</small></span>
        </button>`;
      })
      .join("");
    const compare = comparison
      ? `<div class="compare-strip" aria-label="重演前后对照">
          <div class="compare-half"><span>重演前 · 首次表达</span><strong>${esc(comparison.aligned_before)} 项立场已对齐，${esc(comparison.open_before)} 项需要沟通</strong></div>
          <div class="compare-arrow">${icon("arrow-right")}</div>
          <div class="compare-half after"><span>重演后 · 按确认规则</span><strong>${esc(comparison.aligned_after)} 项立场已对齐，${esc(comparison.open_after)} 项仍待沟通</strong></div>
        </div>`
      : "";
    const applied = selected.applied_rules || [];
    const versionLabel = applied.length
      ? `应用规则：${applied.map((rule) => `${rule.rule_id}@v${rule.version}`).join("、")}`
      : actual
        ? "按已确认规则重演"
        : "首轮尚未应用共同规则";
    const columns = responses
      .map((response) => {
        const name = roles.get(response.owner_id) || response.owner_id;
        const positions = (response.positions || [])
          .map((position) => {
            const evidence = position.evidence_refs || [];
            const ruleRefs = position.rule_refs || [];
            return `<div class="stance-item">
              <div class="stance-top"><strong>${esc(position.label || position.topic)}</strong><span class="badge ${esc(position.state)}">${esc(STATE_LABELS[position.state] || position.state)}</span></div>
              <p>${esc(position.statement)}</p>
              <small>${evidence.length ? `个人依据编号：${esc(evidence.join("、"))}` : "未引用个人依据编号"} · 立场：${esc(STANCE_LABELS[position.stance] || position.stance)}</small>
              ${ruleRefs.length ? `<small class="rule-use">引用规则版本：${esc(ruleRefs.join("、"))}</small>` : ""}
              ${position.follow_up ? `<small class="follow-up">追问：${esc(position.follow_up)}</small>` : ""}
            </div>`;
          })
          .join("");
        return `<div class="stance-column">
          <div class="stance-person"><span class="avatar">${esc(initialOf(name))}</span><strong>${esc(name)}</strong></div>
          ${positions || '<p class="section-foot">这一轮没有公开立场。</p>'}
        </div>`;
      })
      .join("");
    return `
      <div class="round-switcher" role="group" aria-label="选择过程轮次">${switcher}</div>
      ${compare}
      <article class="process-sheet">
        <header class="process-head">
          <div><p class="eyebrow">${actual ? "重演后的立场" : "各自的第一反应"}</p>
            <h3>${esc(actual ? "按共同规则再看同一件事" : "同一事件，两个人各自怎么说")}</h3>
            <p>${actual ? "这一轮不是新的承诺，而是展示双方确认的规则在该事件中如何应用。" : "先分别表达，不急着替对方下结论；有依据就标注，没有依据就保留未知。"}</p></div>
          <span class="rule-version">${esc(versionLabel)}</span>
        </header>
        <div class="stance-grid">${columns}</div>
      </article>
      <p class="process-footnote">过程来自许、陆离线合成夹具。左侧状态标签区分本人确认、有限推断、未知和确认规则的应用。</p>`;
  }

  function renderMessages(ownerMode) {
    const messages = state.messages || [];
    const intro = ownerMode
      ? `<div class="owner-strip"><strong>完整公开消息流</strong><span>以下保留每条公开表达的发言角色、类型、时间、回复关系和完整原文，不做摘要删减。</span></div>`
      : `<div class="section-lead"><p>这里只展示双方 Agent 可以公开听到的内容；私人追问不会出现在公开消息流里。</p></div>`;
    if (!messages.length) {
      return `${intro}${emptyPanel("还没有公开协商", "首次表达完成后，运行公开协商，两个合成 Agent 会依次表达顾虑、提议与回应。")}`;
    }
    const roles = roleMap();
    const feed = messages
      .map((message) => {
        const name = roles.get(message.sender_id) || message.sender_id;
        return `<article class="message-row">
          <span class="avatar">${esc(initialOf(name))}</span>
          <div>
            <div class="message-meta"><strong>${esc(name)}</strong>
              <span class="kind-tag ${esc(message.kind)}">${esc(MESSAGE_KIND_LABELS[message.kind] || message.kind)}</span>
              <small>第 ${esc(message.turn)} 回合${message.reply_to ? ` · 回应 ${esc(message.reply_to)}` : ""}${ownerMode ? ` · ${esc(message.message_id)} · ${esc(formatTime(message.created_at))}` : ""}</small></div>
            <p>${esc(message.text)}</p>
          </div>
        </article>`;
      })
      .join("");
    return `${intro}<div class="message-feed">${feed}</div>`;
  }

  function approvalRow(rule) {
    const decisions = currentDecisions(rule);
    return (state.roles || [])
      .map((role) => {
        const decision = decisions.get(role.id);
        const cls = decision ? decision.decision : "";
        const label = decision ? DECISION_LABELS[decision.decision] || decision.decision : "待确认";
        return `<span class="approval-box ${esc(cls)}"><strong>${esc(role.name)}</strong>${esc(label)}${
          decision && decision.note ? ` · ${esc(decision.note)}` : ""
        }</span>`;
      })
      .join("");
  }

  function renderExperienceRules() {
    const rules = state.rules || [];
    if (!rules.length) {
      return emptyPanel(
        "还没有规则草案",
        "公开协商完成后，点击生成待审规则；协调器只会依据已公开的表达和本人授权补充来拟写。",
      );
    }
    const canAct = canActOnRules();
    const cards = rules
      .map((rule) => {
        const version = currentVersion(rule);
        if (!version) return "";
        const decisions = currentDecisions(rule);
        const own = decisions.get(actor);
        const statusLabel = RULE_STATUS_LABELS[rule.status] || rule.status;
        let actions = "";
        if (canAct) {
          const buttons = [];
          if (!own || own.decision !== "approve") {
            buttons.push({
              label: own && own.decision === "reject" ? "改为批准" : "批准这条规则",
              icon: "check",
              className: "button primary",
              action: "approve_rule",
              payload: { rule_id: rule.rule_id, note: "" },
            });
          }
          buttons.push({
            label: "修改规则",
            icon: "pencil-line",
            className: "button",
            ui: "edit-rule",
            requestId: rule.rule_id,
          });
          if (!own || own.decision !== "reject") {
            buttons.push({
              label: own && own.decision === "approve" ? "改为驳回" : "驳回",
              icon: "x",
              className: "button quiet-dark",
              ui: "reject-rule",
              requestId: rule.rule_id,
            });
          }
          actions = `<div class="rule-actions">${buttons.map(buttonHtml).join("")}</div>`;
        }
        return `<article class="rule-item">
          <div class="rule-head">
            <div><h3>${esc(version.title)}</h3><span class="rule-id">${esc(rule.rule_id)} · 当前 v${esc(version.version)} · ${esc(version.created_by === actor ? "由你修改" : actorName(version.created_by))}</span></div>
            <span class="badge ${esc(rule.status)}">${esc(statusLabel)}</span>
          </div>
          <p class="rule-summary">${esc(version.text)}</p>
          <div class="approval-row">${approvalRow(rule)}</div>
          <p class="rule-version-note">${esc(version.rationale || "暂无修改说明")}</p>
          ${actions}
        </article>`;
      })
      .join("");
    const note = canAct
      ? `<div class="owner-strip"><strong>当前角色：${esc(currentRole().name)}</strong><span>批准或驳回只会记录你本人的决定。任何修改都会生成新版本，新版本需要双方重新确认；旧批准仍保留在负责人详情的历史中。</span></div>`
      : `<p class="section-foot">规则确认后可在重演中查看实际应用；完整版本历史与批准记录位于负责人详情。</p>`;
    return `${note}${cards}`;
  }

  function resultSectionRules(manual) {
    const confirmed = manual.confirmed_rules || [];
    return confirmed
      .map((rule, index) => `<li class="result-row">
        <span>${index + 1}</span>
        <div><strong>${esc(rule.title)}</strong>
          <small>${esc(rule.rule_id)}@v${esc(rule.version)} · ${rule.status === "simulation_only" ? "仅用于模拟" : esc(rule.status)}</small>
          <p>${esc(rule.text)}</p></div>
      </li>`)
      .join("");
  }

  function resultAttentionItems(manual) {
    const items = [];
    for (const topic of manual.open_topics || []) {
      items.push(`<li class="result-row"><span>!</span><div><strong>仍需沟通：${esc(topic.label || topic.topic)}</strong><p>${esc(topic.prompt || "双方尚未形成一致理解，需要真人继续沟通。")}</p></div></li>`);
    }
    for (const rule of manual.pending_rules || []) {
      items.push(`<li class="result-row"><span>!</span><div><strong>尚未确认的规则：${esc(rule.title)}</strong><small>${esc(rule.rule_id)}@v${esc(rule.version)} · ${esc(RULE_STATUS_LABELS[rule.status] || rule.status)}</small><p>还没有得到双方批准，不计入模拟中已确认的安排。</p></div></li>`);
    }
    if (manual.pending_clarifications) {
      items.push(`<li class="result-row"><span>?</span><div><strong>仍有 ${esc(manual.pending_clarifications)} 项信息缺口</strong><p>需要本人补充，或明确保留为未知。</p></div></li>`);
    }
    items.push(`<li class="result-row"><span>i</span><div><strong>现实中的开始时间与边界</strong><p>是否把任何条款带入现实沟通、何时开始以及如何调整，由两位真人另行决定，Agent 不替本人答应。</p></div></li>`);
    return items.join("");
  }

  function renderResult() {
    const manual = state.manual || {};
    const confirmed = manual.confirmed_rules || [];
    if (!confirmed.length) {
      const pendingRules = (state.rules || []).length;
      const openClarifications = Number((state.counts && state.counts.open_clarifications_total) || 0);
      const detail = pendingRules
        ? `当前有 ${pendingRules} 条规则草案尚未获得双方确认。完成确认并按规则重演后，这里会显示可用于真人讨论的模拟约定。`
        : openClarifications
          ? `当前有 ${openClarifications} 项信息需要本人补充。完成公开协商、规则确认和重演后，这里会显示模拟结果。`
          : "完成首次表达、公开协商、规则确认并按规则重演后，这里会把模拟约定和仍待真人决定的事项汇总在一起。";
      return emptyPanel("还没有可交付的模拟结果", detail);
    }
    const reenacted = hasReenactment();
    const openCount = (manual.open_topics || []).length + Number(manual.pending_clarifications || 0);
    const pendingRuleCount = (manual.pending_rules || []).length;
    const headline = reenacted
      ? `已形成 ${confirmed.length} 条可参考的模拟约定`
      : `已确认 ${confirmed.length} 条规则，等待按规则重演`;
    const lead = reenacted
      ? openCount === 0 && pendingRuleCount === 0
        ? "当前确认版本的规则已经实际用于同一事件；没有书面记录的开放主题。是否带入现实仍由两位真人决定。"
        : "当前确认版本的规则已经实际用于同一事件；下面同时列出仍未确认或仍待沟通的部分。"
      : "规则已经得到双方批准，但还没有在本事件中重演。先重演，才能看到它实际如何作用于两个人的判断。";
    const handoff = (manual.reality_handoff || [])
      .map((item) => `<li>${esc(item)}</li>`)
      .join("");
    const exit = manual.exit
      ? `<li>退出方式：${esc(manual.exit)}</li>`
      : "";
    const pendingNote = (manual.pending_profile_candidates || 0) > 0
      ? `<p class="section-foot">另有 ${esc(manual.pending_profile_candidates)} 条画像候选等待本人逐条审核；未批准前不会进入画像。</p>`
      : "";
    return `
      <section class="result-band">
        <div><p class="eyebrow">${reenacted ? "模拟演练结果 · 当前确认版本" : "规则确认结果 · 尚未重演"}</p>
          <h3>${esc(headline)}</h3><p>${esc(lead)}</p></div>
        <button class="button" type="button" data-ui="tab" data-tab="${reenacted ? "process" : "rules"}">${icon(reenacted ? "list-tree" : "scroll-text")}<span>${reenacted ? "看过程对照" : "看规则确认"}</span></button>
      </section>
      <div class="result-grid">
        <section class="result-section">
          <div class="result-head"><span>${icon("check")}</span><h3>模拟中已确认</h3></div>
          <ol class="result-list">${resultSectionRules(manual)}</ol>
          ${pendingNote}
        </section>
        <section class="result-section attention">
          <div class="result-head"><span>${icon("flag")}</span><h3>仍待真人决定</h3></div>
          <ul class="result-list">${resultAttentionItems(manual)}</ul>
        </section>
      </div>
      <details class="handoff-band" open>
        <summary>现实交接边界：Agent 不替真人承诺</summary>
        <ul>${handoff}${exit}</ul>
      </details>
      <p class="section-foot">结果只对应当前确认的规则版本。修改规则会生成新版本，并要求双方重新确认和重演。</p>`;
  }

  function renderTasks() {
    const tasks = state.my_clarifications || [];
    const role = currentRole();
    const open = tasks.filter((item) => item.status === "open");
    const done = tasks.filter((item) => item.status !== "open");
    const intro = `<div class="owner-strip"><strong>${esc(role.name)} 的私人待办</strong><span>只有你本人能看到并处理这些追问，对方看不到你的私人回答。回答默认不进入长期画像；只有勾选并审核后才会形成画像候选。</span></div>`;
    if (!tasks.length) {
      return `${intro}${emptyPanel("当前没有属于你的追问", "如果另一位本人有信息缺口，应由对方在自己的角色视角里处理。")}`;
    }
    const openHtml = open
      .map((item) => `<article class="task-item" data-task="${esc(item.request_id)}">
        <p class="eyebrow">待补充 · ${esc(item.label || item.topic || "当前事件")}</p>
        <h4 class="task-question">${esc(item.question || "请补充当前事件中尚未确认的信息。")}</h4>
        <textarea rows="3" maxlength="1000" data-task-answer placeholder="用你自己的话回答；不清楚可以保留未知"></textarea>
        <div class="check-row">
          <label class="check-label"><input type="checkbox" data-task-use><span>允许本轮模拟使用这条回答</span></label>
          <label class="check-label"><input type="checkbox" data-task-profile><span>希望形成待审的画像候选</span></label>
        </div>
        <div class="rule-actions">
          <button class="button primary" type="button" data-ui="task-answer" data-request="${esc(item.request_id)}">${icon("send")}<span>提交回答</span></button>
          <button class="button quiet-dark" type="button" data-ui="task-unknown" data-request="${esc(item.request_id)}">${icon("circle-help")}<span>保留未知</span></button>
        </div>
      </article>`)
      .join("");
    const doneHtml = done
      .map((item) => {
        const kept = item.status === "kept_unknown" || !item.reply;
        return `<article class="task-item">
          <p class="eyebrow">${kept ? "已保留未知" : "已回答"}</p>
          <h4 class="task-question">${esc(item.question || item.label || item.topic)}</h4>
          <p class="section-foot">${kept ? "没有把未知当成确认事实；演练会在其余信息范围内继续。" : `你的回答：${esc(item.reply)} ${item.use_in_simulation ? "（已允许本轮模拟使用）" : "（未允许本轮模拟使用）"}`}</p>
        </article>`;
      })
      .join("");
    return `${intro}${open.length ? `<div class="task-list">${openHtml}</div>` : emptyPanel("你的追问已处理完", "可以回到过程页等待另一位本人；如果双方都已完成，下一步动作会显示在上方。")}${done.length ? `<h3 class="owner-round">已处理记录</h3><div class="task-list">${doneHtml}</div>` : ""}`;
  }

  function ownerStrip() {
    const role = currentRole();
    return `<div class="owner-strip"><strong>负责人核对层 · 当前为 ${esc(role.name)} 视角</strong><span>以下为当前房间的完整公开记录：保留判断原句、依据编号、规则版本与批准历史；不展示另一位本人的私人待办或未公开资料。</span></div>`;
  }

  function renderOwnerPositions() {
    const rows = state.trajectories || [];
    if (!rows.length) return `${ownerStrip()}${emptyPanel("还没有判断记录", "运行首次事件后，这里会出现每个合成 Agent 的完整结构化判断。")}`;
    const roles = roleMap();
    const rounds = rows
      .map((trajectory) => {
        const event = (state.events || []).find((item) => item.event_id === trajectory.event_id);
        const columns = (trajectory.responses || [])
          .map((response) => {
            const name = roles.get(response.owner_id) || response.owner_id;
            const positions = (response.positions || [])
              .map((position) => {
                const evidence = position.evidence_refs || [];
                const ruleRefs = position.rule_refs || [];
                return `<div class="owner-position">
                  <div class="stance-top"><strong>${esc(position.label || position.topic)}</strong><span class="badge ${esc(position.state)}">${esc(STATE_LABELS[position.state] || position.state)}</span></div>
                  <p>${esc(position.statement)}</p>
                  <span class="evidence-code">字段：topic=${esc(position.topic)} · stance=${esc(position.stance)}（${esc(STANCE_LABELS[position.stance] || position.stance)}） · state=${esc(position.state)}</span>
                  <span class="evidence-code">依据编号：${evidence.length ? esc(evidence.join("、")) : "无"} · 规则引用：${ruleRefs.length ? esc(ruleRefs.join("、")) : "无"}</span>
                  ${ruleRefs.length ? `<div class="owner-rule">该立场引用确认规则版本 ${esc(ruleRefs.join("、"))}；不是新的现实承诺。</div>` : ""}
                  ${position.follow_up ? `<details><summary>查看追问原文</summary><p>${esc(position.follow_up)}</p></details>` : ""}
                </div>`;
              })
              .join("");
            return `<div class="owner-column"><div class="stance-person"><span class="avatar">${esc(initialOf(name))}</span><strong>${esc(name)}</strong></div>${positions || '<p class="section-foot">没有结构化立场。</p>'}</div>`;
          })
          .join("");
        const applied = (trajectory.applied_rules || [])
          .map((rule) => `${rule.rule_id}@v${rule.version}「${rule.title}」`)
          .join("、");
        return `<section class="owner-round">
          <h3>第 ${esc(trajectory.round_number || "·")} 轮 · ${esc(trajectoryKind(trajectory))} · ${esc(event ? event.title : trajectory.event_id)}</h3>
          <p class="section-foot">${esc(trajectory.trajectory_id)} · ${esc(trajectory.kind)} · ${esc(formatTime(trajectory.created_at))} · 应用规则：${esc(applied || "无")}</p>
          <div class="owner-grid">${columns}</div>
        </section>`;
      })
      .join("");
    return `${ownerStrip()}${rounds}`;
  }

  function renderOwnerRules() {
    const rules = state.rules || [];
    if (!rules.length) return `${ownerStrip()}${emptyPanel("还没有规则版本", "生成草案后，这里会保留每次修改形成的版本以及所有批准、驳回历史。")}`;
    const roles = roleMap();
    const cards = rules
      .map((rule) => {
        const versions = (rule.versions || [])
          .map((version) => {
            const current = version.version === rule.current_version;
            return `<div class="version-item">
              <div class="version-head"><strong>v${esc(version.version)}${current ? " · 当前版本" : " · 历史版本"}</strong><span class="rule-id">${esc(version.created_by === "evidence-coordinator" ? "证据协调器" : actorName(version.created_by))} · ${esc(formatTime(version.created_at))}</span></div>
              <h4>${esc(version.title)}</h4>
              <p class="rule-text">${esc(version.text)}</p>
              <p class="rule-version-note">版本说明：${esc(version.rationale || "无")}</p>
            </div>`;
          })
          .join("");
        const history = (rule.approval_history || []).length
          ? `<ul class="approval-history">${(rule.approval_history || [])
              .map((item) => `<li>v${esc(item.version)} · ${esc(roles.get(item.actor) || item.actor)} · ${esc(DECISION_LABELS[item.decision] || item.decision)}${item.note ? `：“${esc(item.note)}”` : "（未填写备注）"} · ${esc(formatTime(item.at))}</li>`)
              .join("")}</ul>`
          : `<p class="rule-version-note">尚无本人批准或驳回记录。</p>`;
        return `<article class="rule-item">
          <div class="rule-head"><div><h3>${esc((currentVersion(rule) || {}).title || rule.rule_id)}</h3><span class="rule-id">${esc(rule.rule_id)} · topic=${esc(rule.topic)} · 当前 v${esc(rule.current_version)}</span></div><span class="badge ${esc(rule.status)}">${esc(RULE_STATUS_LABELS[rule.status] || rule.status)}</span></div>
          <h4>全部版本（${(rule.versions || []).length}）</h4>
          ${versions}
          <h4>approval_history · 全部本人操作（${(rule.approval_history || []).length}）</h4>
          ${history}
        </article>`;
      })
      .join("");
    return `${ownerStrip()}${cards}`;
  }

  function structuredValue(value) {
    if (value === null || value === undefined) return "无";
    if (typeof value === "string") return value;
    if (typeof value === "number" || typeof value === "boolean") return String(value);
    return JSON.stringify(value, null, 2);
  }

  function renderOwnerManual() {
    const manual = state.manual || {};
    const confirmed = manual.confirmed_rules || [];
    const pending = manual.pending_rules || [];
    const openTopics = manual.open_topics || [];
    const structuredOpen = manual.structured_open_items || [];
    const sessions = manual.structured_sessions || [];
    const confirmedHtml = confirmed.length
      ? confirmed.map((rule) => `<div class="version-item"><div class="version-head"><strong>${esc(rule.title)}</strong><span class="rule-id">${esc(rule.rule_id)}@v${esc(rule.version)} · ${esc(rule.status)}</span></div><p class="rule-text">${esc(rule.text)}</p></div>`).join("")
      : '<p class="section-foot">没有已确认规则。</p>';
    const pendingHtml = pending.length
      ? pending.map((rule) => `<div class="version-item"><div class="version-head"><strong>${esc(rule.title)}</strong><span class="badge ${esc(rule.status)}">${esc(RULE_STATUS_LABELS[rule.status] || rule.status)}</span></div><p class="rule-id">${esc(rule.rule_id)}@v${esc(rule.version)} · topic=${esc(rule.topic)}</p></div>`).join("")
      : '<p class="section-foot">没有待确认规则。</p>';
    const openHtml = openTopics.length
      ? openTopics.map((topic) => `<div class="version-item"><strong>${esc(topic.label || topic.topic)}</strong><p>${esc(topic.prompt)}</p><p class="rule-id">topic=${esc(topic.topic)}</p></div>`).join("")
      : '<p class="section-foot">没有书面记录的开放主题。</p>';
    const sessionsHtml = sessions.length
      ? sessions.map((item) => `<div class="version-item"><strong>${esc(item.event_id)}</strong><p class="rule-version-note">status=${esc(item.status)} · stop_reason=${esc(item.stop_reason)} · expressions=${esc(item.expressions)}</p></div>`).join("")
      : '<p class="section-foot">没有结构化会话记录。</p>';
    const structuredOpenHtml = structuredOpen.length
      ? `<p class="rule-text">${esc(structuredValue(structuredOpen))}</p>`
      : '<p class="section-foot">没有结构化开放事项。</p>';
    const handoff = (manual.reality_handoff || []).map((item) => `<li>${esc(item)}</li>`).join("");
    return `${ownerStrip()}
      <div class="owner-strip"><strong>说明书元数据</strong><span>manual_schema=${esc(manual.manual_schema)} · simulation_only=${esc(manual.simulation_only)} · participants=${esc((manual.participants || []).join("、"))} · pending_clarifications=${esc(manual.pending_clarifications)} · pending_profile_candidates=${esc(manual.pending_profile_candidates)}</span></div>
      <article class="rule-item"><h3>confirmed_rules · 已确认规则</h3>${confirmedHtml}</article>
      <article class="rule-item"><h3>pending_rules · 待确认规则</h3>${pendingHtml}</article>
      <article class="rule-item"><h3>open_topics · 仍开放主题</h3>${openHtml}</article>
      <article class="rule-item"><h3>structured_sessions · 结构化会话</h3>${sessionsHtml}</article>
      <article class="rule-item"><h3>structured_open_items · 结构化开放项</h3>${structuredOpenHtml}</article>
      <details class="handoff-band" open><summary>reality_handoff · 现实交接边界</summary><ul>${handoff}<li>退出方式：${esc(manual.exit)}</li></ul></details>`;
  }

  function renderOwnerAudit() {
    const rows = state.audit || [];
    if (!rows.length) return `${ownerStrip()}${emptyPanel("还没有操作记录", "房间里的登记、表达、规则和生命周期动作会按顺序记录在这里。")}`;
    const feed = rows
      .map((item) => `<li class="audit-row"><span class="audit-number">${esc(item.sequence)}</span><div><p>${esc(actorName(item.actor))} · ${esc(item.detail)}</p><small>${esc(item.event_type)} · ${esc(item.actor)} · ${esc(formatTime(item.at))}</small></div></li>`)
      .join("");
    return `${ownerStrip()}<ol class="audit-feed">${feed}</ol>`;
  }

  function openDialog(id) {
    const dialog = $(id);
    if (dialog && !dialog.open) dialog.showModal();
  }

  function closeDialog(id) {
    const dialog = $(id);
    if (dialog && dialog.open) dialog.close();
  }

  function openConfirm(config) {
    $("confirm-eyebrow").textContent = config.eyebrow || "确认操作";
    $("confirm-title").textContent = config.title;
    $("confirm-description").textContent = config.description;
    const submit = $("confirm-submit");
    submit.className = `button ${config.tone || "primary"}`;
    submit.innerHTML = `${icon(config.icon || "check")}<span>${esc(config.label || "确认")}</span>`;
    confirmHandler = config.onConfirm;
    openDialog("confirm-dialog");
    refreshIcons();
  }

  function resetSelection() {
    selectedRound = null;
    activeTab = null;
  }

  function requestReset() {
    openConfirm({
      eyebrow: "新建房间",
      title: "创建新房间并设为活动房间？",
      description:
        "将创建一个全新的许、陆合成房间，并把它设为当前活动房间。当前房间的历史不会删除，但活动指针会移到新房间。",
      label: "创建并进入新房间",
      icon: "refresh-cw",
      onConfirm: async () => {
        await perform("reset", {}, (view) => `已创建新房间：${view.room_id}`);
      },
    });
  }

  function requestSimple(action, payload, config) {
    openConfirm({
      ...config,
      onConfirm: async () => {
        await perform(action, payload, config.success);
      },
    });
  }

  function openEditRule(ruleId) {
    const rule = (state.rules || []).find((item) => item.rule_id === ruleId);
    const version = rule ? currentVersion(rule) : null;
    if (!version) return;
    $("edit-rule-id").value = ruleId;
    $("edit-rule-title").value = version.title || "";
    $("edit-rule-text").value = version.text || "";
    $("edit-rule-rationale").value = "";
    openDialog("edit-dialog");
  }

  async function handleUi(target) {
    const ui = target.dataset.ui;
    if (ui === "retry") {
      await loadState();
      return;
    }
    if (ui === "tab") {
      activeTab = target.dataset.tab;
      reconcile();
      renderAll();
      return;
    }
    if (ui === "pause") {
      $("pause-reason").value = "";
      openDialog("pause-dialog");
      return;
    }
    if (ui === "reset") {
      requestReset();
      return;
    }
    if (ui === "complete") {
      requestSimple("complete_protocol", {}, {
        eyebrow: "确认完成",
        title: "你认为本次模拟可以结束了吗？",
        description:
          "提交后记录你本人的完成确认；只有双方都确认，演练才会结束并保留当前结果与历史。",
        label: "提交我的完成确认",
        icon: "badge-check",
        success: "已记录你的完成确认",
      });
      return;
    }
    if (ui === "archive") {
      requestSimple("archive_protocol", {}, {
        eyebrow: "归档演练",
        title: "归档当前已完成的房间？",
        description:
          "归档后房间保持只读，不能再继续事件、协商、规则修改或重演；历史与结果仍然保留，可创建新房间继续演练。",
        label: "确认归档",
        icon: "archive",
        success: "本次演练已归档",
      });
      return;
    }
    if (ui === "decline") {
      requestSimple("decide_initiative", { decision: "decline" }, {
        eyebrow: "暂不参加",
        title: "明确表示本次不参加？",
        description:
          "这会让本次合成演练停止启动，不会进入公开事件。房间历史仍保留，之后可创建新房间。",
        label: "确认暂不参加",
        icon: "x",
        tone: "danger",
        success: "已记录：本次不参加",
      });
      return;
    }
    if (ui === "edit-rule") {
      openEditRule(target.dataset.request);
      return;
    }
    if (ui === "reject-rule") {
      const ruleId = target.dataset.request;
      requestSimple("reject_rule", { rule_id: ruleId, note: "" }, {
        eyebrow: "驳回当前规则版本",
        title: "驳回这条规则当前版本？",
        description:
          "驳回只代表你本人不同意当前版本，不会删除规则或其他人的记录。双方可继续修改成新版本并重新确认。",
        label: "确认驳回",
        icon: "x",
        tone: "danger",
        success: "已记录你的驳回",
      });
      return;
    }
    if (ui === "task-answer") {
      const task = target.closest("[data-task]");
      if (!task) return;
      const textarea = task.querySelector("[data-task-answer]");
      const text = textarea ? textarea.value.trim() : "";
      if (!text) {
        showToast("请先填写你的回答，或选择保留未知。", "error");
        if (textarea) textarea.focus();
        return;
      }
      const use = Boolean(task.querySelector("[data-task-use]")?.checked);
      const profile = Boolean(task.querySelector("[data-task-profile]")?.checked);
      await perform(
        "answer_clarification",
        {
          request_id: target.dataset.request,
          text,
          use_in_simulation: use,
          propose_profile_update: profile,
        },
        "你的回答已记录",
      );
      return;
    }
    if (ui === "task-unknown") {
      requestSimple("keep_unknown", { request_id: target.dataset.request, note: "" }, {
        eyebrow: "保留未知",
        title: "这一项暂时保留为未知？",
        description:
          "不会把未知当作已确认事实或推断。演练会在其余已确认信息范围内继续，之后需要时仍可再沟通。",
        label: "确认保留未知",
        icon: "circle-help",
        success: "已保留为未知",
      });
    }
  }

  document.addEventListener("click", async (event) => {
    const target = event.target.closest("button");
    if (!target || target.disabled || busy) return;

    const closer = target.closest("[data-close-dialog]");
    if (closer) {
      const id = closer.dataset.closeDialog;
      if (id === "confirm-dialog") confirmHandler = null;
      closeDialog(id);
      return;
    }
    if (target.dataset.actor) {
      const next = target.dataset.actor;
      if (!ACTORS.includes(next) || next === actor) return;
      actor = next;
      const url = new URL(window.location.href);
      url.searchParams.set("actor", actor);
      window.history.replaceState(null, "", url);
      resetSelection();
      await loadState();
      return;
    }
    if (target.dataset.mode) {
      if (!MODES.includes(target.dataset.mode) || target.dataset.mode === mode) return;
      mode = target.dataset.mode;
      sessionStorage.setItem("fitting-room-v14-mode", mode);
      activeTab = null;
      reconcile();
      renderAll();
      return;
    }
    if (target.dataset.tab) {
      activeTab = target.dataset.tab;
      reconcile();
      renderAll();
      return;
    }
    if (target.dataset.round) {
      selectedRound = target.dataset.round;
      renderAll();
      return;
    }
    if (target.dataset.action) {
      let payload = {};
      try {
        payload = JSON.parse(target.dataset.payload || "{}");
      } catch (_error) {
        showToast("动作参数无法识别", "error");
        return;
      }
      const messages = {
        decide_initiative: "已提交参加同意",
        run_event: "首次事件已运行",
        run_negotiation: "公开协商已完成",
        propose_rules: "规则草案已生成，等待双方确认",
        approve_rule: "已记录你的批准",
        re_enact: "已按确认规则重演",
        resume_protocol: "已记录你的恢复同意",
      };
      await perform(target.dataset.action, payload, messages[target.dataset.action] || "已完成");
      return;
    }
    if (target.dataset.ui) await handleUi(target);
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      for (const id of ["confirm-dialog", "edit-dialog", "pause-dialog", "exit-dialog"]) {
        const dialog = $(id);
        if (dialog && dialog.open) {
          if (id === "confirm-dialog") confirmHandler = null;
          dialog.close();
        }
      }
    }
  });

  $("pause-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy) return;
    const reason = $("pause-reason").value.trim();
    closeDialog("pause-dialog");
    await perform("pause_protocol", { reason }, "演练已暂停，等待双方分别同意恢复");
  });

  $("exit-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy) return;
    const reason = $("exit-reason").value.trim();
    if (!reason) {
      showToast("请填写退出原因，便于留下清楚的记录。", "error");
      $("exit-reason").focus();
      return;
    }
    closeDialog("exit-dialog");
    const ok = await perform("request_exit", { reason }, "已记录退出，后续不能继续操作");
    if (ok) $("exit-reason").value = "";
  });

  $("edit-rule-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy) return;
    const ruleId = $("edit-rule-id").value;
    const title = $("edit-rule-title").value.trim();
    const text = $("edit-rule-text").value.trim();
    const rationale = $("edit-rule-rationale").value.trim();
    if (!title || !text) {
      showToast("规则标题和正文都不能为空。", "error");
      return;
    }
    const ok = await perform(
      "edit_rule",
      { rule_id: ruleId, title, text, rationale },
      (view) => {
        const rule = (view.rules || []).find((item) => item.rule_id === ruleId);
        return rule ? `已保存为 v${rule.current_version}；旧批准已失效，需双方重新确认` : "规则已保存为新版本";
      },
    );
    if (ok) closeDialog("edit-dialog");
  });

  $("confirm-form").addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy) return;
    const handler = confirmHandler;
    confirmHandler = null;
    closeDialog("confirm-dialog");
    if (handler) await handler();
  });

  $("confirm-dialog").addEventListener("close", () => {
    confirmHandler = null;
  });

  for (const id of ["pause-dialog", "exit-dialog", "edit-dialog"]) {
    $(id).addEventListener("click", (event) => {
      if (event.target === $(id)) closeDialog(id);
    });
  }
  $("confirm-dialog").addEventListener("click", (event) => {
    if (event.target === $("confirm-dialog")) {
      confirmHandler = null;
      closeDialog("confirm-dialog");
    }
  });

  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) pollState();
  });
  window.setInterval(pollState, 3500);

  reconcile();
  renderAll();
  loadState();
})();
