const state = {
  parent: null,
  currentBranch: null,
};

const byId = (id) => document.getElementById(id);

function node(tag, className, text) {
  const element = document.createElement(tag);
  if (className) {
    element.className = className;
  }
  if (text !== undefined && text !== null) {
    element.textContent = text;
  }
  return element;
}

function icons() {
  if (window.lucide && typeof window.lucide.createIcons === "function") {
    window.lucide.createIcons();
  }
}

async function requestJson(url, options) {
  const response = await fetch(url, options);
  let body;
  try {
    body = await response.json();
  } catch {
    throw new Error("本机服务返回了无法读取的内容");
  }
  if (!response.ok || body.ok === false) {
    const detail = body.error || body;
    const error = new Error(detail.message || "请求未完成");
    error.code = detail.code || "REQUEST_FAILED";
    throw error;
  }
  return body;
}

function minuteLabel(value) {
  if (!Number.isInteger(value)) {
    return "—";
  }
  const hour = String(Math.floor(value / 60)).padStart(2, "0");
  const minute = String(value % 60).padStart(2, "0");
  return `${hour}:${minute}`;
}

function renderParent(parent) {
  state.parent = parent;
  byId("parent-title").textContent = parent.title;
  byId("parent-meta").textContent =
    `${parent.case_id} · ${parent.provenance.model_id} · 同模型复核不是独立裁判`;
  byId("checkpoint-label").textContent = "第1天 19:00 · 提议前";
  byId("public-count").textContent = `${parent.timeline.length} 个公开位置`;
  byId("parent-calls").textContent =
    `${parent.provenance.external_model_calls} 次`;
  byId("before-condition").textContent = parent.original_condition;
  byId("original-condition-summary").textContent =
    parent.original_condition;
  renderTimeline(byId("parent-timeline"), parent.timeline, null);
  renderOutcome(byId("parent-outcome"), parent.arrangements);
}

function renderTimeline(container, timeline, changedIndexes) {
  container.replaceChildren();
  timeline.forEach((entry, index) => {
    const changed = changedIndexes && changedIndexes.has(index);
    const item = node(
      "div",
      `timeline-item ${entry.channel}${changed ? " changed" : ""}`,
    );
    item.append(node("time", "timeline-time", entry.time_label));
    const copy = node("div", "timeline-copy");
    const speaker = entry.channel === "dialogue"
      ? entry.speaker_name || "人物"
      : entry.title || "主机记录";
    copy.append(node("strong", "", speaker));
    copy.append(node("p", "", entry.text));
    item.append(copy);
    container.append(item);
  });
}

function renderOutcome(container, arrangements) {
  container.replaceChildren();
  if (!arrangements || arrangements.length === 0) {
    container.append(node("span", "", "没有形成模拟内安排"));
    return;
  }
  const arrangement = arrangements[0];
  container.append(node("strong", "", "最终模拟内安排"));
  const time = `${minuteLabel(arrangement.start_minute)}–${minuteLabel(arrangement.end_minute)}`;
  container.append(node(
    "div",
    "",
    `${arrangement.resource || "共享事项"} · ${time} · ${(arrangement.effects || []).join("、") || "无登记效果"}`,
  ));
  const condition = node(
    "div",
    "",
    `公开条件：${(arrangement.conditions || []).join("；") || "无"}`,
  );
  condition.style.marginTop = "6px";
  container.append(condition);
}

function renderSaved(branches) {
  const container = byId("saved-branches");
  container.replaceChildren();
  if (!branches.length) {
    container.append(node(
      "p",
      "empty-saved",
      "还没有离线分支。输入一项修改后运行，结果会追加在这里。",
    ));
    return;
  }
  branches.forEach((branch) => {
    const button = node("button", "saved-button");
    button.type = "button";
    button.append(node("strong", "", branch.branch_id));
    button.append(node("span", "", branch.after));
    button.addEventListener("click", async () => {
      try {
        const result = await requestJson(`/api/branches/${branch.branch_id}`);
        renderBranch(result.branch);
        byId("branch-view").scrollIntoView({ behavior: "smooth", block: "start" });
      } catch (error) {
        showError(error.message);
      }
    });
    container.append(button);
  });
}

function changedDialogueIndexes(parent, child) {
  const parentDialogue = parent.timeline.filter(
    (entry) => entry.channel === "dialogue",
  );
  const childDialogue = child.timeline.filter(
    (entry) => entry.channel === "dialogue",
  );
  const changed = new Set();
  let dialogueIndex = 0;
  child.timeline.forEach((entry, timelineIndex) => {
    if (entry.channel !== "dialogue") {
      return;
    }
    const before = parentDialogue[dialogueIndex];
    const after = childDialogue[dialogueIndex];
    if (!before || !after || before.text !== after.text) {
      changed.add(timelineIndex);
    }
    dialogueIndex += 1;
  });
  return changed;
}

function renderBranch(branch) {
  if (!state.parent) {
    return;
  }
  state.currentBranch = branch;
  byId("branch-view").hidden = false;
  byId("branch-id-label").textContent = branch.branch_id;
  byId("child-heading").textContent = branch.branch_id;
  byId("changed-condition-summary").textContent = branch.change.after;
  byId("fixture-calls").textContent =
    `${branch.execution.fixture_requests_reported} 次`;
  byId("real-calls").textContent =
    String(branch.execution.real_model_calls);
  byId("branch-digest").textContent =
    `artifact ${branch.artifact_sha256}`;
  renderTimeline(
    byId("child-timeline"),
    branch.timeline,
    changedDialogueIndexes(state.parent, branch),
  );
  renderOutcome(byId("child-outcome"), branch.outcomes.arrangements);
  byId("form-state").textContent = `已保存 ${branch.branch_id}`;
  icons();
}

function showError(message) {
  const error = byId("form-error");
  error.textContent = message;
  error.hidden = false;
  byId("form-state").textContent = "未创建分支";
}

function clearError() {
  byId("form-error").hidden = true;
  byId("form-error").textContent = "";
}

async function refreshState() {
  const data = await requestJson("/api/state");
  renderParent(data.parent);
  renderSaved(data.branches);
  if (data.latest_branch_id) {
    const latest = await requestJson(`/api/branches/${data.latest_branch_id}`);
    renderBranch(latest.branch);
  }
  icons();
}

async function submitBranch(event) {
  event.preventDefault();
  clearError();
  const input = byId("condition-input");
  const condition = input.value.trim();
  if (!condition) {
    showError("请先输入修改后的公开条件");
    input.focus();
    return;
  }
  const button = byId("run-button");
  button.disabled = true;
  byId("form-state").textContent = "正在离线复跑";
  try {
    const result = await requestJson("/api/branches", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        parent_case_id: "V65LIVE-COND",
        checkpoint_id: "before:life-entry-0002",
        condition,
      }),
    });
    renderBranch(result.record);
    const fresh = await requestJson("/api/state");
    renderSaved(fresh.branches);
    const health = await requestJson("/api/health");
    byId("footer-health").textContent =
      `${health.workbench_revision} · 分支 ${health.branch_count} 条`;
    byId("branch-view").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (error) {
    showError(error.message);
  } finally {
    button.disabled = false;
  }
}

async function init() {
  byId("branch-form").addEventListener("submit", submitBranch);
  byId("condition-input").addEventListener("input", (event) => {
    byId("character-count").textContent =
      `${event.target.value.length} / 240`;
    clearError();
  });
  try {
    const health = await requestJson("/api/health");
    byId("footer-health").textContent =
      `${health.workbench_revision} · 分支 ${health.branch_count} 条`;
    await refreshState();
  } catch (error) {
    showError(error.message);
    byId("footer-health").textContent = "本机服务不可用";
  }
  icons();
}

document.addEventListener("DOMContentLoaded", init);
