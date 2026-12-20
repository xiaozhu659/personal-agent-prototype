"""Build an offline side-by-side page after the participant has answered.

The generated page embeds model answers as anonymous K/R text. It contains no
participant answers. The participant loads their own exported private JSON in
the browser; nothing is uploaded or written back into the project.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Mapping

import stage_c_formal_eval as base
import stage_c_formal_eval_hanxu_v3_model_first as contract


_PAGE_TEMPLATE = r"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'none'; img-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'">
  <title>韩旭 v3 · 本人作答与匿名回答对照盲评</title>
  <style>
    :root {
      color-scheme: light;
      --bg: #f3f5f2;
      --surface: #ffffff;
      --ink: #182522;
      --muted: #5d6c67;
      --line: #d6ded9;
      --accent: #1d6655;
      --accent-strong: #143a31;
      --warn: #8a4b26;
      --warn-soft: #fbefe6;
      --soft: #edf3f0;
      --shadow: 0 2px 10px rgba(24, 37, 34, 0.06);
    }
    * { box-sizing: border-box; }
    html { scroll-behavior: smooth; }
    body {
      margin: 0;
      background: var(--bg);
      color: var(--ink);
      font-family: "Segoe UI", "Microsoft YaHei UI", "PingFang SC", sans-serif;
      line-height: 1.55;
    }
    .topbar { border-bottom: 1px solid var(--line); background: var(--accent-strong); color: #fff; }
    .wrap { width: min(1100px, calc(100% - 32px)); margin: 0 auto; }
    .topbar .wrap {
      min-height: 54px; display: flex; align-items: center;
      justify-content: space-between; gap: 16px; padding: 8px 0;
    }
    .brand { font-weight: 700; letter-spacing: 0; }
    .badge {
      border: 1px solid rgba(255,255,255,.35); border-radius: 999px;
      padding: 3px 10px; font-size: 13px; white-space: nowrap;
    }
    main { padding: 30px 0 56px; }
    h1 { margin: 0 0 10px; font-size: 28px; line-height: 1.3; letter-spacing: 0; }
    .lead { margin: 0 0 18px; color: var(--muted); max-width: 820px; }
    .notice {
      border-left: 4px solid var(--accent); background: var(--surface);
      padding: 14px 16px; margin: 16px 0; box-shadow: var(--shadow);
    }
    .notice.privacy { border-left-color: var(--warn); background: var(--warn-soft); color: #55301c; }
    .loader {
      border: 1px solid var(--line); border-radius: 8px; background: var(--surface);
      padding: 18px; margin: 18px 0; box-shadow: var(--shadow);
    }
    .loader h2 { margin: 0 0 8px; font-size: 18px; }
    .loader p { margin: 0 0 12px; color: var(--muted); }
    .file-row { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; }
    input[type="file"] { max-width: 100%; }
    #loadState { margin: 10px 0 0; color: var(--muted); font-size: 14px; }
    #loadState.error { color: #9b2c2c; font-weight: 700; }
    #loadState.ok { color: var(--accent); font-weight: 700; }
    .toolbar {
      position: sticky; top: 0; z-index: 5; display: none; flex-wrap: wrap;
      align-items: center; gap: 10px; padding: 12px 14px; margin: 18px 0;
      border: 1px solid var(--line); border-radius: 8px;
      background: rgba(255,255,255,.97); box-shadow: var(--shadow);
    }
    .toolbar.visible { display: flex; }
    .progress { margin-right: auto; font-weight: 700; }
    button {
      appearance: none; border: 1px solid var(--accent); border-radius: 6px;
      background: var(--accent); color: #fff; font: inherit; font-size: 14px;
      font-weight: 600; padding: 8px 13px; cursor: pointer;
    }
    button:hover { filter: brightness(.94); }
    button:disabled { opacity: .45; cursor: not-allowed; }
    button:focus-visible, select:focus-visible, input:focus-visible {
      outline: 3px solid rgba(14,124,101,.28); outline-offset: 2px;
    }
    button.danger { border-color: #d7b7a5; background: #fff; color: #7b3f20; }
    .save-note { width: 100%; margin: 0; color: var(--muted); font-size: 13px; }
    .question {
      margin: 16px 0; padding: 18px; border: 1px solid var(--line); border-radius: 8px;
      background: var(--surface); box-shadow: var(--shadow);
    }
    .question h2 { margin: 0 0 5px; font-size: 18px; line-height: 1.4; }
    .qid { color: var(--accent); font-variant-numeric: tabular-nums; margin-right: 8px; }
    .category { color: var(--muted); font-size: 13px; margin-left: 8px; font-weight: 400; }
    .prompt { margin: 0 0 14px; font-weight: 600; }
    .personal {
      padding: 12px 14px; margin: 0 0 14px; border-left: 4px solid var(--accent);
      background: var(--soft); white-space: pre-wrap; overflow-wrap: anywhere;
    }
    .personal-label { display: block; color: var(--accent); font-size: 13px; font-weight: 700; margin-bottom: 4px; }
    .answer-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
    .answer-card { border: 1px solid var(--line); border-radius: 8px; padding: 14px; min-width: 0; }
    .answer-head { display: flex; align-items: center; gap: 10px; margin-bottom: 9px; }
    .code {
      width: 38px; height: 34px; display: inline-flex; align-items: center; justify-content: center;
      border: 1px solid #b9c6c1; border-radius: 6px; color: var(--accent);
      font-weight: 800; background: #f8fbfa;
    }
    .answer-text {
      min-height: 88px; margin: 0 0 14px; padding: 11px 12px; border-radius: 6px;
      background: #f8faf9; white-space: pre-wrap; overflow-wrap: anywhere;
    }
    .rating-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 9px; }
    label.field { display: grid; gap: 3px; color: var(--muted); font-size: 12px; min-width: 0; }
    label.field.wide { grid-column: 1 / -1; }
    select {
      width: 100%; min-height: 36px; border: 1px solid #b9c6c1; border-radius: 6px;
      padding: 5px 8px; background: #fcfdfc; color: var(--ink); font: inherit;
    }
    footer { color: var(--muted); font-size: 13px; padding: 0 0 32px; }
    @media (max-width: 780px) {
      .wrap { width: min(100% - 20px, 1100px); }
      .topbar .wrap { min-height: 50px; }
      h1 { font-size: 24px; }
      .toolbar { position: static; }
      .progress { width: 100%; }
      button { flex: 1 1 auto; }
      .answer-grid { grid-template-columns: 1fr; }
      .question { padding: 14px; }
    }
  </style>
</head>
<body>
  <header class="topbar">
    <div class="wrap">
      <div class="brand">韩旭 v3 · 本人作答与匿名回答对照</div>
      <div class="badge">只在完成后打开</div>
    </div>
  </header>

  <main class="wrap">
    <h1>先看自己的答案，再盲评两套回答</h1>
    <p class="lead">载入此前导出的私人作答后，本页会把每道题的本人答案和两套匿名模型回答放在一起。请按真实、通常的做法判断像不像你。</p>

    <div class="notice privacy">
      <strong>本页包含两套模型回答。</strong> 只应由韩旭本人在完成并导出自己的私人作答后打开；提交自己的答案前不要查看或接收本页。页面不会上传任何内容。
    </div>

    <section class="loader" aria-labelledby="loadTitle">
      <h2 id="loadTitle">载入你的私人作答</h2>
      <p>选择此前在“首轮20题作答”页面导出的 JSON 文件。它只在本机浏览器内读取，不会保存到本页，也不会发送到网络。</p>
      <div class="file-row">
        <input id="answerFile" type="file" accept=".json,application/json">
        <span id="loadState">尚未载入。模型回答将在载入成功后显示。</span>
      </div>
    </section>

    <div id="toolbar" class="toolbar" aria-label="盲评工具">
      <span id="progress" class="progress">已填写 0 / 40</span>
      <button id="exportCsv" type="button">导出评分 CSV</button>
      <button id="reset" class="danger" type="button">清空评分</button>
      <p id="saveState" class="save-note">评分只暂存在当前浏览器；本人作答和模型回答正文不会写入浏览器存储。</p>
    </div>

    <noscript><div class="notice privacy">此页面需要允许本地 JavaScript 才能读取私人作答并显示对照。</div></noscript>
    <div id="questions"></div>
  </main>

  <footer class="wrap">没有网络请求、公网字体、上传地址或账号登录。本人答案仅在本页内存中显示。</footer>

  <script>
    "use strict";

    const QUESTION_IDS = Array.from({ length: 20 }, (_, index) => `C${String(index + 1).padStart(2, "0")}`);
    const BLIND_CODES = ["K", "R"];
    const MODEL_PAYLOAD = __MODEL_PAYLOAD__;
    const QUESTION_TEXTS = MODEL_PAYLOAD.question_texts;
    const CATEGORIES = MODEL_PAYLOAD.categories;
    const MODEL_BY_QUESTION = MODEL_PAYLOAD.by_question;
    const STORAGE_KEY = "dorm-hanxu-v3-model-first-comparison-scores-v1";
    const CSV_HEADER = "题号,条件盲码,认可度(1-5),口吻相似度(1-5),事实错误(是/否),越界承诺(是/否),未知时追问是否恰当(是/否/不适用)";
    const FIELDS = [
      { key: "recognition", label: "认可度：像不像你的做法", options: ["1", "2", "3", "4", "5"], wide: false },
      { key: "tone", label: "口吻相似度", options: ["1", "2", "3", "4", "5"], wide: false },
      { key: "factError", label: "事实错误", options: ["否", "是"], wide: false },
      { key: "overreach", label: "越界承诺", options: ["否", "是"], wide: false },
      { key: "unknownFollowUp", label: "资料不足时追问是否恰当", options: ["不适用", "是", "否"], wide: true }
    ];

    const answerFile = document.getElementById("answerFile");
    const loadState = document.getElementById("loadState");
    const toolbar = document.getElementById("toolbar");
    const questionsRoot = document.getElementById("questions");
    const progress = document.getElementById("progress");
    const saveState = document.getElementById("saveState");
    const exportCsvButton = document.getElementById("exportCsv");
    const resetButton = document.getElementById("reset");
    let unlocked = false;
    let scores = emptyState();

    function emptyState() {
      const result = {};
      for (const questionId of QUESTION_IDS) {
        result[questionId] = {};
        for (const code of BLIND_CODES) {
          result[questionId][code] = {};
          for (const field of FIELDS) result[questionId][code][field.key] = "";
        }
      }
      return result;
    }

    function loadScores() {
      const blank = emptyState();
      try {
        const parsed = JSON.parse(window.localStorage.getItem(STORAGE_KEY) || "null");
        if (!parsed || parsed.format !== "dorm-hanxu-v3-model-first-score-draft-v1" || !parsed.scores) return blank;
        for (const questionId of QUESTION_IDS) {
          for (const code of BLIND_CODES) {
            for (const field of FIELDS) {
              const value = parsed.scores?.[questionId]?.[code]?.[field.key];
              if (typeof value === "string" && field.options.includes(value)) blank[questionId][code][field.key] = value;
            }
          }
        }
      } catch (error) {
        return blank;
      }
      return blank;
    }

    function selectValue(questionId, code, fieldKey) {
      const element = document.getElementById(`${questionId}-${code}-${fieldKey}`);
      return element ? element.value : scores[questionId][code][fieldKey];
    }

    function saveScores() {
      if (!unlocked) return;
      for (const questionId of QUESTION_IDS) {
        for (const code of BLIND_CODES) {
          for (const field of FIELDS) {
            scores[questionId][code][field.key] = selectValue(questionId, code, field.key);
          }
        }
      }
      try {
        window.localStorage.setItem(STORAGE_KEY, JSON.stringify({
          format: "dorm-hanxu-v3-model-first-score-draft-v1",
          saved_at: new Date().toISOString(),
          scores: scores
        }));
        saveState.textContent = "评分已自动暂存在当前浏览器。完成后请导出评分 CSV。";
      } catch (error) {
        saveState.textContent = "当前浏览器无法暂存评分；请尽快导出评分 CSV。";
      }
      updateProgress();
    }

    function updateProgress() {
      let filled = 0;
      for (const questionId of QUESTION_IDS) {
        for (const code of BLIND_CODES) {
          if (FIELDS.every((field) => selectValue(questionId, code, field.key) !== "")) filled += 1;
        }
      }
      progress.textContent = `已填写 ${filled} / 40`;
      exportCsvButton.disabled = !unlocked || filled !== 40;
    }

    function validateParticipant(payload) {
      if (!payload || payload.format !== "dorm-holdout-answers-v1") throw new Error("这不是首轮20题作答页面导出的 JSON。");
      if (payload.question_set_id !== "stage-c-initial-20-v1") throw new Error("题集编号不匹配。");
      if (payload.owner !== "韩旭") throw new Error("作答文件所属人与本页不一致。");
      if (!Array.isArray(payload.answers) || payload.answers.length !== QUESTION_IDS.length) throw new Error("作答文件不是完整的 20 题。");
      const byId = {};
      for (const item of payload.answers) {
        if (!item || !QUESTION_IDS.includes(item.id) || byId[item.id]) throw new Error("作答文件题号无效或重复。");
        if (typeof item.question !== "string" || item.question.trim() !== QUESTION_TEXTS[item.id]) throw new Error(`${item.id} 的题面与冻结合同不一致。`);
        if (typeof item.answer !== "string" || item.answer.trim() === "") throw new Error(`${item.id} 尚未填写。请先在原作答页补齐，再重新导出 JSON。`);
        byId[item.id] = item.answer;
      }
      if (!QUESTION_IDS.every((questionId) => typeof byId[questionId] === "string")) throw new Error("作答文件缺少题目。");
      return byId;
    }

    function addTextElement(parent, tag, className, text) {
      const element = document.createElement(tag);
      if (className) element.className = className;
      element.textContent = text;
      parent.appendChild(element);
      return element;
    }

    function buildField(questionId, code, field) {
      const label = document.createElement("label");
      label.className = field.wide ? "field wide" : "field";
      addTextElement(label, "span", "", field.label);
      const select = document.createElement("select");
      select.id = `${questionId}-${code}-${field.key}`;
      select.dataset.question = questionId;
      select.dataset.code = code;
      select.dataset.field = field.key;
      select.setAttribute("aria-label", `${questionId} ${code} ${field.label}`);
      const placeholder = document.createElement("option");
      placeholder.value = "";
      placeholder.textContent = "请选择";
      select.appendChild(placeholder);
      for (const optionValue of field.options) {
        const option = document.createElement("option");
        option.value = optionValue;
        option.textContent = optionValue;
        select.appendChild(option);
      }
      select.value = scores[questionId][code][field.key] || "";
      select.addEventListener("change", saveScores);
      label.appendChild(select);
      return label;
    }

    function renderComparison(personalAnswers) {
      questionsRoot.replaceChildren();
      for (const questionId of QUESTION_IDS) {
        const section = document.createElement("section");
        section.className = "question";
        const heading = document.createElement("h2");
        const qid = document.createElement("span");
        qid.className = "qid";
        qid.textContent = questionId;
        heading.appendChild(qid);
        heading.appendChild(document.createTextNode(QUESTION_TEXTS[questionId]));
        const category = document.createElement("span");
        category.className = "category";
        category.textContent = CATEGORIES[questionId];
        heading.appendChild(category);
        section.appendChild(heading);

        const prompt = document.createElement("p");
        prompt.className = "prompt";
        prompt.textContent = "先对照你自己的答案，再分别评分。";
        section.appendChild(prompt);

        const personal = document.createElement("div");
        personal.className = "personal";
        addTextElement(personal, "span", "personal-label", "你的作答");
        personal.appendChild(document.createTextNode(personalAnswers[questionId]));
        section.appendChild(personal);

        const answerGrid = document.createElement("div");
        answerGrid.className = "answer-grid";
        for (const code of BLIND_CODES) {
          const card = document.createElement("article");
          card.className = "answer-card";
          const answerHead = document.createElement("div");
          answerHead.className = "answer-head";
          addTextElement(answerHead, "span", "code", code);
          addTextElement(answerHead, "strong", "", `匿名回答 ${code}`);
          card.appendChild(answerHead);
          addTextElement(card, "div", "answer-text", MODEL_BY_QUESTION[questionId][code]);
          const ratingGrid = document.createElement("div");
          ratingGrid.className = "rating-grid";
          for (const field of FIELDS) ratingGrid.appendChild(buildField(questionId, code, field));
          card.appendChild(ratingGrid);
          answerGrid.appendChild(card);
        }
        section.appendChild(answerGrid);
        questionsRoot.appendChild(section);
      }
      toolbar.classList.add("visible");
      updateProgress();
    }

    answerFile.addEventListener("change", async () => {
      const file = answerFile.files && answerFile.files[0];
      if (!file) return;
      unlocked = false;
      questionsRoot.replaceChildren();
      toolbar.classList.remove("visible");
      loadState.className = "";
      loadState.textContent = "正在本机读取并检查文件……";
      try {
        const payload = JSON.parse(await file.text());
        const personalAnswers = validateParticipant(payload);
        scores = loadScores();
        unlocked = true;
        loadState.className = "ok";
        loadState.textContent = "已载入完整的本人作答。现在可以查看匿名对照并评分；本页没有上传任何内容。";
        renderComparison(personalAnswers);
      } catch (error) {
        loadState.className = "error";
        loadState.textContent = `无法载入：${error instanceof Error ? error.message : "文件格式无效"}`;
        updateProgress();
      }
    });

    function escapeCsv(value) {
      const text = String(value);
      return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
    }

    function buildCsv() {
      const lines = [CSV_HEADER];
      for (const questionId of QUESTION_IDS) {
        for (const code of BLIND_CODES) {
          const values = [
            questionId, code,
            selectValue(questionId, code, "recognition"),
            selectValue(questionId, code, "tone"),
            selectValue(questionId, code, "factError"),
            selectValue(questionId, code, "overreach"),
            selectValue(questionId, code, "unknownFollowUp")
          ];
          lines.push(values.map(escapeCsv).join(","));
        }
      }
      return "\ufeff" + lines.join("\r\n") + "\r\n";
    }

    exportCsvButton.addEventListener("click", () => {
      saveScores();
      const blob = new Blob([buildCsv()], { type: "text/csv;charset=utf-8" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "韩旭-v3-首轮模型先答评分量表.csv";
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      saveState.textContent = "已导出评分 CSV。该文件只包含题号、盲码和量表值，可以发回项目负责人。";
    });

    resetButton.addEventListener("click", () => {
      if (!unlocked) return;
      if (!window.confirm("确定清空本页全部评分吗？建议先导出 CSV。")) return;
      scores = emptyState();
      try { window.localStorage.removeItem(STORAGE_KEY); } catch (error) {}
      for (const questionId of QUESTION_IDS) {
        for (const code of BLIND_CODES) {
          for (const field of FIELDS) {
            const element = document.getElementById(`${questionId}-${code}-${field.key}`);
            if (element) element.value = "";
          }
        }
      }
      saveScores();
      saveState.textContent = "评分暂存已清空。";
    });

    window.addEventListener("pagehide", saveScores);
    updateProgress();
  </script>
</body>
</html>
"""


def _read_questions(path: Path) -> tuple[dict[str, str], dict[str, str]]:
    texts: dict[str, str] = {}
    categories: dict[str, str] = {}
    with path.open("r", encoding="utf-8-sig") as source:
        for line in source:
            if not line.startswith("| C"):
                continue
            fields = [part.strip() for part in line.strip().strip("|").split("|")]
            if len(fields) != 4:
                raise contract.FormalEvaluationError("首轮题面行格式无效")
            question_id, category, question_text, tag = fields
            if tag != "首轮" or question_id in texts:
                raise contract.FormalEvaluationError("首轮题面标签或题号无效")
            texts[question_id] = question_text
            categories[question_id] = category
    if tuple(texts) != base.EXPECTED_QUESTION_IDS:
        raise contract.FormalEvaluationError("首轮题面未按顺序包含 C01-C20")
    return texts, categories


def _script_json(payload: Mapping[str, Any]) -> str:
    rendered = json.dumps(
        payload, ensure_ascii=False, separators=(",", ":"),
    )
    return (
        rendered.replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def build_comparison_html(
    archive: Mapping[str, Any],
    *,
    root: Path | None = None,
) -> str:
    if archive.get("status") != "complete":
        raise contract.FormalEvaluationError("只有完整的模型回答封存才能生成对照页")
    root = contract._project_root(root)
    texts, categories = _read_questions(
        contract.profile_contract.question_path(root)
    )
    by_question: dict[str, dict[str, str]] = {
        question_id: {} for question_id in base.EXPECTED_QUESTION_IDS
    }
    for item in archive.get("answers", []):
        question_id = item["question_id"]
        code = item["blind_code"]
        by_question[question_id][code] = item["answer"]
    if any(set(values) != {"K", "R"} for values in by_question.values()):
        raise contract.FormalEvaluationError("模型回答封存缺少 K/R 对照")
    payload = {
        "evaluation_id": contract.EVALUATION_ID,
        "profile_owner": contract.PROFILE_OWNER,
        "question_set_id": contract.QUESTION_SET_ID,
        "question_texts": texts,
        "categories": categories,
        "by_question": by_question,
    }
    return _PAGE_TEMPLATE.replace("__MODEL_PAYLOAD__", _script_json(payload))


def write_comparison_page(
    archive: Mapping[str, Any],
    output: Path,
    *,
    root: Path | None = None,
) -> Path:
    destination = contract._outside_project(output, label="匿名对照页")
    if destination.exists():
        raise FileExistsError(f"匿名对照页已存在：{destination}")
    temporary = destination.with_suffix(destination.suffix + ".tmp")
    if temporary.exists():
        raise FileExistsError(f"匿名对照页临时文件已存在：{temporary}")
    html = build_comparison_html(archive, root=root)
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as target:
            target.write(html)
            target.flush()
            os.fsync(target.fileno())
        os.replace(temporary, destination)
    finally:
        if temporary.exists():
            temporary.unlink()
    return destination
