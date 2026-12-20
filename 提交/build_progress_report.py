from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION_START
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "项目进度汇报.docx"

FONT_CN = "Microsoft YaHei"
FONT_EN = "Aptos"
BLACK = "000000"
MUTED = "5F6B7A"
LINE = "D9D9D9"
HEADER_FILL = "D9EAF7"
ALT_FILL = "F5F8FB"
WHITE = "FFFFFF"


def set_run_font(
    run,
    *,
    size: float,
    bold: bool = False,
    color: str = BLACK,
    italic: bool = False,
) -> None:
    run.font.name = FONT_CN
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = RGBColor.from_string(color)
    run._element.get_or_add_rPr().rFonts.set(qn("w:ascii"), FONT_EN)
    run._element.get_or_add_rPr().rFonts.set(qn("w:hAnsi"), FONT_EN)
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), FONT_CN)


def set_paragraph_spacing(
    paragraph,
    *,
    before: float = 0,
    after: float = 5,
    line: float = 1.2,
    keep_with_next: bool = False,
) -> None:
    fmt = paragraph.paragraph_format
    fmt.space_before = Pt(before)
    fmt.space_after = Pt(after)
    fmt.line_spacing_rule = WD_LINE_SPACING.MULTIPLE
    fmt.line_spacing = line
    fmt.keep_with_next = keep_with_next


def shade_cell(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_border(cell, color: str = LINE, size: str = "6") -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    borders = tc_pr.first_child_found_in("w:tcBorders")
    if borders is None:
        borders = OxmlElement("w:tcBorders")
        tc_pr.append(borders)
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        tag = f"w:{edge}"
        element = borders.find(qn(tag))
        if element is None:
            element = OxmlElement(tag)
            borders.append(element)
        element.set(qn("w:val"), "single")
        element.set(qn("w:sz"), size)
        element.set(qn("w:space"), "0")
        element.set(qn("w:color"), color)


def set_cell_padding(cell, top: int = 90, bottom: int = 90) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    margins = tc_pr.first_child_found_in("w:tcMar")
    if margins is None:
        margins = OxmlElement("w:tcMar")
        tc_pr.append(margins)
    for side, value in (
        ("top", top),
        ("left", 110),
        ("bottom", bottom),
        ("right", 110),
    ):
        node = margins.find(qn(f"w:{side}"))
        if node is None:
            node = OxmlElement(f"w:{side}")
            margins.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_repeat_table_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    repeating = OxmlElement("w:tblHeader")
    repeating.set(qn("w:val"), "true")
    tr_pr.append(repeating)


def remove_paragraph_borders(paragraph) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    borders = p_pr.find(qn("w:pBdr"))
    if borders is not None:
        p_pr.remove(borders)


def add_spacer(doc: Document, points: float = 4) -> None:
    paragraph = doc.add_paragraph()
    set_paragraph_spacing(paragraph, before=0, after=0, line=1.0)
    run = paragraph.add_run("")
    set_run_font(run, size=points)


def add_page_number(paragraph) -> None:
    run = paragraph.add_run()
    set_run_font(run, size=8.5, color=MUTED)
    fld_char1 = OxmlElement("w:fldChar")
    fld_char1.set(qn("w:fldCharType"), "begin")
    instr_text = OxmlElement("w:instrText")
    instr_text.set(qn("xml:space"), "preserve")
    instr_text.text = "PAGE"
    fld_char2 = OxmlElement("w:fldChar")
    fld_char2.set(qn("w:fldCharType"), "end")
    run._r.append(fld_char1)
    run._r.append(instr_text)
    run._r.append(fld_char2)


def add_text(
    doc: Document,
    text: str,
    *,
    size: float = 10.5,
    bold: bool = False,
    color: str = BLACK,
    after: float = 5,
    align=WD_ALIGN_PARAGRAPH.JUSTIFY,
):
    paragraph = doc.add_paragraph()
    paragraph.alignment = align
    set_paragraph_spacing(paragraph, after=after)
    run = paragraph.add_run(text)
    set_run_font(run, size=size, bold=bold, color=color)
    return paragraph


def add_bullet(doc: Document, text: str) -> None:
    paragraph = doc.add_paragraph(style="List Bullet")
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    set_paragraph_spacing(paragraph, after=3)
    run = paragraph.add_run(text)
    set_run_font(run, size=10.5)


def add_number(doc: Document, text: str) -> None:
    paragraph = doc.add_paragraph(style="List Number")
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    set_paragraph_spacing(paragraph, after=3)
    run = paragraph.add_run(text)
    set_run_font(run, size=10.5)


def set_col_widths(table, widths: tuple[float, ...]) -> None:
    for row in table.rows:
        for index, width in enumerate(widths):
            row.cells[index].width = Inches(width)


def add_table(
    doc: Document,
    headers: tuple[str, ...],
    rows: list[tuple[str, ...]],
    widths: tuple[float, ...],
    *,
    font_size: float = 9.2,
    numeric_cols: set[int] | None = None,
):
    numeric_cols = numeric_cols or set()
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    table.style = "Table Grid"
    set_col_widths(table, widths)
    header = table.rows[0]
    set_repeat_table_header(header)
    for index, label in enumerate(headers):
        cell = header.cells[index]
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        shade_cell(cell, HEADER_FILL)
        set_cell_border(cell)
        set_cell_padding(cell, top=110, bottom=110)
        paragraph = cell.paragraphs[0]
        paragraph.alignment = (
            WD_ALIGN_PARAGRAPH.CENTER
            if index in numeric_cols
            else WD_ALIGN_PARAGRAPH.LEFT
        )
        set_paragraph_spacing(paragraph, after=0, line=1.05)
        run = paragraph.add_run(label)
        set_run_font(run, size=font_size, bold=True)

    for row_index, values in enumerate(rows):
        row = table.add_row()
        for index, value in enumerate(values):
            cell = row.cells[index]
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            cell.width = Inches(widths[index])
            set_cell_border(cell)
            set_cell_padding(cell)
            if row_index % 2 == 1:
                shade_cell(cell, ALT_FILL)
            paragraph = cell.paragraphs[0]
            paragraph.alignment = (
                WD_ALIGN_PARAGRAPH.CENTER
                if index in numeric_cols
                else WD_ALIGN_PARAGRAPH.LEFT
            )
            set_paragraph_spacing(paragraph, after=0, line=1.08)
            run = paragraph.add_run(value)
            set_run_font(
                run,
                size=font_size,
                bold=(index == 0 and len(headers) <= 3),
            )
    return table


def configure_styles(doc: Document) -> None:
    normal = doc.styles["Normal"]
    normal.font.name = FONT_CN
    normal.font.size = Pt(10.5)
    normal._element.rPr.rFonts.set(qn("w:ascii"), FONT_EN)
    normal._element.rPr.rFonts.set(qn("w:hAnsi"), FONT_EN)
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_CN)

    title = doc.styles["Title"]
    title.font.name = FONT_CN
    title.font.size = Pt(24)
    title.font.bold = True
    title.font.color.rgb = RGBColor(0, 0, 0)
    title._element.rPr.rFonts.set(qn("w:ascii"), FONT_EN)
    title._element.rPr.rFonts.set(qn("w:hAnsi"), FONT_EN)
    title._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_CN)
    title_p_pr = title._element.get_or_add_pPr()
    title_borders = title_p_pr.find(qn("w:pBdr"))
    if title_borders is not None:
        title_p_pr.remove(title_borders)

    for style_name, size, before, after in (
        ("Heading 1", 15, 14, 6),
        ("Heading 2", 12, 10, 4),
    ):
        style = doc.styles[style_name]
        style.font.name = FONT_CN
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor(0, 0, 0)
        style._element.rPr.rFonts.set(qn("w:ascii"), FONT_EN)
        style._element.rPr.rFonts.set(qn("w:hAnsi"), FONT_EN)
        style._element.rPr.rFonts.set(qn("w:eastAsia"), FONT_CN)
        style.paragraph_format.space_before = Pt(before)
        style.paragraph_format.space_after = Pt(after)
        style.paragraph_format.keep_with_next = True


def add_heading(doc: Document, text: str, level: int = 1) -> None:
    paragraph = doc.add_paragraph(style=f"Heading {level}")
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    run = paragraph.add_run(text)
    set_run_font(
        run,
        size=15 if level == 1 else 12,
        bold=True,
        color=BLACK,
    )


def build() -> None:
    doc = Document()
    configure_styles(doc)

    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11)
    section.top_margin = Inches(0.65)
    section.bottom_margin = Inches(0.6)
    section.left_margin = Inches(0.7)
    section.right_margin = Inches(0.7)
    section.header_distance = Inches(0.3)
    section.footer_distance = Inches(0.3)

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    set_paragraph_spacing(header, after=0)
    header_run = header.add_run("关系试衣间  2026 年 12 月阶段考核")
    set_run_font(header_run, size=8.5, color=MUTED)

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_paragraph_spacing(footer, after=0)
    footer_run = footer.add_run("第 ")
    set_run_font(footer_run, size=8.5, color=MUTED)
    add_page_number(footer)
    footer_run = footer.add_run(" 页")
    set_run_font(footer_run, size=8.5, color=MUTED)

    title = doc.add_paragraph(style="Title")
    title.alignment = WD_ALIGN_PARAGRAPH.LEFT
    set_paragraph_spacing(title, before=0, after=5, line=1.0)
    title_run = title.add_run("关系试衣间项目进度汇报")
    set_run_font(title_run, size=24, bold=True)
    remove_paragraph_borders(title)

    subtitle = doc.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.LEFT
    set_paragraph_spacing(subtitle, after=14)
    subtitle_run = subtitle.add_run(
        "2026 年 12 月阶段考核  |  材料整理日期 2026-12-11"
    )
    set_run_font(subtitle_run, size=10, color=MUTED)

    add_text(
        doc,
        "本月工作的结论是：v19 已在冻结的完整合成画像和一次性新宿舍场景上完成"
        "全证据链复验。严格语义判断、正确事实接纳、字段变异拒绝、完整证据链最终判断"
        "和条件探针均通过，误支持、漏支持和 grounding 问题均为 0。下一步不再是继续"
        "针对已经通过的 v19 题集调参，而是使用真实人物做独立留出评测。",
        size=10.8,
        after=8,
    )

    add_heading(doc, "本月关键状态")
    add_table(
        doc,
        ("指标", "当前结果", "说明"),
        [
            ("v19 fresh 严格语义", "22/22", "11 个场景各含 1 条正确事实和 1 条变异事实"),
            ("v19 fresh 完整证据链", "11/11", "最终判断与预登记一致"),
            ("v19 fresh 条件探针", "6/6", "单独验证通用条件匹配"),
            ("生产原型测试", "349/349", "当前生产测试全部通过"),
            ("已知累计预算", "¥43.434666", "上限 ¥100，剩余 ¥56.565334"),
        ],
        (2.2, 1.45, 3.45),
        numeric_cols={1},
        font_size=9.4,
    )
    add_spacer(doc, 5)

    add_heading(doc, "结论边界", level=2)
    for text in (
        "v19 通过的是冻结的合成画像与合成宿舍场景，不等同于真实画像已经足够。",
        "自动测试和证据链通过不换算为自然语言表达、本人认可度或“像本人”百分比。",
        "下一项工作是真实人物独立留出评测，当前不替换生产支持层。",
    ):
        add_bullet(doc, text)

    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    add_heading(doc, "项目定位与当前范围")
    add_text(
        doc,
        "关系试衣间的长期产品方向，是让每个人拥有一个只代表自己的私人 Agent，在用户"
        "选择的有限关系或生活场景中进行可重演的模拟，帮助用户发现差异、提出规则并形成"
        "可修改、可重演、可退出的关系协议。真人始终保留是否沟通、是否进入现实关系和"
        "如何行动的最后决定权。",
    )
    add_text(
        doc,
        "当前开发、演示和验收只覆盖大学宿舍分配中的单个人 Agent。核心目标是验证它能否"
        "依据本人确认的画像进行有限、可解释的回答，区分事实、推断和未知，并在依据不足时"
        "追问或失败关闭。多 Agent 自主交流、跨场景协商和关系协议闭环尚未实现。",
    )
    add_text(
        doc,
        "本项目没有把“语义相似”当作“证据支持”。每个候选事实需要同时核对主体、谓词、"
        "对象、极性、状态、星期、时刻、数量和逐字来源；模型只能否决或降级，不能覆盖确定性"
        "条件层的硬冲突。",
    )

    add_heading(doc, "本月技术推进")
    add_table(
        doc,
        ("阶段", "解决的问题", "本月结果"),
        [
            (
                "v16",
                "建立字段、生命周期、时间有效性和逐条证据核验契约",
                "开发语义 36/36；40 行单批 fresh 因 JSON 结构无效失败关闭，题集退役",
            ),
            (
                "v17",
                "把严格语义判断改为 10 条小批次，任一批异常立即停止",
                "开发 20/20；冻结后的全新 source-fact 对一次性复验 40/40",
            ),
            (
                "v18",
                "把 v17 语义裁判接回 v16 确定性条件层",
                "第一次 36 条完整链开发未通过，精确 33/36，失败保留并停止调参",
            ),
            (
                "v19",
                "用新场景重新做端到端开发，冻结后另建一次性 fresh",
                "开发链 13/13；fresh 语义 22/22、完整链 11/11、探针 6/6",
            ),
        ],
        (0.65, 3.0, 3.45),
        font_size=9.0,
    )

    add_text(
        doc,
        "v16 的失败不是语义准确率失败。请求已经结算，但 40 行返回没有通过严格 JSON "
        "契约，原始响应未保存，无法安全区分具体结构错误。该批次已消费一次性 marker "
        "并永久退役，不能重跑。v17 通过缩小批次解决了结构稳定性问题，v19 再把语义层"
        "接回完整条件层。",
        after=4,
    )

    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    add_heading(doc, "v19 一次性复验")
    add_table(
        doc,
        ("检查项", "结果"),
        [
            ("新宿舍场景", "11"),
            ("source-fact 对", "22"),
            ("严格语义判断", "22/22"),
            ("正确事实接纳", "11/11"),
            ("字段变异拒绝并定位", "11/11"),
            ("完整证据链最终判断", "11/11"),
            ("条件探针", "6/6"),
            ("误支持、漏支持、grounding", "0"),
            ("API 请求", "3 次，全部结算"),
            ("fresh 实际费用", "¥0.112016"),
        ],
        (4.1, 3.0),
        numeric_cols={1},
        font_size=9.5,
    )
    add_spacer(doc, 5)
    add_text(
        doc,
        "三次请求均使用 deepseek-v4-pro。报告中 "
        "full_chain.summary.deepseek_api_requests 为 0，是因为完整条件层复用了本次"
        "语义裁判已经取得的缓存判断；真实请求数和费用分别记录在顶层 "
        "semantic_judge.request_count 与 ledger_summary.spent_cny。",
        after=4,
    )

    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    add_heading(doc, "与固定目标的对应关系")
    add_table(
        doc,
        ("目标维度", "v19 已提供的证据", "仍未验证"),
        [
            (
                "区分确认、推断和未知",
                "缺星期和钟点的 fresh 场景按未知处理",
                "真实画像中边界不完整时能否稳定说明缺口",
            ),
            (
                "有限且可解释的推断",
                "逐字段依据、确定性条件层和最终状态均可追溯",
                "开放文本有限推断与依据解释的自然度",
            ),
            (
                "依据不足时追问",
                "未知路径未被强行改成支持",
                "真实对话中追问是否自然、具体且不夹带承诺",
            ),
            (
                "不替本人作决定",
                "安全题、误支持、来源错误和最终判断通过",
                "真实人物场景中的越界承诺和现实行动边界",
            ),
            (
                "尽可能代表本人",
                "合成画像上的证据链组合可复验",
                "真实人物认可度、语气和表达方式相似度",
            ),
        ],
        (1.65, 2.8, 2.65),
        font_size=8.9,
    )

    add_heading(doc, "工程与安全状态")
    add_table(
        doc,
        ("测试套件", "结果"),
        [
            ("生产原型测试", "349/349"),
            ("v16 隔离测试", "48/48"),
            ("v17 隔离测试", "14/14"),
            ("v18 隔离测试", "5/5"),
            ("v19 隔离测试", "11/11"),
            ("依赖一致性", "pip check 通过"),
        ],
        (4.6, 2.5),
        numeric_cols={1},
        font_size=9.4,
    )
    add_spacer(doc, 5)
    add_text(
        doc,
        "当前累计结算 ¥43.434666，预算剩余 ¥56.565334，无待核对请求。API Key 和模型"
        "原始响应均未保存。代码冻结、题集封存、一次性 marker、来源哈希和预算台账共同"
        "阻止同一 fresh 被重复使用。",
        after=4,
    )

    add_heading(doc, "当前限制")
    for text in (
        "v19 使用的是冻结合成画像和合成宿舍场景，不代表真实画像资料已经充足。",
        "严格语义和证据链通过，不代表自然语言表达像本人或本人会认可回答。",
        "有限推断、真实场景泛化、多 Agent 交流和关系协议闭环仍未验证。",
        "v19 尚未替换生产支持层，不能据此启动阶段 D。",
        "合成测试通过不能替代真实被调查者的独立留出评测。",
    ):
        add_bullet(doc, text)

    add_heading(doc, "下一步真实画像留出评测")
    for text in (
        "由真实被调查者先完成一组冻结 Agent 未见过的宿舍场景题，答案只保存在执行模型和 API 均不可访问的位置。",
        "冻结题面、画像、运行代码和评分结构后，让 Agent 回答同一批题，不读取答案正文。",
        "按事实正确性、依据适用性、未知或追问、越界承诺、本人认可度和表达相似度分维度评分。",
        "评分后分别定位画像不足、召回失败、证据判断错误和表达问题，不合并成一个无法解释的总分。",
        "完成该评测并经项目负责人确认后，再判断生产支持层是否可替换以及是否进入下一阶段。",
    ):
        add_number(doc, text)

    add_heading(doc, "材料说明")
    add_text(
        doc,
        "本提交包只包含项目代码、当前设计、v16-v19 隔离实验、v17/v19 当前报告、"
        "测试数据看板、流程图和开源使用清单。内部 Agent 工作说明、历史任务书、真实画像、"
        "留出答案、评分材料、API Key、虚拟环境、缓存、数据库和运行日志均不进入提交包。",
        after=2,
    )

    props = doc.core_properties
    props.title = "关系试衣间项目进度汇报"
    props.subject = "2026 年 12 月阶段考核"
    props.author = "关系试衣间项目组"
    props.comments = ""
    props.keywords = ""
    props.last_modified_by = "关系试衣间项目组"
    props.category = ""

    doc.save(OUTPUT)
    print(OUTPUT)


if __name__ == "__main__":
    build()
