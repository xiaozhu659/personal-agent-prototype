/* v43 workbench with the v57 general actor-consistency presentation overlay. */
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
  const CASE_LABELS = {
    "V34LIFE-A": "晚间音频与共同安排",
    "V34LIFE-B": "公共空间与访客边界",
    "V34LIFE-C": "计划变化与暂缓事项",
  };

  let cases = [];
  let activeCaseId = null;
  let currentCase = null;
  let busy = false;
  let replayTimer = null;
  let replayIndex = 0;
  let replayPlaying = false;
  let replaySteps = [];
  let timelineViewMode = "summary";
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
    $("start-button").disabled = busy;
    $("empty-start-button").disabled = busy;
    $("refresh-button").disabled = busy;
    $("integrity-button").disabled = busy;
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

  function labelOf(caseId, fallback) {
    return CASE_LABELS[caseId] || fallback || caseId;
  }

  function caseProvenance(item = currentCase) {
    return (item && item.provenance) || {
      kind: "offline_fixture",
      real_model_output: false,
      execution_mode: "offline_fixture",
    };
  }

  function isRealModelCase(item = currentCase) {
    return caseProvenance(item).real_model_output === true;
  }

  function caseRunner(item = currentCase) {
    const provenance = caseProvenance(item);
    const kind = provenance.kind || "";
    if (kind.startsWith("v57_")) return "v57";
    if (kind.startsWith("v55_")) return "v55";
    if (kind.startsWith("v54_")) return "v54";
    if (kind.startsWith("v52_")) return "v52";
    if (kind.startsWith("v51_")) return "v51";
    if (kind.startsWith("v50_")) return "v50";
    if (kind.startsWith("v49_")) return "v49";
    if (kind.startsWith("v47_")) return "v47";
    const schema = provenance.schema || "";
    for (const version of ["v57", "v55", "v54", "v52", "v51", "v50", "v49", "v47"]) {
      if (schema.includes(`-${version}-`)) return version;
    }
    return "v45";
  }

  function knownContentDefect(item = currentCase) {
    if (!item) return "";
    if (item.case_id === "V52LIVE-A") {
      return "人工抽查发现质量缺陷：第 3 天闻舟先反提议把访客入寝安排在 21:20–22:00，随后又说 21:20 后只愿安静。v52 的机械链路通过，但内容质量未通过；该归档仅保留为缺陷证据。";
    }
    if (item.case_id === "V54LIVE-A") {
      return "人工抽查发现质量缺陷：v54 确实阻止了闻舟继续输出反提议，但模型改用首次 propose 把访客入寝安排在 21:20–21:40，随后又声明 21:20 后只愿安静。限制单个行动名不够；该归档仅保留为 v57 修订前的缺陷证据。";
    }
    if (item.case_id === "V55LIVE-A") {
      return "一致性审计发现未覆盖的接受动作：v55 让闻舟守住了 21:20 后安静边界，但仍允许他接受 20:15–20:55 的访客安排，而该时段在他自己声明的 21:20–22:00 可接受范围之外。目标气泡可读，不代表完整状态一致；该归档只保留为 v57 全动作一致性修订前的部分通过证据。";
    }
    return "";
  }

  function dialogueExpressionLabel(item = currentCase) {
    if (isRealModelCase(item)) return "真实模型表达";
    if (caseProvenance(item).execution_mode === "injected_test_transport") {
      return "注入运输演练表达";
    }
    return "离线脚本表达";
  }

  function applyCaseProvenance() {
    const real = isRealModelCase();
    const knownDefect = Boolean(knownContentDefect());
    const rehearsal =
      caseProvenance().execution_mode === "injected_test_transport";
    $("brand-subtitle").textContent = knownDefect
      ? "真实模型单案 · 已发现内容矛盾"
      : real
      ? "受控真实模型单案 · v43"
      : rehearsal
        ? "注入运输演练单案 · v43"
        : "离线集成工作台 · v43";
    $("mode-badge").textContent = real
      ? "受控真实模型单案"
      : rehearsal
        ? "注入运输演练"
        : "离线确定性演示";
    $("truth-badge").textContent = real
      ? "真实模型输出 · 仅合成开发数据"
      : rehearsal
        ? "假运输响应 · 不是真实模型输出"
        : "不是真实模型输出";
    $("case-mode-pill").textContent = real
      ? `${caseRunner()} 真实模型单案`
      : rehearsal
        ? `${caseRunner()} 注入运输演练`
        : "离线确定性演示";
  }

  function updateState(state) {
    cases = state.cases || [];
    const hasCases = cases.length > 0;
    $("start-label").textContent = hasCases
      ? "打开已保存案例"
      : state.simulation_created
        ? "已生成并保存"
        : "开始离线模拟";
    $("start-button").disabled = Boolean(state.simulation_created) || busy;
    $("archive-status").textContent = hasCases
      ? `已封存 ${cases.length} 案${state.live_case_count ? ` · 含 ${state.live_case_count} 个受控案例` : ""} · 重启可恢复 · 未加密`
      : "等待首次封存";
    if (!hasCases) {
      $("launch-status").textContent = "尚未生成本轮模拟";
      showEmpty();
    } else if (state.simulation_created) {
      $("launch-status").textContent = "三案已生成并写入本机归档";
    } else {
      $("launch-status").textContent = "已从本机归档恢复，没有重复生成";
    }
    renderSavedCases();
  }

  function showEmpty() {
    $("empty-view").hidden = false;
    $("case-view").hidden = true;
  }

  function renderSavedCases() {
    const container = $("saved-cases");
    if (!cases.length) {
      container.innerHTML =
        '<p class="saved-empty">本机归档中还没有案例</p>';
      return;
    }
    container.innerHTML = cases
      .map((item) => {
        const active = item.case_id === activeCaseId;
        const counts = item.counts;
        const provenance = caseProvenance(item);
        const provenanceLabel = provenance.real_model_output
          ? "真实单案"
          : provenance.execution_mode === "injected_test_transport"
            ? "注入演练"
            : "离线夹具";
        return `
          <button class="saved-item ${active ? "is-active" : ""}" type="button"
            data-case-id="${esc(item.case_id)}" aria-pressed="${active ? "true" : "false"}">
            <span class="saved-icon">${icon("panels-top-left")}</span>
            <span class="saved-copy">
              <strong>${esc(item.case_id)} · ${esc(labelOf(item.case_id, item.title))}</strong>
              <span>${esc(item.planned_days)} 天 · ${esc(counts.dialogue_bubbles)} 条气泡 · ${esc(counts.host_records)} 条主机记录</span>
            </span>
            <span class="saved-meta">${esc(provenanceLabel)} · ${esc(counts.timeline_entries)} 项</span>
          </button>`;
      })
      .join("");
    refreshIcons();
  }

  async function loadState({ selectSaved = true } = {}) {
    const state = await api("/api/state");
    updateState(state);
    if (selectSaved && cases.length) {
      const remembered = window.localStorage.getItem("relationship-v43-case");
      const wanted = cases.some((item) => item.case_id === remembered)
        ? remembered
        : cases[0].case_id;
      await selectCase(wanted);
    }
  }

  async function startSimulation() {
    if (busy) return;
    setBusy(true);
    $("launch-status").textContent = cases.length
      ? "正在验证并重新打开归档…"
      : "正在运行离线确定性链并封存三案…";
    try {
      const state = await api("/api/start", {
        method: "POST",
        body: "{}",
      });
      updateState(state);
      if (cases.length) {
        setBusy(false);
        await selectCase(cases[0].case_id);
      }
      showToast(
        state.simulation_created
          ? "三案已生成，并保存到本机归档。"
          : "已打开原有归档，没有重复写入。",
      );
    } catch (error) {
      $("launch-status").textContent = `未完成：${error.message}`;
      showToast(error.message);
    } finally {
      setBusy(false);
    }
  }

  async function selectCase(caseId) {
    if (busy || !caseId) return;
    setBusy(true);
    try {
      const payload = await api(`/api/cases/${encodeURIComponent(caseId)}`);
      currentCase = payload.case;
      activeCaseId = currentCase.case_id;
      window.localStorage.setItem("relationship-v43-case", activeCaseId);
      resetReplay();
      renderCase();
      renderSavedCases();
    } catch (error) {
      showToast(`无法打开案例：${error.message}`);
    } finally {
      setBusy(false);
    }
  }

  function presentationText(item) {
    return item.public_presentation.text || item.owner_detail.source_entry.text || "";
  }

  function presentationActor(item) {
    return (
      item.public_presentation.speaker_name ||
      item.public_presentation.actor_name ||
      item.owner_detail.source_entry.actor_name ||
      "主机机制"
    );
  }

  function avatarInfo(item) {
    if (item.channel !== "dialogue") return { name: "host", text: "主" };
    const actor = presentationActor(item);
    if (actor.includes("林")) return { name: "lin", text: "林" };
    if (actor.includes("闻")) return { name: "wen", text: "闻" };
    return { name: "host", text: actor.slice(0, 1) || "人" };
  }

  function entryLabels(item) {
    return (item.public_presentation.labels || [])
      .map((label) => {
        const text = typeof label === "string" ? label : label.text;
        const code = typeof label === "string" ? "" : label.code || "";
        const className = /boundary|limit|refus/.test(code)
          ? " boundary"
          : /scope|simulation/.test(code)
            ? " scope"
            : "";
        return `<span class="label-chip${className}">${esc(text)}</span>`;
      })
      .join("");
  }

  function renderEntry(item) {
    const avatar = avatarInfo(item);
    const modeLabel =
      item.channel === "dialogue" ? "人物气泡" : "主机记录";
    const scriptLabel =
      item.channel === "dialogue" ? dialogueExpressionLabel() : "主机机制";
    return `
      <button class="event-row" type="button"
        data-entry-id="${esc(item.entry_id)}"
        data-mode="${esc(item.channel)}"
        data-time-label="${esc(item.time_label)}"
        aria-label="${esc(item.time_label)} ${esc(presentationActor(item))} ${esc(modeLabel)}，查看详情">
        <span class="event-avatar ${avatar.name}" aria-hidden="true">${esc(avatar.text)}</span>
        <span class="event-body">
          <span class="event-meta">
            <span class="event-actor">${esc(presentationActor(item))}</span>
            <span class="event-time">${esc(item.time_label)}</span>
            <span class="mode-chip">${esc(modeLabel)}</span>
            <span class="script-chip">${esc(scriptLabel)}</span>
            ${entryLabels(item)}
          </span>
          <span class="event-text">${esc(presentationText(item))}</span>
          <span class="entry-open-hint">${icon("scan-search")}查看决定与来源</span>
        </span>
      </button>`;
  }

  function repetitionPlan(item) {
    const dialogues = item.timeline.filter(
      (entry) => entry.channel === "dialogue",
    );
    const offers = dialogues.filter((entry) => {
      const action = sourceEntry(entry).action;
      return action === "propose" || action === "counterpropose";
    });
    const counters = offers.filter(
      (entry) => sourceEntry(entry).action === "counterpropose",
    );
    if (offers.length !== dialogues.length || counters.length < 3) return null;
    const result = [...item.timeline].reverse().find((entry) => {
      const kind = sourceEntry(entry).kind;
      return kind === "simulation_stopped_case_decision_budget"
        || kind === "negotiation_stopped_no_progress";
    });
    if (!result) return null;
    const firstProposal = offers.find(
      (entry) => sourceEntry(entry).action === "propose",
    ) || offers[0];
    const firstCounter = offers.find(
      (entry) =>
        sourceEntry(entry).action === "counterpropose"
        && entry.entry_id !== firstProposal.entry_id,
    );
    if (!firstCounter) return null;
    return {
      primary: [firstProposal, firstCounter],
      result,
      omittedDialogues: dialogues.length - 2,
      totalDecisions: dialogues.length,
    };
  }

  function renderTimeline(item) {
    const plan = repetitionPlan(item);
    const switcher = $("timeline-view-switch");
    switcher.hidden = !plan;
    if (plan) {
      switcher
        .querySelectorAll("[data-timeline-view]")
        .forEach((button) => {
          const active = button.dataset.timelineView === timelineViewMode;
          button.setAttribute("aria-pressed", active ? "true" : "false");
        });
    }
    if (plan && timelineViewMode === "summary") {
      $("timeline").innerHTML = [
        renderEntry(plan.primary[0]),
        renderEntry(plan.primary[1]),
        `
          <div class="loop-summary-card" role="note">
            <span class="loop-summary-icon">${icon("circle-off")}</span>
            <span>
              <strong>之后又反提议 ${esc(plan.omittedDialogues)} 次，没有形成新结果</strong>
              <span>同一事项的措辞和时段不断变化，但没有进入接受、暂缓或拒绝。默认只保留前两条对话和最终结果。</span>
            </span>
          </div>`,
        renderEntry(plan.result),
      ].join("");
    } else {
      $("timeline").innerHTML = item.timeline.map(renderEntry).join("");
    }
    refreshIcons();
  }

  function renderSummary(item) {
    const counts = item.counts;
    $("summary-metrics").innerHTML = [
      [item.planned_days, "天生活"],
      [counts.timeline_entries, "个时间线位置"],
      [counts.dialogue_bubbles, "条人物气泡"],
      [counts.arrangements + counts.open_items + counts.pending_human, "项结果与待办"],
    ]
      .map(
        ([value, label]) =>
          `<div class="metric"><strong>${esc(value)}</strong><span>${esc(label)}</span></div>`,
      )
      .join("");
    const outcomes = item.outcomes;
    const highlights = [];
    if (item.counts.arrangements) {
      highlights.push(`${item.counts.arrangements} 条模拟内安排`);
    }
    if (item.counts.open_items) {
      highlights.push(`${item.counts.open_items} 项仍开放`);
    }
    if (item.counts.pending_human) {
      highlights.push(`${item.counts.pending_human} 项待本人确认`);
    }
    $("outcome-headline").textContent = highlights.length
      ? `留下 ${highlights.join("、")}`
      : "这次模拟没有留下新的安排或开放事项";
    const repeatPlan = repetitionPlan(item);
    const overview = repeatPlan
      ? `${isRealModelCase(item) ? "真实模型" : "模拟角色"}在同一事项连续反提议 ${repeatPlan.totalDecisions - 1} 次，最终没有达成试行安排。页面默认只展示前两条对话和最终结果，完整 ${item.counts.timeline_entries} 条记录仍可切换查看。`
      : `${item.planned_days} 天中形成 ${item.counts.dialogue_bubbles} 条${isRealModelCase(item) ? "真实模型气泡" : dialogueExpressionLabel(item) + "气泡"}和 ` +
        `${item.counts.host_records} 条主机记录；所有行动、条款与边界均已随案例逐项封存。`;
    const provenance = caseProvenance(item);
    const knownDefect = knownContentDefect(item);
    const actorConsistency =
      provenance.actor_consistency_guard === true ||
      String(provenance.schema || "").includes("-v57-");
    const atomicScopePreserved =
      provenance.atomic_simulation_scope_preserved === true ||
      String(provenance.schema || "").includes("-v52-");
    $("outcome-overview").textContent =
      overview +
      (knownDefect
        ? ` ${knownDefect}`
        : "") +
      (actorConsistency
        ? " 本案例对双方、所有行动统一执行本人状态一致性：提出、反提议和接受方案的完整时段都必须落在自己的可接受范围，效果不得触犯事实约束、结构化边界或已公开保留的边界；未决事项遵循本人的暂缓策略，公开边界再次被写入提案且本人设定重复越界退出时只能退出。任何违规都在模型复核前失败关闭。"
        : "") +
      (atomicScopePreserved
        ? " 本案例保留封存原子中明确写出的模拟范围词，防止边界气泡被说成现实世界命令；主机在复核前再次检查该限定。"
          + (
            item.completion &&
            item.completion.completed_planned_period === false
              ? ` 原定计划模拟期在第 ${item.completion.days_started} 天因整案决策请求上限到达而提前收束；此前完成的时间线已完整保留。`
              : ""
          )
        : caseProvenance(item).wire_action_space_narrowed
        ? " 本案例把主机允许的行动同步写入生成请求与输出枚举，消除了九类全开与本轮收窄之间的合同冲突；到达调用上限时保留已完成时间线并归档。"
        : caseProvenance(item).condition_source_grounding
        ? " 本案例同时记录 v50 条件原文来源校验、v49 行动指导与主机进展保护：无依据附加条件在复核前失败关闭，公开场景字段由合同明确为权威来源。"
        : caseProvenance(item).negotiation_progress_guard
        ? " 本案例同时记录 v49 行动指导与主机进展保护：同一事件最多保留两次反提议，达到阈值后不能继续写入无进展修改。"
        : "");
    if (!outcomes) return;
  }

  function outcomeItem({ className, time, title, text }) {
    return `
      <div class="outcome-item ${className}">
        ${time ? `<time>${esc(time)}</time>` : ""}
        <strong>${esc(title)}</strong>
        ${text ? `<p>${esc(text)}</p>` : ""}
      </div>`;
  }

  function termSummary(terms) {
    if (!terms) return "没有附加条款";
    const start = terms.start_minute;
    const end = terms.end_minute;
    const windowText =
      Number.isInteger(start) && Number.isInteger(end)
        ? `，第 ${Math.floor(start / 1440) + 1} 天 ${String(Math.floor((start % 1440) / 60)).padStart(2, "0")}:${String(start % 60).padStart(2, "0")} 至 ${String(Math.floor((end % 1440) / 60)).padStart(2, "0")}:${String(end % 60).padStart(2, "0")}`
        : "";
    return `${terms.resource || terms.topic || "本次主题"}${windowText} · ${terms.scope || "仅模拟"}`;
  }

  function renderOutcomes(item) {
    const outcomes = item.outcomes;
    const arrangements = outcomes.arrangements || [];
    $("arrangement-count").textContent = arrangements.length;
    $("arrangements").innerHTML = arrangements.length
      ? arrangements
          .map((entry) =>
            outcomeItem({
              className: "is-arrangement",
              title: entry.arrangement_id,
              text: `${termSummary(entry.terms)}。仅在本轮模拟内观察，尚未得到现实确认。`,
            }),
          )
          .join("")
      : '<p class="outcome-empty">没有形成可继续沿用的模拟内安排。</p>';

    const pending = outcomes.pending_human || [];
    $("pending-count").textContent = pending.length;
    $("pending-human").innerHTML = pending.length
      ? pending
          .map((entry) =>
            outcomeItem({
              className: "is-pending",
              time: entry.time || entry.event_title || "",
              title:
                entry.question_for_human ||
                entry.question ||
                entry.item_id ||
                "待本人确认事项",
              text:
                entry.simulation_rule ||
                entry.simulation_default ||
                entry.context ||
                "现实执行前需要本人确认。",
            }),
          )
          .join("")
      : '<p class="outcome-empty">没有需要本人另行确认的事项。</p>';

    const open = outcomes.open_items || [];
    $("open-count").textContent = open.length;
    $("open-items").innerHTML = open.length
      ? open
          .map((entry) =>
            outcomeItem({
              className: "is-open",
              time: entry.event_title || entry.item_id,
              title: entry.kind || "开放事项",
              text: entry.summary || "该事项仍保留在模拟结果中。",
            }),
          )
          .join("")
      : '<p class="outcome-empty">没有遗留的模拟开放事项。</p>';
  }

  function renderCase() {
    if (!currentCase) {
      showEmpty();
      return;
    }
    $("empty-view").hidden = true;
    $("case-view").hidden = false;
    $("case-title").textContent = `${currentCase.case_id} · ${labelOf(currentCase.case_id, currentCase.title)}`;
    applyCaseProvenance();
    $("case-meta").textContent =
      `原始标题：${currentCase.title} · ${currentCase.planned_days} 天 · ${isRealModelCase() ? "Flash 生成与同模型二次复核" : dialogueExpressionLabel() + "生成与复核"} · 本机 SQLite 已保存`;
    $("case-digest").textContent =
      `sha256 ${currentCase.artifact_sha256.slice(0, 12)}`;
    $("case-digest").title =
      `案例封存 SHA-256：${currentCase.artifact_sha256}`;
    timelineViewMode = "summary";
    renderSummary(currentCase);
    renderTimeline(currentCase);
    renderOutcomes(currentCase);
    resetReplay();
  }

  function sourceEntry(item) {
    return (item.owner_detail && item.owner_detail.source_entry) || {};
  }

  function expressionEvidence(item) {
    const source = item.owner_detail || {};
    const view = source.expression_view || {};
    const publicEvidence =
      item.public_presentation.expression_evidence || {};
    return {
      view,
      publicEvidence,
      generator: view.generator || {},
      reviewer: view.reviewer || {},
      review: view.review || {},
    };
  }

  function detailCard(title, value) {
    return `
      <div class="detail-card">
        <strong>${esc(title)}</strong>
        ${value}
      </div>`;
  }

  function openDetail(entryId) {
    const item = currentCase.timeline.find((entry) => entry.entry_id === entryId);
    if (!item) return;
    const source = sourceEntry(item);
    const detail = source.detail || {};
    const evidence = expressionEvidence(item);
    const labels = item.public_presentation.labels || [];
    const labelItems = labels.length
      ? labels
          .map((label) => {
            if (typeof label === "string") return `<li>${esc(label)}</li>`;
            return `<li><code>${esc(label.code || "")}</code>${esc(label.text || "")}</li>`;
          })
          .join("")
      : "<li>没有外置标签</li>";
    const atoms = (evidence.review.atom_assessments || [])
      .map(
        (atom) =>
          `<li><code>${esc(atom.atom_id || "")}</code>${esc(atom.relation || "")} · ${esc(atom.note || "")}</li>`,
      )
      .join("");
    const structured = JSON.stringify(
      {
        action: source.action || null,
        reason_code: detail.reason_code || null,
        reply_to: detail.reply_to || null,
        terms: detail.terms || null,
        boundary: detail.boundary || null,
        question: detail.question || null,
        host_labels: labels,
      },
      null,
      2,
    );
    const isDialogue = item.channel === "dialogue";
    const cards = [
      detailCard("通道", `<p>${isDialogue ? "人物气泡 · " + dialogueExpressionLabel() : "主机记录 · 主机机制"}</p>`),
      detailCard("时间", `<p>${esc(item.time_label)}</p>`),
      detailCard("行动", `<p><code>${esc(source.action || "无行动")}</code></p>`),
      detailCard("原因机器码", `<p><code>${esc(detail.reason_code || "无")}</code></p>`),
    ];
    if (detail.question) {
      cards.push(detailCard("问题", `<p>${esc(detail.question)}</p>`));
    }
    if (detail.boundary) {
      cards.push(detailCard("边界", `<p>${esc(JSON.stringify(detail.boundary))}</p>`));
    }
    const realModel = isRealModelCase();
    const expressionBlock = isDialogue
      ? `
        <section class="detail-section">
          <strong>表达复核来源</strong>
          <ul>
            <li><code>real_model_output=${realModel}</code>${esc(evidence.publicEvidence.kind || (realModel ? `${caseRunner()} 受控真实单案` : "offline fixture"))}；复核结论 ${esc(evidence.publicEvidence.verdict || evidence.review.verdict || "")}</li>
            <li><code>generator</code>${esc(evidence.generator.provider_id || (realModel ? `${caseRunner()}-decision-expression-deepseek-flash-generator` : "离线表达夹具"))}</li>
            <li><code>reviewer</code>${esc(evidence.reviewer.reviewer_id || (realModel ? `${caseRunner()}-decision-expression-deepseek-flash-reviewer` : "离线脚本复核器"))}；${realModel ? "同 Flash 二次复核" : "脚本复核"}，不是独立模型裁判</li>
            ${atoms}
          </ul>
        </section>`
      : "";
    const digestRows = [
      ["source_entry_sha256", item.source_entry_sha256],
      ["entry_sha256", item.entry_sha256],
    ];
    if (isDialogue) {
      const utterance = evidence.view.utterance || {};
      digestRows.push(
        ["frame_digest", utterance.frame_digest],
        ["candidate_digest", utterance.candidate_digest],
        ["view_digest", evidence.view.view_digest],
      );
    }
    const digests = digestRows
      .filter((row) => row[1])
      .map(
        ([name, value]) =>
          `<li><code>${esc(name)}</code>${esc(value)}</li>`,
      )
      .join("");
    $("detail-kicker").textContent =
      `${item.time_label} · ${isDialogue ? "人物气泡" : "主机记录"}`;
    $("detail-title").textContent =
      `${presentationActor(item)} · ${source.action || source.title || "时间线位置"}`;
    const guidanceRecorded =
      caseProvenance().pre_delivery_action_guidance === true ||
      String(caseProvenance().schema || "").includes("-v52-");
    const detailBoundary = realModel
      ? `这是 ${caseRunner()} 受控真实模型单案。决定与气泡来自 Flash，复核仍由同一 Flash 完成。${guidanceRecorded ? "每次决策生成前均提供本轮行动集合，返回后仍由主机执行事件级进展阈值。" : ""}${knownContentDefect() ? ` ${knownContentDefect()}` : ""}这是合成开发数据，不等同于独立裁判、本人相似度或生产验收。`
      : caseProvenance().execution_mode === "injected_test_transport"
        ? `这是 ${caseRunner()} 注入运输演练。请求经过真实客户端合同和台账，但响应来自离线夹具，没有任何真实模型调用。${String(caseProvenance().schema || "").includes("-v57-") ? " 该演练同时验证己方已确认边界会在生成前收窄行动，并在复核前拦截越界提议。" : ""}`
        : `这是离线确定性演示。${isDialogue ? "气泡由脚本夹具生成，复核也由脚本完成；" : "这条记录由主机机制产生；"}没有任何真实模型调用。`;
    $("detail-content").innerHTML = `
      <p class="detail-summary">${esc(presentationText(item))}</p>
      <div class="detail-boundary">${esc(detailBoundary)}</div>
      <div class="detail-grid">${cards.join("")}</div>
      <section class="detail-section">
        <strong>主机与表达标签</strong>
        <ul>${labelItems}</ul>
      </section>
      ${expressionBlock}
      <section class="detail-section">
        <strong>结构化决定与条件</strong>
        <pre class="detail-code">${esc(structured)}</pre>
      </section>
      <section class="detail-section">
        <strong>封存来源</strong>
        <ul>${digests}</ul>
      </section>`;
    refreshIcons();
    const dialog = $("detail-dialog");
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
  }

  function closeDetail() {
    const dialog = $("detail-dialog");
    if (typeof dialog.close === "function") dialog.close();
    else dialog.removeAttribute("open");
  }

  function resetReplay() {
    if (replayTimer !== null) {
      window.clearInterval(replayTimer);
      replayTimer = null;
    }
    replayPlaying = false;
    replayIndex = 0;
    replaySteps = [];
    document.body.classList.remove("is-replaying");
    const button = $("replay-button");
    button.setAttribute("aria-pressed", "false");
    $("replay-label").textContent = "重演时间线";
    const rows = $("timeline").querySelectorAll(".event-row");
    rows.forEach((row) => row.classList.remove("is-current", "is-visited"));
    $("replay-progress").textContent = rows.length
      ? `共 ${rows.length} 个位置`
      : "";
  }

  function finishReplay() {
    if (replayTimer !== null) {
      window.clearInterval(replayTimer);
      replayTimer = null;
    }
    replayPlaying = false;
    document.body.classList.remove("is-replaying");
    $("replay-button").setAttribute("aria-pressed", "false");
    $("replay-label").textContent = "再次重演";
    $("timeline")
      .querySelectorAll(".event-row")
      .forEach((row) => row.classList.remove("is-current"));
    $("replay-progress").textContent =
      `重演完成 · 共 ${replayIndex} 个位置；未执行代理或模型`;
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
    const step = replaySteps[replayIndex - 1] || {};
    $("replay-progress").textContent =
      `${replayIndex} / ${rows.length} · ${step.time_label || row.dataset.timeLabel || ""}`;
  }

  async function toggleReplay() {
    if (!currentCase || busy) return;
    if (replayPlaying) {
      resetReplay();
      return;
    }
    if (repetitionPlan(currentCase) && timelineViewMode !== "full") {
      timelineViewMode = "full";
      renderTimeline(currentCase);
      resetReplay();
    }
    setBusy(true);
    try {
      const payload = await api(
        `/api/cases/${encodeURIComponent(currentCase.case_id)}/replay`,
      );
      resetReplay();
      replaySteps = payload.replay.steps || [];
      const rows = $("timeline").querySelectorAll(".event-row");
      if (!rows.length || replaySteps.length !== rows.length) {
        throw new Error("只读重演清单与页面时间线不一致");
      }
      replayPlaying = true;
      document.body.classList.add("is-replaying");
      $("replay-button").setAttribute("aria-pressed", "true");
      $("replay-label").textContent = "停止重演";
      advanceReplay();
      replayTimer = window.setInterval(advanceReplay, 1150);
    } catch (error) {
      resetReplay();
      showToast(`无法重演：${error.message}`);
    } finally {
      setBusy(false);
    }
  }

  async function checkIntegrity() {
    if (busy) return;
    setBusy(true);
    try {
      const payload = await api("/api/integrity");
      const integrity = payload.integrity;
      showToast(
        `归档完整：${integrity.case_count} 案、${integrity.timeline_entry_count} 个位置，审计链与案例摘要一致。`,
      );
    } catch (error) {
      showToast(`归档校验失败：${error.message}`);
    } finally {
      setBusy(false);
    }
  }

  function bindEvents() {
    $("start-button").addEventListener("click", startSimulation);
    $("empty-start-button").addEventListener("click", startSimulation);
    $("refresh-button").addEventListener("click", async () => {
      if (busy) return;
      setBusy(true);
      try {
        await loadState({ selectSaved: false });
        showToast("已从本机归档刷新。");
      } catch (error) {
        showToast(`刷新失败：${error.message}`);
      } finally {
        setBusy(false);
      }
    });
    $("saved-cases").addEventListener("click", (event) => {
      const button = event.target.closest("[data-case-id]");
      if (button) selectCase(button.dataset.caseId);
    });
    $("timeline").addEventListener("click", (event) => {
      const row = event.target.closest("[data-entry-id]");
      if (row) openDetail(row.dataset.entryId);
    });
    $("timeline-view-switch").addEventListener("click", (event) => {
      const button = event.target.closest("[data-timeline-view]");
      if (!button || !currentCase || busy) return;
      timelineViewMode = button.dataset.timelineView;
      resetReplay();
      renderTimeline(currentCase);
    });
    $("replay-button").addEventListener("click", toggleReplay);
    $("integrity-button").addEventListener("click", checkIntegrity);
    $("close-detail").addEventListener("click", closeDetail);
    $("detail-dialog").addEventListener("click", (event) => {
      if (event.target === $("detail-dialog")) closeDetail();
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && replayPlaying) resetReplay();
    });
  }

  async function init() {
    bindEvents();
    refreshIcons();
    try {
      await loadState();
    } catch (error) {
      showToast(`工作台未能读取归档：${error.message}`);
      showEmpty();
    }
  }

  init();
})();
