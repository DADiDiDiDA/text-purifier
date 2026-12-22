# PROJECT.md · 程序实现方式

> 面向开发者/AI 的项目地图：架构、数据流、模块职责、关键设计决策。

## 一、整体架构

```
┌─────────────────────────────────────────────────────────────┐
│  app.py（PySide6 主窗口）                                     │
│  ├─ 处理中心   单文件/文本粘贴 → ProcessWorker（QThread）      │
│  ├─ 规则配置   45 条开关 + 白名单/黑名单/自定义正则            │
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
| `rules.py` | 规则引擎 | 45 条 RuleSpec、5 套 SCENE_TEMPLATES、RuleSet 管理开关/白名单/黑名单/自定义正则 |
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
