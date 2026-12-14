# 官方来源审查记录｜2026-12-14

**审查范围：**公开网站首页、正式情报主库、历史情报记录、竞品动态列表、资料来源导航及自动采集入口。  
**审查原则：**正式展示必须有企业/机构官方原始页面、官方专利局记录、官方学术出版方/学术数据库记录或授权平台原始VOC；第三方聚合页和媒体报道只能用于发现，不能单独作为正式证据。

## 1. 审查结果

| 对象 | 当前公开状态 | 本轮处理 |
|---|---|---|
| `weekly-intel.json` | 37条正式记录 | 移除Google News RSS与Google Patents来源记录；当前聚合站来源记录为0 |
| `intelligence-records.json` | 20条历史记录 | 移除2条仅有Google Patents链接的专利记录；当前聚合站来源记录为0 |
| `competitor-dynamic-leads.csv` | 4条正式竞品动态 | 仅保留企业官方新闻稿/产品页来源；媒体二手报道不再进入公开清单 |
| 首页 `index.html` | 正式网站页面 | 移除Google Patents链接、Sohu图片/报道、第三方零售商图片、Aju Press与Seoul Economic Daily媒体报道卡片 |
| 资料来源导航 `source-register.html` | 官方来源目录 | 移除Google News和Google Patents公开来源卡片；隐藏含第三方/待核验状态的企业主体审计文件链接 |
| 专利技术路线矩阵 | 保留 | 移除Google Patents入口，保留WIPO、EPO、CNIPA、USPTO、KIPRIS、J-PlatPat等官方检索入口 |
| 专利正式展示区 | 暂无可展示记录 | 历史第三方专利线索已撤下；官方专利局原文与案卷核验完成后再恢复 |

## 2. 具体撤下与更正

1. 原首页4组专利案例曾使用Google Patents作为主要公开文本来源。因尚未逐项完成USPTO/WIPO/EPO等官方案卷核验，全部从首页正式展示撤下。
2. 原跨行业Haptiknit案例依赖第三方专利聚合页，已改为“暂缓展示”，不再以该专利作为研发优先级依据。
3. Cuckoo Restino与Ceragem Wellmoa的竞品事件原先只有媒体报道支持，已从正式展示移除，等待品牌官方新闻稿/产品页。
4. SKG G7 Ultra腰部与H5-2产品图片原先来自媒体图片源和第三方零售商，已撤下图片，改为SKG京东自营旗舰店官方目录链接；只陈述目录中可见的型号名称，不扩展未经官方页面确认的参数。
5. Stryv新闻稿价格由“US$3,499”更正为“$3,499，原稿未明确币种”，不再擅自推断美元。

## 3. 自动采集规则调整

- Google News RSS只写入未公开展示的`candidate-news-discovery.csv`，不进入`weekly-intel.json`。
- `weekly-refresh.yml`增加校验，禁止`news.google.com`和`patents.google.com`链接进入正式情报库。
- `patent_discovery.py`已调整为构造EPO Espacenet官方记录链接和USPTO Patent Center官方申请案卷链接；由于EPO OPS/USPTO ODP API凭证尚未配置，自动专利接口尚未完成真实数据端到端验证。
- 论文自动发现使用Europe PMC官方学术数据库；正式论文记录保留出版方页面或DOI解析入口。若DOI无法解析到出版方原始页面，须降级为待核验，不得仅凭搜索摘要展示。

## 4. 本轮工程交付

新增`G7-contact-detection-validation-plan.md`，内容为项目内部研发试验设计，不属于外部情报。它先验证8路电机信号可观测性（OP01），再验证柔性背板形变与串扰（OP02）；不预设电机类型、不把电机电流等同人体接触力，也不在接触状态未确认时自动提高振动档位。

## 5. 未完成事项与恢复条件

- 专利：逐条取得官方专利局公开文本/案卷后，才可恢复专利案例。
- 竞品：Cuckoo、Ceragem等媒体线索，必须找到品牌官方新闻/产品页才能恢复。
- 论文：继续逐条核对出版方原文、日期、作者、DOI及全文核验深度；只有摘要/题录的项目必须如实标注。
- VOC：只接收授权导出的平台原始评价或可访问的官方商品评价页面；不使用媒体评论摘要替代。
- Pages部署：本审查记录提交后，需以最新GitHub Pages workflow成功为准确认网站正式更新。

**重要：**本报告只记录已执行的清理与核验范围，不表示全球所有历史资料已经完成逐条复核。未完成项不应显示为“已核验”。
