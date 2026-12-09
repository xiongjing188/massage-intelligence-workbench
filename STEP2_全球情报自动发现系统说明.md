# 第二步｜全球情报自动发现系统

建设日期：2026-12-09

## 本轮已建设的功能
1. 多源发现连接器：Crossref、OpenAlex、Europe PMC、arXiv、Google News RSS、Reddit公开搜索RSS。
2. 主题词库：覆盖按摩执行机构、软体机器人/气动执行器、传感与控制、人体工学/康复、生物力学、专利、竞品新品、市场、用户VOC及跨行业迁移技术；检索词包含英语、中文、日语和韩语。
3. 候选资料收件箱：自动发现结果进入 discovery-inbox.json，不自动写入正式 intelligence-records.json。
4. 去重：按原始来源URL/DOI或标题生成稳定哈希ID；重复线索不重复入库。
5. 来源边界：每条线索保留发现源链接、优先原始来源链接、日期/作者/摘要（若来源提供）、发现时间、待核验状态。
6. 自动运行：GitHub Actions每日UTC 01:17（新加坡时间09:17）运行；同时支持手动触发并调整回溯天数和每个检索词结果上限。
7. 失败隔离：单个API/RSS失败只记录警告，不阻断其他来源；运行结果保留在Git提交历史中。

## 数据分层
- discovery-inbox.json：机器发现的候选线索，默认“待核验”。
- intelligence-records.json：正式累计资料库，只允许通过原始来源核验的记录进入。
- 自动采集器不生成未经核验的研发结论，不把聚合新闻页当成原始来源，不把预印本当作同行评审论文。

## 各来源的核验边界
- Crossref / OpenAlex：书目发现和DOI线索；须回到出版方页面核验。
- Europe PMC：生物医学索引/摘要或全文线索；需记录实际可访问层级。
- arXiv：预印本线索；须标注预印本/后续正式出版状态。
- Google News RSS：新闻检索线索；须追溯到品牌、出版方、专利局或其他原始来源。
- Reddit RSS：用户生成内容线索；不得推断总体发生率、医学效果或评论者购买身份。

## 当前未覆盖/不自动声称已解决的部分
- 专利法律状态：需逐件核查 USPTO、WIPO、EPO、各国专利局官方案卷；Google Patents仅作为检索入口。
- 市场规模/付费数据库：Statista、Euromonitor、GfK/NIQ等受访问权限限制，不能声称自动抓取其付费报告。
- 品牌官网新品：目前通过新闻检索发现候选；需要逐品牌维护官方新闻页/产品页清单并核验。
- 电商评论：平台反爬与服务条款限制，不能假称已实现全平台自动抓取。
- 图片：候选条目不自动抓取或展示未经核验的图片；后续须保留原始图片页面及版权/来源说明。

## 运维与验收
1. 在 GitHub Actions 中查看 Discover global massage intelligence 是否按计划运行。
2. 检查 discovery-inbox.json 的 total_candidates、new_candidates_this_run、verification_status。
3. 检查正式库记录数是否保持不变，除非经过人工/可信来源核验。
4. 如外部API限流/结构变更，查看 workflow 日志并调整对应连接器。

## 验收限制
本轮完成的是采集管道与自动运行配置的代码部署；首次 GitHub Actions 实际运行成功与否、外部API实时返回量，必须以首次workflow run日志为准，不能仅凭文件提交宣称已成功采集。
