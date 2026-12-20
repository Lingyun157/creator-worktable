# 毕设开题答辩 PPT · 设计方案

## 全局视觉约定

### ① 画布与安全区
- 画布 1280×720，padding 左右 60、上下 60，内容区 1160×600（y 60–660）
- 页脚线 y=670，左「智能创作工作台 · 开题答辩」14px 灰，右页码 14px 主色
- 四区：页眉 y60–88 / 标题 y96–148 / 正文 y156–660 / 页脚 y670

### ② 配色（学术蓝，全篇锁定）
- 主色 #1E4FA8，深色 #0E3F8C，浅色 #E8EFF8 / #F0F5FC，中色 #3D7BD9
- 警示 #D9534F（≤3%），数据黄 #FFC107（≤3%），金色 0
- 文本 #1A2230 / #4A5568 / #8B97A8，线框 #D6DCE5 / #E5E7EB，背景 #FFFFFF / #F7F9FC
- 主色占比：Hero 页 15–20%，其余 ≤5%

### ③ 字体系统
- 中文 eaFontFamily: Microsoft YaHei；西文 fontFamily: Arial
- 封面主标 60px / 英文 title 40px / 章节大字 120px / 页面主标 34px
- 卡内标题 25px / 正文 22px / KPI 数字 72–96px / 注释页脚 14–16px

### ④ 视觉母题
- 主标题下方 1px 贯通细线（仅主标题一处）
- 页脚左下统一标识 + 右下页码

### ⑤ 配图清单
- 全篇 L1 视觉统一为「数据图表 / 流程 SVG」，不做摄影插画
- 图表数据均来自权威报告，页内标注来源

---

## 逐页设计

### P1 封面
- type: cover, role: hero, rhythm: peak, layout: 居中论文式
- 内容：中文主标「智能创作工作台」+ 副标「面向短视频创作的领域自适应智能体系统」+ 英文 title + 答辩人/专业/日期
- visual: 主色顶条 + 底部信息条；density: 字数约 60 / 图 0 / 留白约 40%
- anti_pattern: 禁烟花金装饰、禁人物照、禁页脚页码
- description: 开题答辩封面，交代题目、方向、答辩人与时间

### P2 目录
- type: catalog, role: supporting, rhythm: valley, layout: 编号条目录
- 内容：01 选题背景与意义 / 02 研究问题与主要任务 / 03 数据集方案与规模 / 04 研究基础与计划
- visual: 四个编号胶囊 + 摘要；density: 字数约 90 / 图 0 / 留白约 30%
- anti_pattern: 禁圆球编号、禁页脚
- description: 四个章节对应开题陈述主线

### P3 章节扉页 01
- type: section, role: transition, rhythm: transition, layout: 大数字 + 标题 + 要点
- 内容：01 选题背景与意义 + 三个子要点（短视频规模化 / AIGC 爆发 / 创作工具碎片化）
- visual: 大数字 01；density: 字数约 70 / 图 0 / 留白约 35%
- anti_pattern: 禁四卡预览、禁页脚
- description: 引入第一章

### P4 数据图表页：短视频用户触顶
- type: content, role: supporting, rhythm: valley, layout: 主图 + 右侧洞察
- 内容：折线图 2018–2025 短视频用户规模（6.48/10.53/10.40/10.74 亿）；右侧 KPI 10.74 亿 / 95.4%；洞察：用户规模接近网民上限，竞争转向内容生产效率
- visual: L1 折线图占左 62%；density: 字数约 160 / 图 1 / 留白约 15%
- anti_pattern: 禁只摆数字不给判断、禁等宽卡片横排
- description: 用 CNNIC 数据说明短视频已是全民应用，增长空间从用户转向内容侧

### P5 数据图表页：AIGC 成为内容生产标配
- type: content, role: supporting, rhythm: valley, layout: 主图 + KPI 三联 + 结论条
- 内容：柱状图 AIGC 核心市场规模 2022–2026E（11.5/79.3/471.7/805.8/1665.3 亿元）；KPI：20 亿条 AI 生成内容（+14 倍）、6.02 亿生成式 AI 用户（+141.7%）、16.2 亿创作者账号
- visual: L1 柱状图占左 58% + 右侧三 KPI；density: 字数约 150 / 图 1 / 留白约 15%
- anti_pattern: 禁数据黄滥用、禁无来源标注
- description: 用协会与艾媒数据说明 AIGC 已规模化，创作工具智能化有真实需求

### P6 选题意义：双栏对照
- type: content, role: supporting, rhythm: valley, layout: 双栏对照 + 底部结论
- 内容：左「应用价值」降低创作门槛、一体化工作台；右「学术价值」领域自适应智能体、工具编排、受控发布；底部结论：符合培养方案「体现智能技术及其应用」
- visual: 两张淡描边卡 + 中央 VS + 底部主色结论条；density: 字数约 200 / 图 0 / 留白约 18%
- anti_pattern: 禁 50:50 无结论、禁深色卡多张
- description: 回答第一个问题——背景意义，落到应用与学术两层

### P7 章节扉页 02
- type: section, role: transition, rhythm: transition
- 内容：02 研究问题与主要任务 + 三个子要点（核心科学问题 / 五项任务 / 评测判据）
- visual: 大数字 02；density: 字数约 70 / 图 0 / 留白约 35%
- anti_pattern: 禁四卡预览、禁页脚
- description: 引入第二章

### P8 核心问题与五项任务
- type: content, role: hero, rhythm: peak, layout: 顶部问题条 + 五步流程
- 内容：顶部「通用大模型如何按领域选工具、按流程编排、受控发布」；五步流程：数据集构建 → 智能标注 → 工具编排（MCP/Skill） → 工作流与发布门禁 → 评测实验
- visual: L1 流程 SVG 占主体 + 顶部主色问题条；density: 字数约 170 / 图 1 / 留白约 18%
- anti_pattern: 禁流程节点不等宽、禁无底部锚点
- description: 回答第二个问题——要解决的问题与五项设计任务

### P9 评测判据与范围边界
- type: content, role: supporting, rhythm: valley, layout: 左表格 + 右边界卡
- 内容：左 E1–E5 五组实验对照表（方法/基线/判据）；右「研究范围界定」四卡：百亿参数模型全量微调留作后续研究、分布式存储与数据库组件不在本课题范围、容器化编排部署不在本课题范围、多用户并发聚焦单人创作闭环，附范围取舍原则
- visual: Table 占左 58% + 右侧浅色卡；density: 字数约 210 / 图 0 / 留白约 12%
- anti_pattern: 禁表格字号 <18、禁警示色超 3%
- description: 说明研究范围可控、判据可量化，回应整合类课题的质疑

### P10 章节扉页 03
- type: section, role: transition, rhythm: transition
- 内容：03 数据集方案与规模 + 三个子要点（两套数据 / 2000+3000 条规模 / 公开集为主+自主补漏）
- visual: 大数字 03；density: 字数约 70 / 图 0 / 留白约 35%
- anti_pattern: 禁四卡预览、禁页脚
- description: 引入第三章

### P11 数据集规模与两套数据
- type: content, role: hero, rhythm: peak, layout: 左侧 KPI + 右侧双卡
- 内容：KPI 2000 条（4 领域 ×500）；左卡视觉分类集（以 ChinaOpen-1k / Youku-mPLUG 公开集为主，自主采集长尾场景补漏，视频→领域标签，喂 E1）；右卡指令微调集（3000 条三元组，选自 BELLE / Firefly / COIG 公开指令集，喂 E4 QLoRA）；底部结论：以公开数据集为主体、自主采集标注补漏，来源可核验、划分可复现
- visual: KPI 巨数字 + 两卡 + 结论条；density: 字数约 180 / 图 0 / 留白约 18%
- anti_pattern: 禁两套数据混为一谈、禁无结论条
- description: 回答第三个问题——数据集规模与结构

### P12 数据集来源与构建方案（公开为主、自主补漏）
- type: content, role: supporting, rhythm: valley, layout: 左表格 + 右原则卡（复用 P9 表格版式）
- 内容：表格列出 5 个权威公开数据集（ChinaOpen-1k / 中国人民大学·腾讯 / 1000 条 B站视频；Youku-mPLUG / 阿里达摩院 / 千万级视频文本对；BELLE / 贝壳 / 约 100 万中文指令；Firefly / YeungNLP / 约 110 万中文指令；COIG / 智源 BAAI / 约 30 万中文指令）；右侧构建原则四卡：公开可下载 / 许可清晰 / 领域筛选 / 自主补漏（长尾场景自主采集 + 人工标注）；底部说明：以公开集为主体提供素材与标签，长尾场景自主采集标注补漏，经抽帧、领域筛选与人工核验构建
- visual: 6×3 表格占左 58% + 右侧四卡；density: 字数约 210 / 图 0 / 留白约 12%
- anti_pattern: 禁只列名字不给来源、禁编造数据集
- description: 明确数据获取来源，公开集为主 + 自主采集补漏，回应"数据来源"与"覆盖长尾"质疑

### P13 采集流水线与现有基础
- type: content, role: supporting, rhythm: valley, layout: 上部五步流程 + 下部基础卡
- 内容：流程 数据获取（公开集 + 自主采集）→ 关键帧抽取 → 分类头预标注 → 人工核验 → JSONL 导出（固定种子 8:2）；基础卡：现有 16 个工具、287 项测试通过、1.5B 参数轻量级领域模型 QLoRA 微调路线已完成可行性验证
- visual: 胶囊步骤串 + 三卡 + 底部结论；density: 字数约 190 / 图 1 / 留白约 15%
- anti_pattern: 禁胶囊不等宽、禁缺人工核验环节
- description: 说明数据集可获得、流程可执行、已有原型基础支撑可行性

### P14 结束页
- type: ending, role: hero, rhythm: peak, layout: 居中感谢
- 内容：「感谢各位老师 · 敬请指正」+ 一行课题名
- visual: 主色顶条 + 居中大字；density: 字数约 30 / 图 0 / 留白约 45%
- anti_pattern: 禁烟花金装饰、禁页脚页码
- description: 答辩结束页
