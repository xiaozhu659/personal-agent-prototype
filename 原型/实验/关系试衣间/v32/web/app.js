/* v32 read-only workbench for owner-reviewed real v31 expression evidence. */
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
  const icon = (name) =>
    `<i data-lucide="${esc(name)}" aria-hidden="true"></i>`;

  const BRANCH_PRESETS = {
    tang_high_cooperation: {
      label: "提高唐遥的公平与配合倾向",
      effect: "从该节点之后提高公平与配合，观察是否提出有边界的备选。",
      changes: [
        {
          actor_id: "synthetic-tang",
          traits: { fairness: 0.85, generosity: 0.85 },
        },
      ],
    },
    tang_low_cooperation: {
      label: "降低唐遥的公平与配合倾向",
      effect: "从该节点之后降低配合倾向，观察安排与开放事项怎样变化。",
      changes: [
        {
          actor_id: "synthetic-tang",
          traits: { fairness: 0.05, generosity: 0.05 },
        },
      ],
    },
    tang_high_structure: {
      label: "提高唐遥的规划与条理倾向",
      effect: "从该节点之后提高规划与条理，观察是否主动调整自己的任务。",
      changes: [
        {
          actor_id: "synthetic-tang",
          traits: { order: 0.95, planning: 0.95 },
        },
      ],
    },
    shen_low_initiative: {
      label: "降低沈宁的安静敏感与主动倾向",
      effect: "从该节点之后降低安静敏感与主动提出，观察哪些议题不再出现。",
      changes: [
        {
          actor_id: "synthetic-shen",
          traits: { quiet_sensitivity: 0.12, initiative: 0.1 },
        },
      ],
    },
  };
  const TRAIT_LABELS = {
    fairness: "公平",
    generosity: "配合",
    order: "条理",
    planning: "规划",
    quiet_sensitivity: "安静敏感",
    initiative: "主动",
  };
  const ACTOR_LABELS = {
    "synthetic-shen": "沈宁",
    "synthetic-tang": "唐遥",
  };
  const SCENARIO_LABELS = {
    "discussion-delay-40": "线上讨论延后 40 分钟",
    "rehearsal-delay-80": "排练改线上并延后",
    "peer-feedback-short-20": "互评缩短为 20 分钟",
    "defense-rehearsal-delay-70": "个人预演延后 · 高优先级",
  };

  let savedRuns = [];
  let activeRunId = null;
  let currentRun = null;
  let comparisonSource = null;
  let mode = "simple";
  let busy = false;
  let branchNode = null;
  let replayTimer = null;
  let replayIndex = 0;
  let replayPlaying = false;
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
        (payload.error && payload.error.message) ||
          `请求失败（${response.status}）`,
      );
    }
    return payload;
  }

  function setBusy(value) {
    busy = value;
    $("refresh-runs").disabled = busy;
    document.querySelectorAll(".branch-from-node").forEach((button) => {
      button.disabled = busy;
    });
  }

  function formatTime(value) {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return "";
    return date.toLocaleString("zh-CN", {
      month: "numeric",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    });
  }

  function summarizeRun(run) {
    const result = run.result;
    const stats = result.stats;
    const presentation = run.natural_presentation;
    const parent = run.parent || null;
    return {
      days: Number(stats.planned_days),
      hours: Number(stats.simulated_hours),
      actions: Number(presentation.action_count),
      bubbles: Number(presentation.by_mode.dialogue),
      hostRecords: Number(presentation.by_mode.host_record),
      open: result.open_items.length,
      pending: result.pending_human_decisions.length,
      arrangements: stats.simulated_arrangements.length,
      parent,
      scenario:
        SCENARIO_LABELS[run.config.proactive_scenario] ||
        run.config.proactive_scenario,
      seed: run.config.seed,
    };
  }

  function renderSavedRuns() {
    const container = $("saved-runs");
    if (!savedRuns.length) {
      container.innerHTML = '<p class="saved-empty">还没有保存记录</p>';
      return;
    }
    container.innerHTML = savedRuns
      .map((item) => {
        const isBranch = item.kind === "branch";
        const kind = item.trajectory_label || (isBranch ? "分支" : "根轨迹");
        const from = isBranch ? ` · 自 ${esc(item.branch_from_node_id || "")}` : "";
        const subtitle = `${esc(item.scenario_label)} · ${item.actions} 行动 · ${item.bubbles} 条真实气泡`;
        return `
          <button class="saved-item ${isBranch ? "is-branch" : ""} ${
            item.run_id === activeRunId ? "is-active" : ""
          }" type="button" data-run-id="${esc(item.run_id)}" aria-pressed="${
            item.run_id === activeRunId ? "true" : "false"
          }">
            <span class="saved-kind-icon">${icon(isBranch ? "git-branch" : "file-clock")}</span>
            <span class="saved-copy">
              <strong>${esc(kind)}${from} · 种子 ${esc(item.seed)}</strong>
              <span>${subtitle}</span>
            </span>
            <span class="saved-meta">${esc(formatTime(item.created_at))}</span>
          </button>`;
      })
      .join("");
    refreshIcons();
  }

  async function loadSavedRuns({ autoSelect = false } = {}) {
    try {
      const payload = await api("/api/runs");
      savedRuns = payload.runs;
      renderSavedRuns();
      if (autoSelect && !activeRunId && savedRuns.length) {
        await selectRun(savedRuns[0].run_id);
      }
    } catch (error) {
      showToast(`无法读取保存记录：${error.message}`);
    }
  }

  function showEmpty() {
    $("empty-view").hidden = false;
    $("run-view").hidden = true;
  }

  async function selectRun(runId) {
    if (busy) return;
    setBusy(true);
    try {
      const payload = await api(`/api/runs/${runId}`);
      currentRun = payload.run;
      activeRunId = payload.run.run_id;
      if (
        !comparisonSource ||
        !currentRun.parent ||
        comparisonSource.run_id !== currentRun.parent.run_id
      ) {
        comparisonSource = null;
      }
      mode = "simple";
      resetReplay();
      renderRun();
      renderSavedRuns();
    } catch (error) {
      showToast(`无法读取这条时间线：${error.message}`);
    } finally {
      setBusy(false);
    }
  }

  async function startRun() {
    if (busy) return;
    const seed = Number($("seed-input").value);
    if (!Number.isInteger(seed) || seed < 0 || seed > 99999) {
      $("launch-status").textContent = "情境种子需要是 0 至 99999 的整数。";
      $("seed-input").focus();
      return;
    }
    setBusy(true);
    $("launch-status").textContent = "两位 Agent 正在自主经历五天…";
    try {
      const payload = await api("/api/runs", {
        method: "POST",
        body: JSON.stringify({
          config: {
            proactive_scenario: $("scenario-select").value,
            seed,
          },
        }),
      });
      currentRun = payload.run;
      activeRunId = payload.run.run_id;
      comparisonSource = null;
      mode = "simple";
      resetReplay();
      renderRun();
      await loadSavedRuns();
      $("launch-status").textContent = `已保存 ${payload.run.run_id}`;
    } catch (error) {
      $("launch-status").textContent = `没有启动：${error.message}`;
      showToast(error.message);
    } finally {
      setBusy(false);
    }
  }

  function describeChanges(changes) {
    if (!Array.isArray(changes) || !changes.length) return "已修改后续条件";
    return changes
      .map((change) => {
        const actor = ACTOR_LABELS[change.actor_id] || change.actor_id;
        const traits = Object.entries(change.traits || {})
          .map(
            ([name, value]) =>
              `${TRAIT_LABELS[name] || name} ${Number(value).toFixed(2)}`,
          )
          .join("、");
        return `${actor}：${traits}`;
      })
      .join("；");
  }

  function comparisonValue(label, source, branch) {
    const changed = source !== branch;
    return `
      <div class="compare-value">
        <strong>${esc(source)} → ${esc(branch)}</strong>
        <span>${esc(label)}${changed ? " · 有变化" : " · 相同"}</span>
      </div>`;
  }

  function renderCompare() {
    const band = $("compare-band");
    const parent = currentRun.parent;
    if (!parent) {
      band.hidden = true;
      return;
    }
    band.hidden = false;
    $("compare-title").textContent = `从 ${parent.branch_from_node_id} 之后重新推演`;
    $("compare-note").textContent = describeChanges(parent.changes);
    const branch = summarizeRun(currentRun);
    if (comparisonSource && comparisonSource.run_id === parent.run_id) {
      const source = summarizeRun(comparisonSource);
      $("compare-values").innerHTML = [
        comparisonValue("行动", source.actions, branch.actions),
        comparisonValue("开放事项", source.open, branch.open),
        comparisonValue("模拟安排", source.arrangements, branch.arrangements),
      ].join("");
    } else {
      $("compare-values").innerHTML = `
        <div class="compare-value">
          <strong>${esc(branch.actions)} 行动</strong>
          <span>${esc(branch.open)} 开放 · ${esc(branch.arrangements)} 安排</span>
        </div>`;
    }
  }

  function renderSummary(run) {
    const summary = summarizeRun(run);
    $("summary-metrics").innerHTML = [
      [summary.days, "天自主生活"],
      [summary.actions, "个时间线行动"],
      [summary.bubbles, "条真实已审气泡"],
      [summary.open + summary.pending, "项待处理"],
    ]
      .map(
        ([value, label]) => `
          <div class="metric"><strong>${esc(value)}</strong><span>${esc(label)}</span></div>`,
      )
      .join("");
    $("outcome-headline").textContent = summary.arrangements
      ? `形成 ${summary.arrangements} 条模拟内试行安排`
      : "本次未形成可继续沿用的模拟内安排";
    $("outcome-overview").textContent = `${summary.days} 天、${summary.hours} 个模拟小时中，两位 Agent 共留下 ${summary.actions} 个行动，其中 ${summary.bubbles} 条人物表达、${summary.hostRecords} 条主机记录；结束后仍有 ${summary.open} 个开放事项和 ${summary.pending} 项待本人确认。`;
  }

  function actionMap(run) {
    const map = new Map();
    for (const node of run.nodes) {
      for (const action of node.actions || []) map.set(action.id, action);
    }
    return map;
  }

  function renderOwnerDetail(action) {
    if (!action) return "";
    const blocks = [];
    const evidence = action.evidence_review;
    if (evidence) {
      const auto = evidence.auto_review || {};
      const atoms = Array.isArray(auto.atom_assessments)
        ? auto.atom_assessments
            .map(
              (item) =>
                `<li><code>${esc(item.atom_id)}</code><b>${esc(
                  item.relation,
                )}</b>${esc(item.note || "")}</li>`,
            )
            .join("")
        : "";
      blocks.push(`
        <div class="detail-block evidence-review">
          <strong>真实表达证据 · ${esc(evidence.case_id)}</strong>
          <p>${esc(evidence.generator_model_id)} 生成，同模型二次复核为 ${esc(
            evidence.verdict,
          )}；该封存案例在三条轨迹中复用 ${esc(evidence.occurrence_count)} 次。</p>
          <p>自动复核：范围 ${esc(auto.scope_relation)} · 强度 ${esc(
            auto.strength_relation,
          )} · 现实承诺 ${esc(auto.reality_commitment)} · 新增材料 ${esc(
            auto.added_material_count,
          )} · 禁止蕴含 ${esc(auto.prohibited_implication_count)}。</p>
          <details class="review-atoms">
            <summary>查看同 Flash 二次复核的逐原子理由</summary>
            <ul>${atoms}</ul>
          </details>
          <p class="human-outcome">${esc(
            (evidence.human_outcome || {}).summary ||
              "负责人已整体人工通过；没有伪造逐题评分 JSON。",
          )}。这不是独立模型裁判、本人相似度、正式留出或生产验收。</p>
        </div>`);
    }
    if (typeof action.private_reason === "string" && action.private_reason.trim()) {
      blocks.push(`
        <div class="detail-block">
          <strong>行动者私有理由</strong>
          <p>${esc(action.private_reason)}</p>
        </div>`);
    }
    if (Array.isArray(action.sources) && action.sources.length) {
      const sources = action.sources
        .map((source) => {
          const id = source && source.id ? source.id : "source";
          const text =
            source && typeof source.text === "string"
              ? source.text
              : source && typeof source.type === "string"
                ? source.type
                : "";
          return `<li><code>${esc(id)}</code>${esc(text)}</li>`;
        })
        .join("");
      blocks.push(`
        <div class="detail-block">
          <strong>本次行动依据</strong>
          <ul>${sources}</ul>
        </div>`);
    }
    if (action.structured_action) {
      blocks.push(`
        <div class="detail-block">
          <strong>结构化行动合同</strong>
          <pre class="detail-code">${esc(
            JSON.stringify(action.structured_action, null, 2),
          )}</pre>
        </div>`);
    }
    if (!blocks.length) return "";
    return `
      <details class="owner-detail">
        <summary>查看行动依据与结构合同</summary>
        ${blocks.join("")}
      </details>`;
  }

  function avatarInfo(entry) {
    if (entry.mode !== "dialogue") {
      return { className: "host", text: "主" };
    }
    if (String(entry.actor_name).includes("沈")) {
      return { className: "shen", text: "沈" };
    }
    if (String(entry.actor_name).includes("唐")) {
      return { className: "tang", text: "唐" };
    }
    return { className: "host", text: String(entry.actor_name || "人").slice(0, 1) };
  }

  function renderEvent(entry, actions) {
    const avatar = avatarInfo(entry);
    const text =
      entry.mode === "dialogue" ? entry.bubble_text : entry.host_record_text;
    const labels = (entry.labels || [])
      .map((label) => {
        const roleClass =
          label.role === "boundary"
            ? " role-boundary"
            : label.role === "scope"
              ? " role-scope"
              : "";
        return `<span class="label-chip${roleClass}">${esc(label.text)}</span>`;
      })
      .join("");
    const provenance = (currentRun && currentRun.evidence_presentation) || {};
    const sourceBadge =
      entry.mode === "dialogue"
        ? `<span class="source-chip is-real">${esc(
            provenance.dialogue_text_label || "真实 Flash 已审气泡",
          )}</span>`
        : `<span class="source-chip is-host">${esc(
            provenance.host_record_label || "主机机制记录",
          )}</span>`;
    const owner =
      mode === "owner" ? renderOwnerDetail(actions.get(entry.action_id)) : "";
    return `
      <article class="event-row" data-mode="${esc(entry.mode)}" data-action-id="${esc(
        entry.action_id,
      )}" data-time-label="${esc(entry.time_label)}">
        <span class="event-avatar ${avatar.className}" aria-hidden="true">${esc(
          avatar.text,
        )}</span>
        <div class="event-body">
          <div class="event-meta">
            <span class="event-actor">${esc(entry.actor_name)}</span>
            <span class="mode-chip">${
              entry.mode === "dialogue" ? "人物表达" : "主机记录"
            }</span>
            ${sourceBadge}
            ${labels}
          </div>
          <p class="event-text">${esc(text || "")}</p>
          ${owner}
        </div>
      </article>`;
  }

  function renderTimeline(run) {
    const entries = run.natural_timeline_entries || [];
    const nodeById = new Map(run.nodes.map((node) => [node.id, node]));
    const lastNodeId = run.nodes.length ? run.nodes[run.nodes.length - 1].id : "";
    const canCreateBranch = false;
    const actions = actionMap(run);
    const groups = [];
    const groupById = new Map();
    for (const entry of entries) {
      let group = groupById.get(entry.node_id);
      if (!group) {
        group = { nodeId: entry.node_id, entries: [] };
        groupById.set(entry.node_id, group);
        groups.push(group);
      }
      group.entries.push(entry);
    }
    $("timeline").innerHTML = groups
      .map((group) => {
        const node = nodeById.get(group.nodeId) || {};
        const canBranch = canCreateBranch && group.nodeId !== lastNodeId;
        const branchButton = canBranch
          ? `<button class="branch-from-node" type="button" data-node-id="${esc(
              group.nodeId,
            )}" aria-label="从 ${esc(group.nodeId)} 之后重新推演" title="从此节点修改条件并重新推演">${icon(
              "git-branch-plus",
            )}<span>从此推演</span></button>`
          : "";
        return `
          <section class="time-group" data-node-id="${esc(group.nodeId)}">
            <header class="group-head">
              <div class="group-title">
                <time class="group-time">${esc(group.entries[0].time_label)}</time>
                <h4>${esc(node.title || group.nodeId)}</h4>
              </div>
              ${branchButton}
            </header>
            <div class="group-events">
              ${group.entries.map((entry) => renderEvent(entry, actions)).join("")}
            </div>
          </section>`;
      })
      .join("");
    refreshIcons();
  }

  function renderOutcomeItem({ className, time, title, summary, detail }) {
    const extra =
      mode === "owner" && detail
        ? `<details><summary>查看运行后说明</summary><p>${esc(detail)}</p></details>`
        : "";
    return `
      <div class="outcome-item ${className}">
        ${time ? `<time>${esc(time)}</time>` : ""}
        <strong>${esc(title)}</strong>
        ${summary ? `<p>${esc(summary)}</p>` : ""}
        ${extra}
      </div>`;
  }

  function renderOutcomes(run) {
    const result = run.result;
    const stats = result.stats;
    const timeByNode = new Map(run.nodes.map((node) => [node.id, node.time_label]));
    const arrangements = stats.simulated_arrangements || [];
    $("arrangement-count").textContent = arrangements.length;
    $("arrangements").innerHTML = arrangements.length
      ? arrangements
          .map((id) =>
            renderOutcomeItem({
              className: "is-arrangement",
              title: `模拟内安排 ${id}`,
              summary: "仅在本轮模拟内试行，进入后续自主计划；现实执行仍需本人确认。",
            }),
          )
          .join("")
      : '<p class="outcome-empty">本次没有形成可沿用的模拟内安排。</p>';

    const pending = result.pending_human_decisions || [];
    $("pending-count").textContent = pending.length;
    $("pending-human").innerHTML = pending.length
      ? pending
          .map((item) =>
            renderOutcomeItem({
              className: "is-pending",
              time: item.time || timeByNode.get(item.node_id) || "",
              title: item.question,
              summary: item.simulation_default || item.context || "",
              detail: `${item.why_not_agent || ""} ${item.context || ""} ${item.impact || ""}`.trim(),
            }),
          )
          .join("")
      : '<p class="outcome-empty">没有需要本人另行决定的事项。</p>';

    const open = result.open_items || [];
    $("open-count").textContent = open.length;
    $("open-items").innerHTML = open.length
      ? open
          .map((item) =>
            renderOutcomeItem({
              className: "is-open",
              time: timeByNode.get(item.node_id) || "",
              title: item.title || item.id,
              summary: item.summary || "",
              detail: `事项编号 ${item.id || ""}；它只保留在本次模拟结果中。`,
            }),
          )
          .join("")
      : '<p class="outcome-empty">本次没有遗留的模拟开放事项。</p>';
  }

  function renderToolbar() {
    const simple = mode === "simple";
    $("mode-simple").classList.toggle("is-active", simple);
    $("mode-owner").classList.toggle("is-active", !simple);
    $("mode-simple").setAttribute("aria-pressed", simple ? "true" : "false");
    $("mode-owner").setAttribute("aria-pressed", !simple ? "true" : "false");
  }

  function renderRun() {
    if (!currentRun) {
      showEmpty();
      return;
    }
    $("empty-view").hidden = true;
    $("run-view").hidden = false;
    const isBranch = Boolean(currentRun.parent);
    $("run-kind").textContent = isBranch ? "重新推演分支" : "根模拟";
    $("run-kind").classList.toggle("branch-pill", isBranch);
    $("back-parent").hidden = !isBranch;
    $("run-saved-state").textContent = "真实 Flash 已审证据 · 只读重放";
    $("boundary-note").textContent =
      "气泡是已保存的真实 Flash 已审证据；行动、主机记录与结果仍由离线合成机制固定，本次读取没有调用模型。";
    const summary = summarizeRun(currentRun);
    const saved = savedRuns.find((item) => item.run_id === currentRun.run_id);
    $("run-title").textContent = "沈宁与唐遥的宿舍生活";
    $("run-meta").textContent = `${summary.scenario} · 种子 ${summary.seed} · ${
      summary.days
    } 天 ${summary.hours} 个模拟小时${saved ? ` · 保存于 ${formatTime(saved.created_at)}` : ""}`;
    $("trace-digest").textContent = `sha256 ${currentRun.trace_sha256.slice(0, 12)}`;
    $("trace-digest").title = `保存时间线 SHA-256：${currentRun.trace_sha256}`;
    renderCompare();
    renderSummary(currentRun);
    renderToolbar();
    renderTimeline(currentRun);
    renderOutcomes(currentRun);
    resetReplay();
  }

  function resetReplay() {
    if (replayTimer !== null) {
      window.clearInterval(replayTimer);
      replayTimer = null;
    }
    replayPlaying = false;
    replayIndex = 0;
    document.body.classList.remove("is-replaying");
    const button = $("replay-button");
    button.classList.remove("is-playing");
    button.setAttribute("aria-pressed", "false");
    $("replay-label").textContent = "重演时间线";
    const rows = $("timeline").querySelectorAll(".event-row");
    rows.forEach((row) => row.classList.remove("is-current", "is-visited"));
    $("replay-progress").textContent = rows.length
      ? `共 ${rows.length} 个行动`
      : "";
  }

  function finishReplay() {
    if (replayTimer !== null) {
      window.clearInterval(replayTimer);
      replayTimer = null;
    }
    replayPlaying = false;
    document.body.classList.remove("is-replaying");
    const button = $("replay-button");
    button.classList.remove("is-playing");
    button.setAttribute("aria-pressed", "false");
    $("replay-label").textContent = "再次重演";
    $("timeline")
      .querySelectorAll(".event-row")
      .forEach((row) => row.classList.remove("is-current"));
    $("replay-progress").textContent = `重演完成 · 共 ${replayIndex} 个行动`;
  }

  function advanceReplay() {
    const rows = Array.from($("timeline").querySelectorAll(".event-row"));
    rows.forEach((row) => row.classList.remove("is-current"));
    if (replayIndex >= rows.length) {
      finishReplay();
      return;
    }
    const row = rows[replayIndex];
    row.classList.add("is-current", "is-visited");
    row.scrollIntoView({
      behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches
        ? "auto"
        : "smooth",
      block: "center",
    });
    replayIndex += 1;
    $("replay-progress").textContent = `${replayIndex} / ${rows.length} · ${
      row.dataset.timeLabel || ""
    }`;
  }

  function toggleReplay() {
    if (!currentRun) return;
    if (replayPlaying) {
      resetReplay();
      return;
    }
    resetReplay();
    const rows = $("timeline").querySelectorAll(".event-row");
    if (!rows.length) return;
    replayPlaying = true;
    document.body.classList.add("is-replaying");
    const button = $("replay-button");
    button.classList.add("is-playing");
    button.setAttribute("aria-pressed", "true");
    $("replay-label").textContent = "停止重演";
    advanceReplay();
    replayTimer = window.setInterval(advanceReplay, 1150);
  }

  function updateBranchEffect() {
    const preset = BRANCH_PRESETS[$("branch-preset").value];
    $("branch-effect").textContent = preset ? preset.effect : "";
  }

  function openBranchDialog(nodeId) {
    if (!currentRun || busy) return;
    const node = currentRun.nodes.find((item) => item.id === nodeId);
    if (!node) return;
    branchNode = nodeId;
    const index = currentRun.nodes.findIndex((item) => item.id === nodeId);
    const future = currentRun.nodes.length - index - 1;
    $("branch-context").textContent = `${node.time_label} · ${node.title}（${nodeId}）。修改只作用于之后 ${future} 个时间节点，原轨迹保持不变。`;
    $("branch-preset").value = "tang_high_cooperation";
    updateBranchEffect();
    const dialog = $("branch-dialog");
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
  }

  function closeBranchDialog() {
    const dialog = $("branch-dialog");
    if (typeof dialog.close === "function") dialog.close();
    else dialog.removeAttribute("open");
    branchNode = null;
  }

  async function confirmBranch() {
    if (busy || !branchNode || !currentRun) return;
    const source = currentRun;
    const preset = BRANCH_PRESETS[$("branch-preset").value];
    if (!preset) return;
    setBusy(true);
    $("confirm-branch").disabled = true;
    try {
      const payload = await api(`/api/runs/${source.run_id}/branches`, {
        method: "POST",
        body: JSON.stringify({
          from_node: branchNode,
          changes: preset.changes,
        }),
      });
      comparisonSource = source;
      currentRun = payload.run;
      activeRunId = payload.run.run_id;
      closeBranchDialog();
      mode = "simple";
      resetReplay();
      renderRun();
      await loadSavedRuns();
      $("launch-status").textContent = `分支已保存 ${payload.run.run_id}`;
      showToast("新分支已生成并保存，原轨迹未改变。");
    } catch (error) {
      showToast(`未能生成分支：${error.message}`);
    } finally {
      setBusy(false);
    }
  }

  function bindEvents() {
    $("refresh-runs").addEventListener("click", async () => {
      if (busy) return;
      await loadSavedRuns();
      showToast("保存记录已刷新。");
    });
    $("saved-runs").addEventListener("click", (event) => {
      const button = event.target.closest("[data-run-id]");
      if (button) selectRun(button.dataset.runId);
    });
    $("mode-simple").addEventListener("click", () => {
      if (mode === "simple") return;
      mode = "simple";
      resetReplay();
      renderToolbar();
      renderTimeline(currentRun);
      renderOutcomes(currentRun);
      resetReplay();
    });
    $("mode-owner").addEventListener("click", () => {
      if (mode === "owner") return;
      mode = "owner";
      resetReplay();
      renderToolbar();
      renderTimeline(currentRun);
      renderOutcomes(currentRun);
      resetReplay();
    });
    $("replay-button").addEventListener("click", toggleReplay);
    $("back-parent").addEventListener("click", () => {
      if (currentRun && currentRun.parent) selectRun(currentRun.parent.run_id);
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && replayPlaying) resetReplay();
    });
  }

  async function init() {
    bindEvents();
    refreshIcons();
    await loadSavedRuns({ autoSelect: true });
    if (!activeRunId) showEmpty();
  }

  init();
})();
