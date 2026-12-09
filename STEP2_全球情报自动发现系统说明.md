# 第二步｜全球情报自动发现系统

建设日期：2026-12-09

## 本轮已建设的功能
1. 多源发现连接器：Crossref、OpenAlex、Europe PMC、arXiv、Google News RSS、Reddit公开搜索RSS。
2. 主题词库：覆盖按摩执行机构、软体机器人/气动执行器、传感与控制、人体工学/康复、生物力学、专利、竞品新品、市场、用户VOC及跨行业迁移技术；检索词包含英语、中文、日语和韩语。
3. 候选资料收件箱：自动发现结果进入 discovery-inbox.json，不自动写入正式 intelligence-records.json。
4. 去重：按原始来源URL/DOI或标题生成稳定哈希ID；重复线索不重复入库。
5. 来源边界：每条线索保留发现源链接、优先原始来源链接、日期/作者/摘要（若来源提供）、发现时间、待核验状态。
6. 自动运行：GitHub Actions每日UTC 01:17（新加坡时间09:17）运行；同时支持手动触发，并在采集器/词库变更时触发验收。可调整回溯天数和每个检索词结果上限。
7. 失败隔离：单个API/RSS失败只记录警告，不阻断其他来源；运行结果保留在Git提交历史中。

## 数据分层
- discovery-inbox.json：机器发现的候选线索，默认“待核验”。
- intelligence-records.json：正式累计资料库，只允许通过原始来源核验的记录进入。
- 自动采集器不生成未经核验的研发结论，不把聚合新闻页当成原始来源，不把预印本当作同行评审论文。

## 官方专利与研究注册入口
已登记USPTO Patent Public Search/Patent Center、WIPO PATENTSCOPE、EPO Espacenet、CNIPA、J-PlatPat、KIPRIS、ClinicalTrials.gov及WHO ICTRP。它们是官方检索/案卷核验入口，不代表本轮已获得这些平台的API接入或自动抓取权限。USPTO官方说明将Patent Public Search用于公开专利文本检索、Patent Center用于申请状态与案卷查看；国际检索入口包括WIPO PATENTSCOPE与EPO Espacenet。

## 各来源的核验边界
- Crossref / OpenAlex：书目发现和DOI线索；须回到出版方页面核验。
- Europe PMC：生物医学索引/摘要或全文线索；需记录实际可访问层级。
- arXiv：预印本线索；须标注预印本/后续正式出版状态。
- Google News RSS：新闻检索线索；须追溯到品牌、出版方、专利局或其他原始来源。
- Reddit RSS：本轮实测返回404/429，已停用自动采集；如需稳定采集，需使用授权API或人工检索。

## 当前未覆盖/不自动声称已解决的部分
- 专利法律状态：需逐件核查 USPTO、WIPO、EPO、各国专利局官方案卷；Google Patents仅作为检索入口。
- 市场规模/付费数据库：Statista、Euromonitor、GfK/NIQ等受访问权限限制，不能声称自动抓取其付费报告。
- 品牌官网新品：目前通过Google News RSS发现候选；需要逐品牌维护官方新闻页/产品页清单并核验。
- 电商评论：平台反爬与服务条款限制，不能假称已实现全平台自动抓取。
- 图片：候选条目不自动抓取或展示未经核验的图片；后续须保留原始图片页面及版权/来源说明。
- 研发机会：不把它作为自动搜索分类直接生成结论；必须由已核验的技术、专利、竞品或VOC证据推导，并标注工程假设与验证计划。

## 首次实际运行验收（2026-12-09）
- GitHub Actions运行ID：48242580329；结果：success。
- 采集程序发现370条候选记录，去重后新增322条，已成功提交至仓库 `discovery-inbox.json`。
- 收件箱复核：322条，均保留primary_source_url；0条重复ID；状态全部为“待核验”。
- 来源分布：Crossref 101、OpenAlex 85、Google News RSS 136。
- 主题分布：科研论文186、技术研究27、竞品研究40、市场研究29、专利情报24、用户VOC16；研发机会不自动采集生成，需由核验后的证据推导。
- 失败/限制：Europe PMC本次请求超时；Reddit RSS出现404/429，已从自动采集流程停用并标记为受限；arXiv本次未形成可入库记录。不可将其描述为已稳定采集。
- 正式资料库 `intelligence-records.json` 未被候选采集器自动修改，322条均未晋升为已核验记录。

## 运维与验收
1. 在 GitHub Actions 中查看 Discover global massage intelligence 是否按计划运行。
2. 检查 discovery-inbox.json 的 total_candidates、new_candidates_this_run、verification_status。
3. 检查正式库记录数是否保持不变，除非经过人工/可信来源核验。
4. 如外部API限流/结构变更，查看 workflow 日志并调整对应连接器。

## 验收限制
本轮完成的是采集管道与自动运行配置的代码部署；GitHub Actions workflow状态已核实为active。首次实际采集结果尚未取得，须以首次workflow run日志及收件箱写入结果为准，不能仅凭文件提交宣称已成功采集。
