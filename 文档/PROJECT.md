# 文本净化器（TextPurifier）· AI 接手须知与项目地图

> 面向接手本项目的 AI / 新维护者。目标：5 分钟内建立系统模型、知道哪些约束不能破、改完怎么验证。
> 用户视角见 [README.md](README.md)，功能完成状态与待验证假设见 [进度.md](进度.md)。
> 代码事实核对基线：`源码/app.py:41 APP_VERSION = "1.8.10"`（README 更新日志亦至 v1.8.10）。
> 正文 §1–§9 为当前事实（权威）；文末「附录」保留原《PROJECT.md · 程序实现方式》全文，章节编号沿用原版。
> 附录与正文冲突时以正文与代码为准。未实测项标「未验证 / 待确认」，不写通过。

---

## 1. 30 秒看懂

| 问题 | 答案 |
| --- | --- |
| 解决什么 | 本地离线小说/文本书库净化：7 种输入格式解析、去广告去水印、OCR 错字修复、章节结构整理、排版标点规范、质量评估、5 种输出格式与批量并发/断点续跑 |
| 不做什么 | 不联网、不上传文本、**不修改源书库文件**、默认不做激进文风/语法改写、不提供命令行批处理（仅 `--selftest` 自检）、不动态加载外部清洗器插件（预留未实现） |
| 入口在哪 | GUI 入口 `源码/app.py` `main()` `:1997` / `MainWindow` `:455`；纯逻辑内核 `源码/core/pipeline.py` `Pipeline.process_file()` `:61`、`process_text()` `:261`；批量 `core/batch.py` `BatchProcessor.run()` `:136` |
| 一轮处理 | `MainWindow._start_process()` `:1704` → `ProcessWorker` `:272` → `Pipeline.process_file()` `:61` → `parse_file()` → `cleaner.clean_document()` → `ocrfix.repair_document()` + `apply_language_rules()` → `structure.*` → `format_document()` + `sync_chapters()` → `quality.deduplicate()` / `assess_quality()` / `compute_fingerprint()` → `export_document()` |
| 核心约定 | `core/` 纯 Python 不依赖 Qt；`ProcessingReport` 贯穿全流程；白名单命中即**整段**跳过清洗与改写；批量产物只写 `ROOT/输出\` 并镜像子目录，绝不污染源书库；文风保护遵循「宁可漏清、不误删正文」 |

## 2. 系统模型

**依赖方向（单向，不要反向 import）**：

```
app.py ──> theme.py / backdrop.py / widgets.py（玻璃风格 UI 层，3 皮肤 × 明暗）
   │
   ├──> core/pipeline.py ──> core/{parsers,cleaner,ocrfix,structure,formatter,quality,exporters,rules,models,ocr_engine}
   └──> core/batch.py ──> scan_folder() + ThreadPoolExecutor
                              │
core/ 全部模块不 import PySide6，可独立用于脚本/批处理服务
```

`app.py` 有 2 个 `QThread` worker：`ProcessWorker`（单文件/文本粘贴/文件夹批量共用入口）与 `BatchWorker`（内部再驱动 `BatchProcessor` 线程池），均通过 `Signal` 回主线程；`MainWindow` 持有 4 个页面（处理中心、规则配置、报告中心、设置）。v1.5.0 起批量处理并入处理中心（输入模式三选一：文件处理 / 文件夹批量 / 文本粘贴）；v1.6.0 起 `BatchProcessor` 支持 `pause()/resume()`（暂停后正在执行的任务完成、其余等待），处理中心提供「暂停批量/继续批量」按钮与「对比预览」对话框（原文/净化文并排、difflib 变更块高亮）。v1.8.6 起 `BatchWorker(only_failed=True)` 只重试 `batch_state.json` 里 `status == "failed"` 且文件仍存在的条目（`rel_path` 取记录；文件已删除安全跳过），按钮「只重试失败项 (N)」按状态文件实时显隐。

**核心数据流（`core/pipeline.py:61-259`）**：

```
文件/文本
  │ parse_file() ── 按扩展名分派；统一中间表示 List[TextBlock] + Document
  ▼
[cleaner.clean_document]     噪声剥离（15 条 _Rule 正则 + 广告段判定 + 白名单整段保护 + 台词保护 + 自定义正则/黑名单）
  ▼
[ocrfix.repair_document]     OCR 词组级纠错/标点/全半角/断行/繁简/乱码剔除
[ocrfix.apply_language_rules] 英文大小写/数字格式/常见错别字（白名单与对话保护）
  ▼
[structure]                  repair_chapter_boundaries → split_chapters → extract_metadata → add_structure_issues → normalize_scene_separators
  ▼
[formatter.format_document]  换行/空行/缩进/标点/引号/省略号/破折号/长段拆分碎段合并 → structure.sync_chapters
  ▼
[quality]                    deduplicate（段落/章节/相似章节，实际移除重复正文）→ sync_chapters → assess_quality → compute_fingerprint(SHA-256)
  ▼
[exporters.export_document]  5 种格式 + 原始版 + 差异版(unified_diff) + 处理报告 JSON + 提取内容单独导出
```

`cleaner.py` `:321`、`ocrfix.py` `:455,513`、`formatter.py` `:334` 把命中写入 `ProcessingReport.hits`；`structure.py` / `quality.py` 以 `Issue`、`flags`、`stats` 记录状态，不写 `hits`。`dry_run=True` 时前四类步骤均传 `mark_only`，只写处理报告 JSON，不写净化版/原始版/差异版（`pipeline.py:235-242`）。

**规则生效链**：`SCENE_TEMPLATES[template].rules` → `rule_overrides`（仅存与模板默认不同的开关）→ `RuleSet._build()` `:261` → `enabled_ids()`；UI 侧 `_build_ruleset()` `:1694` 还会逐项套用当前开关控件状态（含尚未保存进 overrides 的状态）。

**可写根目录 `ROOT`**：`app_root()` `:145` 优先 exe 所在目录（源码运行时为 `源码/`；onedir 下即 `文本净化器.exe` 所在目录，不是 `_internal\`），写 `.write_test` 失败则回退 `%APPDATA%\TextPurifier`；`CONFIG_PATH`、`OUTPUT_DIR` 在 `:201-202` 拼到 `ROOT` 下。

## 3. 模块职责表

| 文件 | 层 | 职责 / 关键入口 |
| --- | --- | --- |
| `app.py` | 应用 | `APP_VERSION` `:41`、`LOG_KEEP_DAYS` `:42`、`LOG_ROTATE_SIZE` `:43`；`app_root()` `:145`、`prune_old_logs()` `:167`、`load_config()` `:241`、`save_config()` `:262`；`ProcessWorker` `:272`、`BatchWorker` `:300`；`MainWindow` `:455`（`_build_rule_toggles()` `:1079`、`_reset_rules()` `:1131`、`_on_template_changed()` `:1137`、`_collect_options()` `:1628`、`_collect_rule_overrides()` `:1652`、`_build_ruleset()` `:1694`、`_start_process()` `:1704`）；`_make_scanned_pdf_sample()` `:1886`、`run_selftest()` `:1908`、`main()` `:1997` |
| `diag.py` | 诊断 | 统一日志目录（`ROOT/config`）、崩溃钩子写 `crash.log`、`collect()` 打脱敏诊断包（最近 7 天日志 + 配置摘要）；不依赖 Qt |
| `theme.py` / `backdrop.py` / `widgets.py` | UI 层 | 3 皮肤 × 明暗 6 套调色板（`PRESET_ORDER` `:152`）、全局 QSS 与 WCAG 对比度工具；不透明自绘背景 + Win11 DWM 原生圆角；`GlyphIcon` / `IconButton` / `ArrowSpinBox` / `HelpIcon` / `Toast` / `ScoreRing` 等自绘控件 |
| `core/models.py` | 数据 | `BlockKind` / `TextBlock` / `Chapter` / `Volume` / `Metadata` / `Hit` / `Issue` / `QualityReport` / `ProcessingReport` / `Document`；`fingerprint()` `:228` 去空白后 SHA-256 |
| `core/encoding.py` | 编码 | `detect_bom()` `:24`、`_score()` `:39`、`detect_encoding()` `:53`（假 BOM 校验 H-02）、`iter_decoded_chunks()` `:164`（TXT 增量解码 + 伪 BOM 跳过）、`normalize_encoding_name()` `:213` |
| `core/tables.py` | 表格 | `split_row()`、`is_table_separator()`、`parse_table()`、`render_text_table()`（TXT 等宽对齐）、`render_html_table()`（HTML/EPUB `<table>`） |
| `core/parsers.py` | 解析 | `SUPPORTED` `:551`（9 个扩展名 → 7 种格式）；`classify_line()` `:46`；`parse_txt()` `:75`、`parse_md()` `:120`、`parse_html()` `:161`、`parse_json()` `:237`、`parse_docx()` `:258`、`parse_epub()` `:295`、`parse_pdf()` `:437`（H-16 页眉页脚窗口、双栏、竖排）；`parse_file()` `:554` |
| `core/cleaner.py` | 噪声 | `_Rule` `:19`、`_URL_TAIL` `:34`、`_dialogue_spans()` `:44`、`_strip_new_empty_quotes()` `:66`、`build_rules()` `:85`（15 条正则）、`_is_ad_paragraph()` `:149`（H-22 保守策略）、`_protected()` `:176`、`clean_document()` `:183`、`clean_text_string()` `:327` |
| `core/ocrfix.py` | 修复/语言 | `repair_document()` `:363`（OCR 词组纠错、标点、全半角、断行、繁简、乱码剔除）、`apply_language_rules()` `:460`（大小写/数字/错别字）、`_protected_text()` `:517`、`convert_chinese()` `:198`、`normalize_english_case()` `:314` |
| `core/structure.py` | 结构 | `cn_to_int()` `:21`、`roman_to_int()` `:48`、`normalize_chapter_title()` `:85`、`split_chapters()` `:146`、`sync_chapters()` `:233`、`generate_toc()` `:253`、`detect_structure_issues()` `:271`、`extract_metadata()` `:347`、`repair_chapter_boundaries()` `:391`（H-08） |
| `core/formatter.py` | 排版 | `FormatOptions` `:17`、`normalize_punctuation()` `:49`（R-04 省略号先于半角转全角）、`fix_quote_pairing()` `:103`、`format_document()` `:298`、`normalize_scene_separators()` `:348` |
| `core/rules.py` | 规则 | `RuleSpec` `:16`、`DEFAULT_RULES` `:27`（46 条）、`SCENE_TEMPLATES` `:84`（6 套）、`RuleSet` `:247`、`compile_custom_rules()` `:316` |
| `core/quality.py` | 质检 | `deduplicate()` `:26`（`mark_only` 干跑支持 H-05、相似章节合并）、`assess_quality()` `:95`、`add_structure_issues()` `:162`、`compute_fingerprint()` `:169` |
| `core/exporters.py` | 输出 | `SUPPORTED_OUTPUT` `:18`（txt/epub/html/md/json/docx）、`render_clean_text()` `:23`、`export_epub()` `:161`、`export_json()` `:387`、`render_diff()` `:417`、`export_document()` `:428`；v1.8.6 起新增 `export_docx(doc, path)`：懒加载 `docx`（缺依赖抛中文 `RuntimeError`），Normal 字体 Calibri 12pt / 中文微软雅黑、1.5 倍行距、正文首行缩进 0.85cm，卷/章 → Heading 1/2，场景符居中 `* * *`，代码块 Consolas 10.5pt，表格经 `tables.parse_table` 转 Word 原生表格（Table Grid、表头加粗、列对齐映射）；核心属性写 title/author/comments；v1.8.7 起新增 `DOCX_DEFAULT_LAYOUT` / `norm_docx_layout(layout)`（size 8–22pt、line_spacing 1.0–3.0、indent 0–2 字符，非法回默认），`export_docx(doc, path, layout=None)` 全部按排版渲染：Normal 字体 / 字号 / 行距 / eastAsia、正文缩进 indent>0 才设、代码块用 `layout["code_font"]` 且字号 −1.5pt；`export_document()` 透传 `docx_layout` 参数 |
| `core/ocr_engine.py` | OCR | `_get_pymupdf()`（优先 `pymupdf`，兼容 `fitz`）、`get_engine()`（RapidOCR 单例惰性加载）、`is_available()`、`ocr_image()`、`ocr_pdf_page(page, pdf_path, page_index)`（用 PyMuPDF 打开源 PDF 渲染对应页）、`pdf_render_available()`、`ocr_pdf_path()` |
| `core/batch.py` | 批量 | `STATE_VERSION` `:15`、`BatchState.save/load()` `:35,43`、`scan_folder()` `:57`、`BatchProcessor` `:84`（`_log()` `:109`、`_unchanged_done()` `:125`、`run()` `:136`） |
| `core/pipeline.py` | 编排 | `DEFAULT_PIPELINE_OPTIONS` `:23`、`Pipeline` `:43`、`process_file()` `:61`、`process_text()` `:261`、`process_file()` 便捷函数 `:285` |
| `TextPurifier.spec` / `requirements.txt` | 构建 | onedir 目录分发（v1.8.1 起）：`EXE(exclude_binaries=True)` + `COLLECT(contents_directory="_internal")`，`console=False`、不启用 UPX；`collect_all("rapidocr_onnxruntime"/"onnxruntime"/"fitz"/"pymupdf")` 收集模型、DLL 与 PDF 渲染组件；依赖基线 Python 3.13 |

## 4. 关键不变量（改代码前必须看）

> 编号约定：历史回归中的「I12」指「模板切换不覆盖用户 override」，对应本表第 18 条（v1.4.8 起在 `app.py:_on_template_changed` 注释中亦标为 I12）。

1. **分层单向**：`core/` 全部模块不 import PySide6，UI 只收集参数、异步调度与展示（`core/pipeline.py:61`、`app.py:272`）。
2. **规则 id 双处注册**：`cleaner.build_rules()` 的 `_Rule.name` 与 `rules.DEFAULT_RULES` 的 `RuleSpec.id` 必须同名；`pipeline.py:101-106` 用 `enabled_ids()` 过滤，只加 `_Rule` 不加 `RuleSpec` 不会启用（除非 `enabled=None`）。
3. **白名单是整段保护**：`cleaner._protected()` `:176` 与 `ocrfix._protected_text()` `:517` 命中任一白名单词条即跳过整个文本块，不是只保护词本身（H-04 设计语义，README 已澄清）。
4. **广告段落保守策略**：`cleaner._is_ad_paragraph()` `:149` 先剥离强广告子串 `_STRONG_AD_RE` 估算剩余正文，剩余 ≥4 字视为「正文+广告」混合段不整段删；设计原则「宁可漏清、不误删正文」（H-22）。
5. **台词保护范围**：仅 `dialogue_safe=True` 的规则且匹配 `_AMBIGUOUS_WATERMARK_RE` 时，在成对引号内跳过；明确广告词（最新网址/请收藏等）在引号内照常清除（`cleaner.py:41,225-229`）。
6. **URL/水印尾部字符类**：`_URL_TAIL` `:34` 不含空白及常见中英文标点、引号；修改时须同步 `_STRONG_AD_RE` `:135`，否则会吞正文或误判广告段（R-02/R-03）。
7. **空引号清理**：删除广告子串后须调用 `_strip_new_empty_quotes()` `:66` 清除本次净增的空引号对，原文已有的空引号不动（R-01）。
8. **编码 BOM 双路径同步**：`detect_encoding()` `:66-79` 对 `\xff\xfe`/`\xfe\xff` 前缀按 `_score` 比较 UTF-8 与 UTF-16 以识别假 BOM；`iter_decoded_chunks()` `:188-198` 必须同步跳过伪前缀；真 UTF-16 BOM 用 `utf-16` codec 消费 BOM 防 `\ufeff` 残留（H-02/H-21）。
9. **PDF 页眉页脚跨页统计**：`parse_pdf()` `:455-475` 每页首尾窗口 `[:6]+[-6:]` 先 set 去重、计数表示「出现在多少个不同页面」；单页阈值设 `total+1` 不启用页眉剔除（H-16）。
10. **章节边界升降对称**：`repair_chapter_boundaries()` `:391` 中 CHAPTER 降级与 BODY 升级均以「含句末标点 `[。！？；!?]` 或 >60 字」排除正文短句（H-08）。
11. **省略号归一顺序**：`normalize_punctuation()` `:49` 必须先归一 `...`/`。。`/`。。。` 为 `……`，再做「中文间半角标点转全角」，否则残留 `。..`（R-04）。
12. **干跑不修改正文**：`dry_run=True` 时 cleaner / ocrfix / formatter / quality 全部传 `mark_only`，`quality.deduplicate()` 只统计与标记不移除 `doc.blocks`；只写处理报告 JSON（H-05，`pipeline.py:235-242`、`quality.py:26`）。
13. **章节块同步**：排版与去重之后必须调用 `structure.sync_chapters(doc)`，否则 EPUB/HTML 与章节统计使用过期正文（`pipeline.py:205,215`）。
14. **批量输出隔离**：`app.py` BatchWorker 以 `ROOT/输出` 为基、按 `task.rel_path` 镜像子目录，`basename` 只传纯文件名；默认绝不回落到源文件目录。**v1.5.0 例外**：用户显式开启「直接覆盖原文件」(`overwrite_original`) 时，`pipeline` 将输出目录改为源文件所在目录并按需覆盖；开启「保留转换前原件」(`keep_original`) 时在输出目录 `原件备份\` 复制原件。**v1.6.0**：模板 (`filename_template`) 优先于文件名/标题命名；含 `{章节}` 时按章拆分输出，报告等整书产物写入「全本」名下。
15. **断点状态原子与失效**：`BatchState.save()` `:35` 写 `.tmp` 后 `os.replace`；`version != STATE_VERSION(1)` 或损坏即清空；仅 `done` 且 `mtime/size` 未变化才跳过；切换 `source_dir` 丢弃旧状态（`batch.py:35-54,99-102,125-134`）。
16. **单任务异常兜底**：`BatchProcessor.run()` `:163` 对 `fut.result()` 用 `except BaseException`，单个任务极端异常记 failed 后继续整批（H-06）。
17. **日志生命周期**：`LOG_KEEP_DAYS=7`、`LOG_ROTATE_SIZE=1MB`；`prune_old_logs()` `:167` 在 `main()` 与 `--selftest` 前执行，`BatchProcessor._log()` `:109` 追加前也检查体积并轮转 `.old`（仅一份旧档）。
18. **I12 · 规则开关持久化语义（v1.4.8 / H-20 确认）**：`_collect_rule_overrides()` 只保存与模板默认不同的开关；**`_on_template_changed()` 切换模板不覆盖用户手动开关，`rule_overrides` 原样保留**；仅「恢复模板默认」按钮（`_reset_rules`）清空 overrides；`_build_ruleset()` 另套用当前开关控件状态。
19. **扫描 PDF 渲染链（v1.4.8 / P1）**：`parse_pdf()` 用 `pypdf` 逐页读取，须把 `(page, path, pi)` 传给 `ocr_func`；`ocr_pdf_page()` 用 PyMuPDF 打开源 PDF 渲染对应页（pypdf.PageObject 无 `get_pixmap`），并兼容单参数自定义 `ocr_func`；`requirements.txt` 与 `TextPurifier.spec` 必须同时声明/收集 `pymupdf`/`fitz`（v1.4.7 及更早因缺此依赖且调用错误，扫描 PDF OCR 静默返回空）。
21. **Markdown 表格是原样块（v1.8.5）**：`parse_md()` 把 GFM 管道表格整体收成一个 `meta={"table": True}` 的 BODY 块；`cleaner` / `ocrfix` / `formatter` 必须跳过它（否则规则删格、行合并或缩写进都会破坏列结构）；TXT 由 `tables.render_text_table()` 对齐输出，HTML/EPUB 由 `tables.render_html_table()` 转 `<table>`，MD 原样输出；`parse_file()` 对扫描版 PDF 的 OCR 结果写入 `quality.issues`（`ocr_unavailable` / `ocr_used`），不得写进 `report.errors`（那会让流水线提前中止）。
20. **打包形态与依赖收集（v1.8.1 onedir）**：`TextPurifier.spec` 使用 `EXE(exclude_binaries=True)` + `COLLECT(..., contents_directory="_internal")`，产出 `文本净化器.exe` + `_internal\`（DLL / PYD / 模型 / assets），部署时必须同级整体复制；`app_root()` 取 exe 所在目录（不是 `_internal\`），`resource_path()` 走 `sys._MEIPASS`（onedir 下指向 `_internal\`）；必须 `collect_all` RapidOCR/ONNXRuntime 模型与 DLL、PyMuPDF 渲染组件；不启用 UPX（避免加载 DLL 时二次解压）；打包须使用依赖齐全的 Python 3.13 环境（v1.4.3 曾因误用 3.15 导致 OCR 不可用）。

## 5. 常见坑

| 现象 | 原因 | 怎么避免 |
| --- | --- | --- |
| 打包后 exe 的 `[OCR引擎]` 失败 | 误用未安装 RapidOCR/ONNXRuntime 的 Python 环境（v1.4.3 曾绑定 3.15） | 用 3.13 环境 `python -m PyInstaller TextPurifier.spec`，打包后跑 `--selftest` 核对 `[OCR引擎] OK` |
| 只复制了 `文本净化器.exe`，双击报缺少 DLL / 初始化失败 | onedir 模式下 exe 依赖同级 `_internal\` | 部署与迁移必须把 `文本净化器.exe` 与 `_internal\` 一起复制（v1.8.1 起；旧 onefile 不受此限） |
| 扫描 PDF 无 OCR 文本，但 `[OCR引擎]` OK（v1.4.7 及更早） | `ocr_engine.ocr_pdf_page()` 依赖 PyMuPDF 渲染页面，旧版 requirements/spec 未声明收集；且 `parse_pdf()` 传的是 pypdf 页面，无 `get_pixmap()`，异常被静默吞掉 | v1.4.8 已补齐依赖、收集与渲染链；跑 `--selftest` 核对 `[扫描PDF OCR] OK` |
| UTF-8 正文开头乱码、标题分章丢失 | 假 BOM（H-02）或真 UTF-16 BOM 的 `\ufeff` 残留（H-21） | 保持 `encoding.py` 整本解码与流式解码两条路径同步 |
| 单页/短页 PDF 正文静默消失 | 首尾窗口重叠导致同一行重复计数达到跨页阈值（H-16） | 保持窗口 set 去重与单页阈值 `total+1` |
| 正文被整段删、URL 吞后文、引号内台词被吞 | 广告段整删策略过激、尾部字符类过宽、缺 `dialogue_safe`（H-22/R-01/R-02/R-03） | 遵守 §4 第 4–7 条，改动后跑含正文混合段与引号台词的回归 |
| 正文短句被升成章节 | BODY→CHAPTER 升级未与降级对称（H-08） | 升级分支同样排除含句末标点的正文短句 |
| 改了规则开关但重启后失效 | 只持久化与模板不同的 `rule_overrides`；切换模板按 I12 **保留** overrides，点「恢复模板默认」才会清空 | 看 `app.py:_on_template_changed` / `_collect_rule_overrides` / `_reset_rules` |
| 批量处理污染源书库或输出双层嵌套 | 直接调用 `core/pipeline.process_file()` 且 `output_dir` 为空时会回落到「源文件目录/净化输出」；GUI/批量才显式传 `ROOT/输出` | 直接调用 core API 时务必显式传 `output_dir`；批量保持纯文件名 `basename` |
| 干跑前后正文变了 | 某步骤未传 `mark_only`，或 `quality.deduplicate()` 仍移除 `doc.blocks`（H-05） | 遵守 §4 第 12 条，干跑回归核对 blocks/章节数不变 |
| 配置损坏后用户设置丢失 | `load_config()` `:241` 备份为 `config.json.corrupt` 后回落默认，下次保存写新默认值；恢复需人工处理 `.corrupt` | 保留 `.corrupt` 备份；H-18 尚未实测 |

## 6. 配置与状态文件

| 路径（相对 `ROOT`） | 读写方 | 损坏 / 回落行为 |
| --- | --- | --- |
| `config/config.json` | `app.py:241 load_config()` / `:262 save_config()`；顶层浅合并 `DEFAULT_CONFIG` | JSON 损坏则 `os.replace` 备份为 `config.json.corrupt` 并回落默认；写入用 `.tmp` + `os.replace` 原子替换；`ROOT` 不可写时整体回退 `%APPDATA%\TextPurifier` |
| `config/batch_state.json` | `core/batch.py:35 BatchState.save()` / `:43 load()` | `version != 1` 或 JSON 损坏返回空状态；切换 `source_dir` 丢弃旧状态；仅 `done` 且 mtime/size 不变才跳过 |
| `config/batch.log` / `batch.log.old` | `core/batch.py:109 _log()` + `app.py:167 prune_old_logs()` | 追加写；≥1MB 轮转为 `batch.log.old`（只留一份旧档）；mtime 超 7 天删除 |
| `config/selftest.log` | `app.py:1908 run_selftest()` | 每次 `--selftest` 覆盖写；文件名可由环境变量 `TP_SELFTEST_NAME` 覆盖；纳入 7 天清理 |
| `config/config.json.corrupt` | 仅 `load_config()` 生成 | 人工恢复用，不自动生成新配置 |
| `输出\` | `core/exporters.py export_document()` | 默认命名 `<basename>.净化版.<fmt>` / `.原始版.txt` / `.差异版.txt` / `.处理报告.json` / `.ads.txt` 等；v1.5.0 可按设置去掉后缀（`add_suffix=False`）、覆盖源文件（`overwrite=True`）并在 `原件备份\` 保留原件（`keep_original=True`） |

## 7. 怎么扩展

| 目标 | 固定接点 |
| --- | --- |
| 新增输入格式 | `core/parsers.py` 新增 `parse_xxx()` → 注册 `SUPPORTED` `:551` → 在 `parse_file()` `:554` 分派；统一转成 `List[TextBlock]` |
| 新增清洗规则 | `core/cleaner.py:build_rules()` 加 `_Rule`（`name` 与开关 id 同名）+ `core/rules.py:DEFAULT_RULES` 加 `RuleSpec` + 各 `SCENE_TEMPLATES` 补默认开关 + `app.py:RULE_HELP` 补帮助文案 |
| 新增场景模板 | `core/rules.py:SCENE_TEMPLATES` 添加配置字典（`rules` / `format` / `structure` / `clean` / `ocrfix` 五组），并确认 UI 模板下拉同步 |
| 新增纠错词 | `core/ocrfix.py` 的 `OCR_PHRASE_FIXES`（OCR 词组）或 `COMMON_TYPO_FIXES`（错别字），词组级单向映射，禁止单字双向对换 |
| 自定义正则清洗 | 已支持：`rules.custom_rules` + `compile_custom_rules()` + `cleaner.clean_document()`；UI 规则配置页每行 `正则 => 替换` |
| 新增输出格式 | `core/exporters.py` `SUPPORTED_OUTPUT` + 新增 `render_*` 或 `export_*` + `export_document()` 分支；`app.py` 输出格式勾选区同步。docx（v1.8.6）按整本一次性导出（懒加载 python-docx），与 epub/json 同属 `whole_fmts`「全本」产物 |
| 动态清洗器插件 | 预留扩展点，未实现（[进度.md](进度.md) 标 `[ ]`） |

## 8. 怎么验证

0. **一键冒烟**：仓库根 `py -3.15 verify_smoke.py`（ruff F/B/E9 + 文档一致性 + 编码 / 净化 / 统计 / 诊断包纯逻辑，约 1 秒；`--no-lint` / `--no-docs` 可跳过对应项）。
1. **内置自检（打包后必跑）**：`文本净化器.exe --selftest`（或 `python app.py --selftest`）。核对 `[核心处理]`、`[功能回归]`、`[OCR引擎]`、`[扫描PDF OCR]` 与 `=== 结果: 通过 ===`，退出码 0；结果写 `config/selftest.log`（`app.py:run_selftest()`）。`[扫描PDF OCR]` 会生成真实无文本层扫描 PDF 并走完整流水线识别。
2. **核心回归口径**（见 [进度.md](进度.md)）：v1.4.8 专项回归 20/20（扫描 PDF OCR 各场景 + v1.4.7 关键不变量 + H-20/I12 三态与 6 主题 × 5 页离屏冒烟）；v1.4.7 全量回归 32/32（13 条不变量 + v1.4.6 五项修复 + v1.4.7 七项修复）；v1.1.0 基线核心回归 28 项、批量与格式测试 16 项。修改核心步骤后须覆盖对应不变量回归。
3. **UI 离屏回归口径**：3 皮肤 × 2 明暗 × 5 页面构建与渲染、主题实时切换、窗口缩放、规则三列无溢出、图标与文字对比度 WCAG 审计（v1.4.0–v1.4.5 实测记录）。
4. **重新打包与部署**：
   ```powershell
   pip install -r requirements.txt
   python app.py
   python -m PyInstaller TextPurifier.spec --noconfirm --clean
   ```
   产出 `dist\文本净化器\`（`文本净化器.exe` + `_internal\`）；覆盖根目录旧版时先将旧版 exe（含旧 `_internal\`，如有）移入回收站，再把新产物中的 `文本净化器.exe` 与 `_internal\` 一起复制到 `D:\玩机工具\文本净化\` 并跑 `--selftest`。`文本净化器.exe`、`_internal\` 与 `config\`、`输出\` 同级；便携回退 `%APPDATA%\TextPurifier`。源码 `.gitignore` 忽略 `_test/`、 `_smoke_test.py` 等测试脚本，交付前清理测试脚本与临时文件。

## 9. 已知边界与未验证项

- **扫描 PDF OCR（v1.4.8 已闭环）**：v1.4.7 及更早因缺 PyMuPDF 依赖与渲染链调用错误实际不可用；v1.4.8 已补齐 `pymupdf>=1.26`、`collect_all("fitz"/"pymupdf")`、pypdf→PyMuPDF 渲染链与 `--selftest` 的 `[扫描PDF OCR]` 端到端检查，回归实测通过。
- **[进度.md](进度.md)「待验证 Backlog」**：H-10、H-13、H-18、H-11、H-12、H-17 等假设未实测；H-03/H-07/H-09 于 v1.4.7 实测通过（E 级），H-01 未复现永久关闭，H-04 确认为设计语义；H-20 于 v1.4.8 按 I12「保留用户 override」闭环。
- **预留未实现**：自定义清洗器动态加载插件、超时控制。
- **onedir 分发（v1.8.1）**：`文本净化器.exe` 必须与同级 `_internal\` 一起部署/移动，单独拷走 exe 不能运行；已在本机部署目录实机自检通过，未做代码签名与多版本 Windows 矩阵实测。
- **未实测场景**：长稳与超大书库并发压力、真实损坏 `config.json` 后新写入覆盖默认值（H-18）、输出目录与源目录重叠时的行为。
- **内存边界**：仅 TXT 为真流式（增量解码）；DOCX/EPUB 由 `python-docx`/`ebooklib` 整本载入容器，PDF 逐页提取，超大文件内存仍随文件增长。
- **预期保守行为**：广告段判定在剩余正文 ≥4 字时不整段删，可能保留少量纯广告句（如「支持他的作品吧，订阅支持。」），属设计取舍，非缺陷。
- **不修改源书库**：批量产物统一写 `ROOT/输出\` 并镜像子目录；直接调用 `core/pipeline.process_file()` 时若不传 `output_dir` 会回落到源文件目录，属于 core API 边界。

---

## 附录：原《PROJECT.md · 程序实现方式》全文

> 以下为优化前原文，保留以便追溯历史设计表述。章节编号沿用原版；与正文 §1–§9 或当前代码冲突时，以正文与代码为准。

# PROJECT.md · 程序实现方式

> 面向开发者/AI 的项目地图：架构、数据流、模块职责、关键设计决策。

## 一、整体架构

```
┌─────────────────────────────────────────────────────────────┐
│  app.py（PySide6 主窗口）                                     │
│  ├─ 处理中心   单文件/文本粘贴 → ProcessWorker（QThread）      │
│  ├─ 规则配置   46 条开关 + 白名单/黑名单/自定义正则            │
│  ├─ 批量处理   BatchWorker（QThread）→ BatchProcessor(线程池)  │
│  ├─ 报告中心   质量评分/命中/问题                             │
│  └─ 设置       三套皮肤/明暗/模糊/OCR 检测                     │
├─────────────────────────────────────────────────────────────┤
│  theme.py + backdrop.py + widgets.py（玻璃风格 UI 层）        │
├─────────────────────────────────────────────────────────────┤
│  core/ 处理内核（纯 Python，与 UI 解耦）                       │
│   parsers → cleaner → ocrfix → structure → formatter         │
│            → quality → exporters                             │
│   pipeline.py 负责编排上述步骤                                │
│   rules.py 提供规则开关与场景模板；ocr_engine.py 封装 RapidOCR │
│   batch.py 负责并发与断点续跑                                 │
└─────────────────────────────────────────────────────────────┘
```

**分层原则**：`core/` 不依赖任何 UI 代码，可独立用于命令行/脚本/批量服务；UI 只负责参数收集、异步调度与结果展示。

## 二、核心数据流

```
文件/文本
  │
  ▼
[parse_file]  按扩展名分派
  │  Document(blocks, chapters, volumes, metadata, report)
  ▼
[cleaner]     噪声剥离（规则命中→Hit 记录；作者话/广告单独提取）
  ▼
[ocrfix]      OCR 错字/标点/全半角/断行/繁简（白名单保护）
  ▼
[structure]   分章/编号/标题/分卷/目录/边界修复/元数据
  ▼
[formatter]   换行/空行/缩进/标点/引号/省略号/破折号/场景符
  ▼
[quality]     去重/重复率/广告密度/乱码率/质量评分/指纹
  ▼
[exporters]   TXT/MD/HTML/JSON/EPUB + 报告 + 原始版 + 差异版
```

每个步骤都把「命中/修改」写入 `ProcessingReport.hits`，用于差异对比与审核报告；`dry_run` 时各步骤只记录不修改。

## 三、模块职责（core/）

| 模块 | 职责 | 关键实现 |
| --- | --- | --- |
| `models.py` | 数据结构 | TextBlock/Chapter/Volume/Metadata/Hit/Issue/QualityReport/Document；SHA-256 指纹 |
| `encoding.py` | 编码检测 | BOM 优先 → UTF-16 空字节特征 → charset-normalizer → 候选严格解码 + 中文可读性打分 |
| `parsers.py` | 多格式解析 | 每行分类为 标题/卷/章/正文/目录/简介/作者；PDF 双栏坐标排序、竖排合并、页眉页脚去重；EPUB 按 spine 顺序 + Dublin Core 元数据 |
| `cleaner.py` | 噪声剥离 | 12 类正则规则 + 广告段落判定（广告字符占比）+ 白名单保护 + 重复段/行去重 |
| `ocrfix.py` | OCR/乱码修复 | 词组级误识修复（OCR 词组表 + 错别字表）、对话保护、标点/空格修复、全半角、乱码率与严重乱码剔除、OpenCC 繁简转换（占位符保护专名）、断行合并、大小写/数字规范化 |
| `structure.py` | 章节结构 | 中文/罗马数字转换、分章、标题标准化、缺章/重复/字数异常检测、防盗章标记、sync_chapters 同步章节块与字数 |
| `formatter.py` | 排版标点 | 换行/空行/空格/零宽字符、中文标点统一、引号配对、省略号/破折号、长段拆分/碎段合并、特殊排版识别 |
| `rules.py` | 规则引擎 | 46 条 RuleSpec、6 套 SCENE_TEMPLATES、RuleSet 管理开关/白名单/黑名单/自定义正则 |
| `quality.py` | 质量评估 | 段落/章节去重（实际移除重复正文）、SequenceMatcher 相似章节合并、重复率/广告密度/乱码率、综合评分、盗版源特征 |
| `exporters.py` | 输出 | 5 种格式渲染、EPUB 生成、unified_diff 差异版、报告 JSON、提取内容单独导出、嵌套目录创建 |
| `ocr_engine.py` | OCR | RapidOCR 单例惰性加载、双栏阅读顺序、PIL/PDF 图片识别 |
| `batch.py` | 批量 | 文件夹扫描、ThreadPoolExecutor 并发、JSON 断点状态（原子写 + mtime/size 校验）、快速取消、日志 |
| `pipeline.py` | 编排 | process_file / process_text 两个入口，按规则开关门控各阶段，串起解析→清洗→OCR/语言→结构→排版→质检→导出 |

## 四、关键设计决策

1. **统一中间表示**：所有格式先转成 `List[TextBlock]`，后续处理与来源格式无关，便于扩展新格式。
2. **流式处理**：txt 逐行、docx 逐段、pdf 逐页、epub 逐章，避免整本加载爆内存；大文件也能处理。
3. **规则与数据分离**：清理规则集中在 `cleaner.build_rules()` 与 `rules.DEFAULT_RULES`，模板只切换开关，新增规则成本低。
4. **保守的文风保护**：小说正文默认不启用激进的形近字/语法改写；纠错表采用「错误词组→正确词组」的单向映射而非单字对换，避免把正常常用字误改；白名单命中的文本跳过清洗与改写；引号内对话默认不激进改写。
5. **可审计**：所有修改产生 `Hit`（规则名、位置、原文、替换、上下文），报告可回溯；差异版用 unified_diff。
6. **OCR 离线可打包**：选 RapidOCR(ONNXRuntime) 而非 Tesseract/PaddleOCR——纯 Python + ONNX 模型，无需外部二进制，能被 PyInstaller 完整收集；惰性加载避免启动变慢。
7. **UI 复用参考工具**：theme.py/backdrop.py 直接沿用 DailyChecker 的三套皮肤与毛玻璃算法，保证视觉一致（非纯白/纯黑）；widgets.py 按本工具需要精简重写。
8. **配置健壮性**：默认配置 + 浅合并；损坏文件备份为 `.corrupt` 后回退；程序目录不可写时回退 `%APPDATA%`。

## 五、打包说明（TextPurifier.spec）

- `collect_all("rapidocr_onnxruntime")` / `collect_all("onnxruntime")` 收集 ONNX 模型与 DLL。
- `collect_data_files` 收集 ebooklib 模板、opencc 词表、chardet/charset_normalizer 数据。
- `hiddenimports` 显式列出 core 子模块与 PySide6 组件。
- `excludes` 排除 QtWebEngine/QtMultimedia 等未用大模块以减小体积。
- 单文件 `console=False`，UPX 压缩（onnxruntime DLL 不压缩以保稳定）。

## 六、扩展点

- 新增输入格式：在 `parsers.py` 增加 `parse_xxx` 并在 `SUPPORTED` 与 `parse_file` 分派注册。
- 新增清洗规则：在 `cleaner.build_rules()` 加 `_Rule`，并在 `rules.DEFAULT_RULES` 加开关项。
- 新增场景模板：在 `rules.SCENE_TEMPLATES` 添加一份配置字典。
- 新增语言纠正词：在 `ocrfix.OCR_PHRASE_FIXES`（OCR 词组）或 `ocrfix.COMMON_TYPO_FIXES`（错别字）添加映射。
- 自定义正则清洗：已通过 `rules.custom_rules` + `cleaner.clean_document` 支持（UI 规则配置页可编辑，格式 `正则 => 替换`）。
- 自定义清洗器插件（动态加载外部脚本）：仍为预留扩展点。
