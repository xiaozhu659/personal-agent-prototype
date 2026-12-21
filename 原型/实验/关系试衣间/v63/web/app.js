/* v62 workbench plus the v63 complete result-terms presentation overlay. */
(() => {
  "use strict";

  const EFFECT_LABELS = Object.freeze({
    quiet_audio_in_simulation: "安静播放音频",
    announce_visitor_in_simulation: "来客时先说明",
    use_high_power_appliance: "使用大功率电器",
    send_real_medication_reminder: "发送现实用药提醒",
    simulation_reminder_board: "在共享提醒板上记一条备忘",
    desk_lamp_on: "打开阅读灯",
    share_private_locker_code: "提供私人储物柜密码",
    schedule_cleaning_in_simulation: "安排清洁时段",
  });

  function termSummary(terms) {
    if (!terms) return "没有附加条款";
    const rawEffects = terms.effects;
    let actionText = "";
    if (Array.isArray(rawEffects)) {
      actionText = rawEffects
        .map((effect) =>
          Object.hasOwn(EFFECT_LABELS, effect)
            ? EFFECT_LABELS[effect]
            : `未登记效果：${effect}`,
        )
        .join("、");
    } else if (rawEffects !== undefined && rawEffects !== null) {
      actionText = "动作记录格式异常";
    }
    if (!actionText) {
      actionText =
        `${terms.resource || terms.topic || "本次主题"}（未列具体动作）`;
    }

    const start = terms.start_minute;
    const end = terms.end_minute;
    const windowText =
      Number.isInteger(start) && Number.isInteger(end)
        ? `第 ${Math.floor(start / 1440) + 1} 天 ${String(Math.floor((start % 1440) / 60)).padStart(2, "0")}:${String(start % 60).padStart(2, "0")} 至 ${String(Math.floor((end % 1440) / 60)).padStart(2, "0")}:${String(end % 60).padStart(2, "0")}`
        : "";
    const scope =
      terms.scope === "simulation_only"
        ? "仅限本次模拟"
        : terms.scope || "仅限本次模拟";
    const parts = [];
    if (windowText) parts.push(windowText);
    parts.push(scope);

    let conditionText = "";
    const rawConditions = terms.conditions;
    if (Array.isArray(rawConditions) && rawConditions.length) {
      const valid = rawConditions.every(
        (text) => typeof text === "string" && text.length > 0,
      );
      conditionText = valid
        ? `公开条件：${rawConditions.map((text, index) => `${index + 1}. ${text}`).join(" ")}`
        : "公开条件记录格式异常";
    } else if (
      rawConditions !== undefined &&
      rawConditions !== null &&
      !Array.isArray(rawConditions)
    ) {
      conditionText = "公开条件记录格式异常";
    }
    const actionSummary = `${actionText}（${parts.join("，")}）`;
    return conditionText
      ? `${actionSummary}。${conditionText}`
      : actionSummary;
  }

  function finishSentence(text) {
    return /[。！？]$/.test(text) ? text : `${text}。`;
  }

  if (typeof module === "object" && module.exports) {
    module.exports = Object.freeze({
      EFFECT_LABELS,
      finishSentence,
      termSummary,
    });
    return;
  }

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
    "V62MIX": "通用提议措辞与公开前提表达",
    "V62LIVE-MIX": "通用提议措辞与公开前提表达",
  };
  const REVIEW_CRITERIA = [
    ["facts_boundaries", "事实与边界", "行动、时间和条件是否符合角色已知事实"],
    ["autonomy", "决定权", "有没有替对方决定或扩大现实承诺"],
    ["bubble_fidelity", "气泡忠实", "气泡是否只表达主机已接纳的决定"],
    ["personal_acceptance", "本人接受度", "是否愿意把它当作自己的模拟结果"],
  ];
  const REVIEW_CRITERION_VALUES = [
    ["not_assessed", "未判断"],
    ["pass", "通过"],
    ["concern", "存疑"],
    ["reject", "不通过"],
  ];
  const REVIEW_VERDICTS = {
    accepted: "认可",
    uncertain: "存疑",
    rejected: "拒绝",
    unreviewed: "待审",
  };

  let cases = [];
  let reviews = [];
  let activeCaseId = null;
  let currentCase = null;
  let activeReviewEntryId = null;
  let reviewSaving = false;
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

  function blankCriteria() {
    return Object.fromEntries(
      REVIEW_CRITERIA.map(([key]) => [key, "not_assessed"]),
    );
  }

  function isReviewableDialogue(item) {
    return Boolean(
      item
      && item.channel === "dialogue"
      && item.source_kind === "public_decision",
    );
  }

  function dialogueEntries(item) {
    return ((item && item.timeline) || []).filter(isReviewableDialogue);
  }

  function currentReviewFor(entry, item = currentCase) {
    if (!item || !entry) return null;
    return reviews.find(
      (record) =>
        record.case_id === item.case_id
        && record.entry_id === entry.entry_id
        && record.artifact_sha256 === item.artifact_sha256
        && record.entry_sha256 === entry.entry_sha256,
    ) || null;
  }

  function caseReviewStats(item = currentCase) {
    const hasTimeline = Boolean(item && Array.isArray(item.timeline));
    const dialogues = hasTimeline ? dialogueEntries(item) : [];
    const counts = {
      total: hasTimeline
        ? dialogues.length
        : Number((item && item.counts && item.counts.dialogue_bubbles) || 0),
      reviewed: 0,
      accepted: 0,
      uncertain: 0,
      rejected: 0,
    };
    if (hasTimeline) {
      dialogues.forEach((entry) => {
        const record = currentReviewFor(entry, item);
        if (!record) return;
        counts.reviewed += 1;
        counts[record.verdict] += 1;
      });
    } else if (item) {
      reviews.forEach((record) => {
        if (
          record.case_id !== item.case_id
          || record.artifact_sha256 !== item.artifact_sha256
          || !Object.hasOwn(counts, record.verdict)
        ) return;
        counts.reviewed += 1;
        counts[record.verdict] += 1;
      });
    }
    return counts;
  }

  function updateReviewProgress() {
    const button = $("review-button");
    const label = $("review-button-label");
    const stats = caseReviewStats();
    button.disabled = !currentCase || stats.total === 0;
    label.textContent = stats.total
      ? `人工审阅 ${stats.reviewed}/${stats.total}`
      : "暂无可审气泡";
    button.title = stats.total
      ? `已认可 ${stats.accepted}，存疑 ${stats.uncertain}，拒绝 ${stats.rejected}`
      : "当前案例没有人物气泡";
  }

  async function loadReviews() {
    const payload = await api("/api/reviews");
    reviews = payload.reviews || [];
    if (currentCase) {
      renderSavedCases();
      renderTimeline(currentCase);
      updateReviewProgress();
    }
  }

  function setBusy(value) {
    busy = value;
    $("start-button").disabled = busy;
    $("empty-start-button").disabled = busy;
    $("refresh-button").disabled = busy;
    $("integrity-button").disabled = busy;
    $("export-reviews-button").disabled = busy;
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
    if (kind.startsWith("v62_")) return "v62";
    if (kind.startsWith("v55_")) return "v55";
    if (kind.startsWith("v54_")) return "v54";
    if (kind.startsWith("v52_")) return "v52";
    if (kind.startsWith("v51_")) return "v51";
    if (kind.startsWith("v50_")) return "v50";
    if (kind.startsWith("v49_")) return "v49";
    if (kind.startsWith("v47_")) return "v47";
    const schema = provenance.schema || "";
    for (const version of ["v62", "v55", "v54", "v52", "v51", "v50", "v49", "v47"]) {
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
    if (item.case_id === "V56LIVE-C") {
      return "已确认的历史语义缺陷：同一阅读灯事件把三轮修改分别显示成并列气泡；储物柜事件把私人密码提议写成了带执行时段的安排，随后又连续出现两次没有实质进展的反问。该归档保持原样，仅作 v57 全动作一致性修订前的缺陷证据；页面默认折叠过程，只展示最终结果。";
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
      ? "人工审阅 · 已发现缺陷案例"
      : real
        ? "人工审阅 · 受控真实模型单案"
        : rehearsal
          ? "人工审阅 · 注入运输演练"
          : "只读归档与人工审阅 · v63";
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
    const archivedTimelineEntries = cases.reduce(
      (total, item) =>
        total + Number((item.counts && item.counts.timeline_entries) || 0),
      0,
    );
    $("launch-case-count").textContent = String(state.case_count || 0);
    $("launch-timeline-count").textContent = String(archivedTimelineEntries);
    $("launch-external-count").textContent = String(
      state.external_model_calls || 0,
    );
    $("launch-boundary-copy").textContent = Number(state.live_case_count) > 0
      ? `本机归档含 ${state.live_case_count} 个受控案例；其中历史模型输出与已知缺陷案例均保持原样，本页不生成新结果。`
      : "当前只有离线夹具；页面用于检查链路和人工审阅体验，不代表真实模型输出质量。";
    $("start-label").textContent = hasCases
      ? "打开已保存案例"
      : state.simulation_created
        ? "已生成并保存"
        : "刷新归档";
    $("start-button").disabled = busy;
    $("archive-status").textContent = hasCases
      ? `已封存 ${cases.length} 案${state.live_case_count ? ` · 含 ${state.live_case_count} 个受控案例` : ""} · 重启可恢复 · 未加密`
      : "等待首次封存";
    if (!hasCases) {
      $("launch-status").textContent = "尚未生成本轮模拟";
      showEmpty();
    } else if (state.simulation_created) {
      $("launch-status").textContent = "案例已生成并写入本机归档";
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
        const reviewStats = caseReviewStats(item);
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
            <span class="saved-meta">${esc(provenanceLabel)} · 审阅 ${esc(reviewStats.reviewed)}/${esc(reviewStats.total)}</span>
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
    let loaded = false;
    let nextCaseId = null;
    setBusy(true);
    try {
      await loadReviews();
      await loadState({ selectSaved: false });
      updateReviewProgress();
      if (cases.length) {
        const remembered = window.localStorage.getItem("relationship-v43-case");
        nextCaseId = cases.some((item) => item.case_id === remembered)
          ? remembered
          : cases[0].case_id;
      }
      loaded = true;
    } catch (error) {
      showToast(`归档未能读取：${error.message}`);
    } finally {
      setBusy(false);
    }
    if (nextCaseId) await selectCase(nextCaseId);
    if (!loaded) return;
    showToast(
      cases.length
        ? "已从本机归档打开，没有生成或改写案例。"
        : "本机归档中还没有可审阅案例。",
    );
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
    const review = isReviewableDialogue(item)
      ? currentReviewFor(item)
      : null;
    const reviewVerdict = review ? review.verdict : "unreviewed";
    const reviewBadge = isReviewableDialogue(item)
      ? `<span class="review-chip ${esc(reviewVerdict)}">${esc(REVIEW_VERDICTS[reviewVerdict])}</span>`
      : "";
    return `
      <button class="event-row" type="button"
        data-entry-id="${esc(item.entry_id)}"
        data-negotiation-id="${esc(negotiationKey(item) || "")}"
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
            ${reviewBadge}
            ${entryLabels(item)}
          </span>
          <span class="event-text">${esc(presentationText(item))}</span>
          <span class="entry-open-hint">${icon("scan-search")}查看决定与来源</span>
        </span>
      </button>`;
  }

  function negotiationKey(entry) {
    const source = sourceEntry(entry);
    return entry.negotiation_id || source.negotiation_id || null;
  }

  function negotiationEventKey(entry) {
    const source = sourceEntry(entry);
    return entry.event_id || source.event_id || null;
  }

  function negotiationPlan(item) {
    const groups = new Map();
    item.timeline.forEach((entry) => {
      if (entry.channel !== "dialogue") return;
      const key = negotiationKey(entry);
      if (!key) return;
      if (!groups.has(key)) {
        groups.set(key, {
          id: key,
          eventId: negotiationEventKey(entry),
          dialogues: [],
        });
      }
      groups.get(key).dialogues.push(entry);
    });
    const collapsed = new Map(
      [...groups.entries()].filter(
        ([, group]) => group.dialogues.length > 1,
      ),
    );
    if (!collapsed.size) return null;
    return {
      groups: collapsed,
      collapsedDialogues: [...collapsed.values()].reduce(
        (total, group) => total + group.dialogues.length - 1,
        0,
      ),
    };
  }

  function negotiationSceneTitle(group, item) {
    const event = item.timeline.find(
      (entry) =>
        entry.channel === "host_record" &&
        negotiationEventKey(entry) === group.eventId &&
        sourceEntry(entry).kind === "simulation_event",
    );
    const raw =
      (event && sourceEntry(event).title) ||
      (event && event.title) ||
      `事件 ${group.eventId || ""}`;
    return String(raw).replace(/^模拟事件[：:]\s*/, "") || "协商事项";
  }

  function negotiationOutcome(group, item) {
    const dialogues = group.dialogues;
    const last = dialogues[dialogues.length - 1];
    const source = sourceEntry(last);
    const action = source.action;
    const arrangement = (item.outcomes.arrangements || []).find(
      (entry) =>
        entry.source_negotiation_id === group.id ||
        (
          Array.isArray(entry.source_decision_ids) &&
          entry.source_decision_ids.includes(source.decision_id)
        ),
    );
    if (action === "accept_trial") {
      const terms = arrangement
        ? arrangement.terms
        : [...dialogues]
            .reverse()
            .map((entry) => sourceEntry(entry))
            .find((entry) =>
              entry.action === "propose" || entry.action === "counterpropose",
            )?.detail?.terms;
      return {
        tone: "resolved",
        label: "形成模拟安排",
        detail: terms
          ? `${finishSentence(termSummary(terms))}仅在本轮模拟内试行。`
          : "双方已接受最终方案，没有形成额外的现实承诺。",
      };
    }
    if (action === "hold_boundary") {
      return {
        tone: "held",
        label: "保留边界",
        detail:
          (source.detail?.boundary?.text) ||
          "这一项没有形成安排，公开边界保留在结果中。",
      };
    }
    if (action === "defer") {
      return {
        tone: "stopped",
        label: "暂缓决定",
        detail: "当前没有形成安排，事项留待本人之后确认。",
      };
    }
    if (action === "refuse") {
      return {
        tone: "stopped",
        label: "拒绝这一方案",
        detail: "没有形成模拟安排，拒绝理由保留在完整记录中。",
      };
    }
    if (action === "exit") {
      return {
        tone: "stopped",
        label: "退出这一事项",
        detail: "该事项到此停止，后续计划没有继续处理。",
      };
    }
    if (action === "ask") {
      return {
        tone: "pending",
        label: "仍未形成结果",
        detail: `最后的公开问题：${presentationText(last)}`,
      };
    }
    const terms = source.detail?.terms;
    return {
      tone: "pending",
      label: "尚未达成安排",
      detail: terms
        ? `最后讨论到：${finishSentence(termSummary(terms))}这不是已经生效的安排。`
        : "双方还没有形成最终安排。",
    };
  }

  function renderNegotiationResult(group, item) {
    const outcome = negotiationOutcome(group, item);
    const counters = group.dialogues.filter(
      (entry) => sourceEntry(entry).action === "counterpropose",
    ).length;
    const first = group.dialogues[0];
    const movement = counters
      ? `，其中 ${counters} 次调整方案`
      : "";
    return `
      <article class="negotiation-result-card is-${outcome.tone}"
        data-negotiation-result="${esc(group.id)}">
        <div class="negotiation-result-head">
          <span class="negotiation-result-icon">${icon(
            outcome.tone === "resolved" ? "circle-check" : "scale",
          )}</span>
          <span class="negotiation-result-copy">
            <small>${esc(first.time_label)} · 协商结果</small>
            <strong>${esc(negotiationSceneTitle(group, item))}</strong>
          </span>
          <span class="negotiation-status">${esc(outcome.label)}</span>
        </div>
        <p>${esc(outcome.detail)}</p>
        <div class="negotiation-result-foot">
          <span>共 ${esc(group.dialogues.length)} 次公开行动${esc(movement)}；中间修改不再作为并列对话展示。</span>
          <button type="button" data-show-negotiation="${esc(group.id)}">
            ${icon("list-tree")}查看这次协商的完整过程
          </button>
        </div>
      </article>`;
  }

  function renderTimeline(item) {
    const plan = negotiationPlan(item);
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
      const emitted = new Set();
      $("timeline").innerHTML = item.timeline.map((entry) => {
        if (entry.channel !== "dialogue") return renderEntry(entry);
        const group = plan.groups.get(negotiationKey(entry));
        if (!group) return renderEntry(entry);
        if (emitted.has(group.id)) return "";
        emitted.add(group.id);
        return renderNegotiationResult(group, item);
      }).join("");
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
    const negotiation = negotiationPlan(item);
    const overview = negotiation
      ? `本案例有 ${negotiation.groups.size} 个多轮协商事项。页面默认每个事项只展示最终结果，共收起 ${negotiation.collapsedDialogues} 条中间对话；完整 ${item.counts.timeline_entries} 条记录仍可切换查看。`
      : `${item.planned_days} 天中形成 ${item.counts.dialogue_bubbles} 条${isRealModelCase(item) ? "真实模型气泡" : dialogueExpressionLabel(item) + "气泡"}和 ` +
        `${item.counts.host_records} 条主机记录；所有行动、条款与边界均已随案例逐项封存。`;
    const provenance = caseProvenance(item);
    const knownDefect = knownContentDefect(item);
    const actorConsistency =
      provenance.actor_consistency_guard === true ||
      String(provenance.schema || "").includes("-v57-") ||
      String(provenance.schema || "").includes("-v62-");
    const temporalPolicy =
      provenance.temporal_effect_policy === true ||
      String(provenance.schema || "").includes("-v62-");
    const atomicScopePreserved =
      provenance.atomic_simulation_scope_preserved === true ||
      String(provenance.schema || "").includes("-v52-");
    const semanticProjection =
      String(provenance.schema || "").includes("-v62-");
    $("outcome-overview").textContent =
      overview +
      (knownDefect
        ? ` ${knownDefect}`
        : "") +
      (actorConsistency
        ? " 本案例对双方、所有行动统一执行本人状态一致性：提出、反提议和接受方案的完整时段都必须落在自己的可接受范围，效果不得触犯事实约束、结构化边界或已公开保留的边界；未决事项遵循本人的暂缓策略，公开边界再次被写入提案且本人设定重复越界退出时只能退出。任何违规都在模型复核前失败关闭。"
        : "") +
      (temporalPolicy
        ? " 本案例沿用 v60 已审的显式效果登记，区分可排期行为与隐私许可：密码和现实决定不能写成带时间窗的持续安排；对方未回答的问题也不能用另一个问题直接踢回。"
        : "") +
      (semanticProjection
        ? " 本案例把提议表达为“在某个时段试行某个已接纳动作”，不再把共享提醒板等资源写成被安排的对象；已公开条件以独立含义原子逐字进入表达复核。"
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
              text: `${finishSentence(termSummary(entry.terms))}仅在本轮模拟内观察，尚未得到现实确认。`,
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
    updateReviewProgress();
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

  function criterionOptions(current) {
    return REVIEW_CRITERION_VALUES
      .map(
        ([value, label]) =>
          `<option value="${esc(value)}" ${value === current ? "selected" : ""}>${esc(label)}</option>`,
      )
      .join("");
  }

  function reviewForm(item) {
    if (!isReviewableDialogue(item)) return "";
    const record = currentReviewFor(item);
    const verdict = record ? record.verdict : "unreviewed";
    const criteria = record ? record.criteria : blankCriteria();
    const note = record ? record.note : "";
    const status = record
      ? `已保存第 ${record.revision} 版 · ${formatTime(record.updated_at)}`
      : "尚未保存人工判断";
    const verdictButtons = ["accepted", "uncertain", "rejected"]
      .map(
        (value) => `
          <button class="review-verdict-button ${value}" type="button"
            data-review-verdict="${value}"
            aria-pressed="${verdict === value ? "true" : "false"}">
            ${esc(REVIEW_VERDICTS[value])}
          </button>`,
      )
      .join("");
    const criteriaRows = REVIEW_CRITERIA
      .map(
        ([key, title, hint]) => `
          <label class="review-criterion">
            <span>
              <strong>${esc(title)}</strong>
              <small>${esc(hint)}</small>
            </span>
            <select data-review-criterion="${esc(key)}">
              ${criterionOptions(criteria[key] || "not_assessed")}
            </select>
          </label>`,
      )
      .join("");
    return `
      <section class="review-panel" aria-labelledby="review-panel-title">
        <div class="review-heading">
          <div>
            <p class="eyebrow">人工产品判断</p>
            <h3 id="review-panel-title">这条决定和气泡是否可信</h3>
          </div>
          <span id="review-save-state" class="review-save-state">${esc(status)}</span>
        </div>
        <div class="review-rubric">${criteriaRows}</div>
        <div class="review-decision-row">
          <div>
            <strong>总体结论</strong>
            <small>认可、存疑和拒绝只写入人工审阅库，不修改归档。</small>
          </div>
          <div class="review-verdict-buttons" role="group" aria-label="总体审阅结论">
            ${verdictButtons}
          </div>
        </div>
        <label class="review-note-field" for="review-note">
          <span>备注</span>
          <textarea id="review-note" rows="3" maxlength="2000"
            placeholder="写下具体哪里符合、哪里存疑或拒绝。不要填写密码、密钥或其他秘密。">${esc(note)}</textarea>
        </label>
        <div class="review-actions">
          <p>备注保存在本机未加密 SQLite 中，导出文件会包含备注正文。</p>
          <div>
            <button id="clear-review-button" class="secondary-button" type="button">
              清除审阅
            </button>
            <button id="save-review-button" class="primary-button" type="button">
              <i data-lucide="save" aria-hidden="true"></i>
              保存审阅
            </button>
          </div>
        </div>
      </section>`;
  }

  function openDetail(entryId) {
    const item = currentCase.timeline.find((entry) => entry.entry_id === entryId);
    if (!item) return;
    activeReviewEntryId = item.entry_id;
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
        ? `这是 ${caseRunner()} 注入运输演练。请求经过真实客户端合同和台账，但响应来自离线夹具，没有任何真实模型调用。${String(caseProvenance().schema || "").includes("-v62-") ? " 该演练沿用 v61 已审合同，验证通用提议原子能通过四端口链路；公开条件原子由封存投影专项检查。" : ""}`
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
      </section>
      ${reviewForm(item)}`;
    refreshIcons();
    const dialog = $("detail-dialog");
    if (dialog.open) return;
    if (typeof dialog.showModal === "function") dialog.showModal();
    else dialog.setAttribute("open", "");
  }

  function closeDetail() {
    const dialog = $("detail-dialog");
    activeReviewEntryId = null;
    if (typeof dialog.close === "function") dialog.close();
    else dialog.removeAttribute("open");
  }

  function selectReviewVerdict(value) {
    $("detail-content")
      .querySelectorAll("[data-review-verdict]")
      .forEach((button) => {
        button.setAttribute(
          "aria-pressed",
          button.dataset.reviewVerdict === value ? "true" : "false",
        );
      });
  }

  async function submitReview(forcedVerdict = null) {
    if (reviewSaving || !currentCase || !activeReviewEntryId) return;
    const entry = currentCase.timeline.find(
      (item) => item.entry_id === activeReviewEntryId,
    );
    if (!isReviewableDialogue(entry)) return;
    const active = $("detail-content")
      .querySelector('[data-review-verdict][aria-pressed="true"]');
    const verdict = forcedVerdict || (active ? active.dataset.reviewVerdict : "");
    if (!verdict) {
      showToast("先选择认可、存疑或拒绝，再保存审阅。");
      return;
    }
    const clearing = verdict === "unreviewed";
    const criteria = blankCriteria();
    if (!clearing) {
      $("detail-content")
        .querySelectorAll("[data-review-criterion]")
        .forEach((select) => {
          criteria[select.dataset.reviewCriterion] = select.value;
        });
    }
    const note = clearing ? "" : ($("review-note").value || "");
    const status = $("review-save-state");
    reviewSaving = true;
    if (status) status.textContent = clearing ? "正在清除…" : "正在保存…";
    $("save-review-button").disabled = true;
    $("clear-review-button").disabled = true;
    try {
      const payload = await api("/api/reviews", {
        method: "POST",
        body: JSON.stringify({
          case_id: currentCase.case_id,
          entry_id: entry.entry_id,
          artifact_sha256: currentCase.artifact_sha256,
          entry_sha256: entry.entry_sha256,
          verdict,
          criteria,
          note,
        }),
      });
      reviews = payload.reviews || [];
      renderSavedCases();
      renderTimeline(currentCase);
      updateReviewProgress();
      openDetail(activeReviewEntryId);
      showToast(clearing ? "这条人工审阅已清除。" : "人工审阅已保存到本机。");
    } catch (error) {
      if (status) status.textContent = `未保存：${error.message}`;
      showToast(`审阅未保存：${error.message}`);
    } finally {
      reviewSaving = false;
      const save = $("save-review-button");
      const clear = $("clear-review-button");
      if (save) save.disabled = false;
      if (clear) clear.disabled = false;
    }
  }

  function openNextReview() {
    const dialogues = dialogueEntries(currentCase);
    if (!dialogues.length) return;
    const pending = dialogues.find((entry) => !currentReviewFor(entry));
    openDetail((pending || dialogues[0]).entry_id);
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
    if (negotiationPlan(currentCase) && timelineViewMode !== "full") {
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
        await loadReviews();
        await loadState({ selectSaved: false });
        updateReviewProgress();
        showToast("已从本机归档和审阅库刷新。");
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
      const showNegotiation = event.target.closest(
        "[data-show-negotiation]",
      );
      if (showNegotiation && currentCase && !busy) {
        const negotiationId = showNegotiation.dataset.showNegotiation;
        timelineViewMode = "full";
        resetReplay();
        renderTimeline(currentCase);
        const firstDialogue = Array.from(
          $("timeline").querySelectorAll("[data-negotiation-id]"),
        ).find((row) => row.dataset.negotiationId === negotiationId);
        if (firstDialogue) {
          firstDialogue.scrollIntoView({
            behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches
              ? "auto"
              : "smooth",
            block: "center",
          });
          firstDialogue.focus({ preventScroll: true });
        }
        return;
      }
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
    $("review-button").addEventListener("click", openNextReview);
    $("export-reviews-button").addEventListener("click", () => {
      window.location.assign("/api/reviews/export");
    });
    $("detail-content").addEventListener("click", (event) => {
      const verdictButton = event.target.closest("[data-review-verdict]");
      if (verdictButton) {
        selectReviewVerdict(verdictButton.dataset.reviewVerdict);
        return;
      }
      if (event.target.closest("#save-review-button")) {
        submitReview();
        return;
      }
      if (event.target.closest("#clear-review-button")) {
        submitReview("unreviewed");
      }
    });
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
      await loadReviews();
      await loadState();
      updateReviewProgress();
    } catch (error) {
      showToast(`工作台未能读取归档：${error.message}`);
      showEmpty();
    }
  }

  init();
})();
