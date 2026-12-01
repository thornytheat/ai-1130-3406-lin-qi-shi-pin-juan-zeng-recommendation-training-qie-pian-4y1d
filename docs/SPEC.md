# 临期食品捐赠推荐训练切片 · 业务规格

按事件时点连接供给快照，区分补录与可见时间，待领取窗口结束才形成监督信号。

区域食物银行算法运营员使用 `result.decision` 处理食品捐赠配对曝光日志。最终交付为可审计的领取预测训练样本与隔离记录。

有效请求的业务拒绝在结果体保留原因与交接动作。格式错误返回 422。输入时间使用样例所列业务日序或相对分钟，窗口结束点采用各阶段声明的比较方式。运行凭证按规范化 UTF-8 JSON 计算摘要，可用 `verify` 核对。

## 决策阶段

### exposure_clock

在观察水位截断曝光，保留未来曝光供补跑。

输入字段 `exposures`、`watermark`。
  
对账字段 `observed.0.id`、`after_watermark`。

### stock_asof

候选库存同时要求实效和公告可见时点不晚于曝光，并将缺失与零库存分开。

输入字段 `observed`、`snapshots`。
  
对账字段 `featured.0.available_units`、`featured.1.available_units`、`missing_snapshot`。

### pickup_labels

窗口末日可领取，观察不完整先待定；重复有效领取只编码一个正标签。

输入字段 `featured`、`pickups`、`watermark`、`window`。
  
对账字段 `labeled.0.label`、`labeled.0.label_day`、`labeled.1.label`、`unmatured`。

### warehouse_split

按日期切分，同时隔离训练尾部与验证期重叠的标签观察窗。

输入字段 `labeled`、`split_day`、`window`。
  
对账字段 `train_rows.0.id`、`eval_rows.0.id`、`embargo_rows`。

### donation_samples

训练与验证均具备样本时签发，并附隔离原因和可追溯摘要。

输入字段 `train_rows`、`eval_rows`、`embargo_rows`、`missing_snapshot`、`unmatured`。
  
对账字段 `decision`、`handoff.training_count`、`handoff.validation_count`。

## 修订对比与消费接管单

`compare`（HTTP `/api/compare`，CLI `compare`）在双跑结果之外附带 `takeover` 消费接管单；CLI `takeover <原单据> <修订单据>` 出单并直接读取最终有效快照。

接管单按曝光 `id` 对已签发快照做行级交接，写清三类动作：

- `withdrawn` 撤回：旧版有、新版无（含进入冷却隔离 `moved_to=embargo` 的行），`after=null`；
- `retained` 沿用：分区与字段均未变化；
- `replaced` 新版接替：字段变化、分区迁移（`partition_change.from/to`）或新版引入（`before=null`）。

裁决模式 `mode`：

- `blocked-keep-active`：修订版未签发（hold-snapshot），换版失败，保留旧版，一行不撤；
- `register-version`：旧版未签发而修订版签发，首次登记，无撤回；
- `retain-version`：两版校验和一致，沿用旧版；
- `local-takeover`：差异只落在训练侧，`diff_patch_allowed=true`，可只补差异、少撤样本；
- `full-version-switch`：差异触及验证侧，`diff_patch_allowed=false`，禁止只补差异以免两版同时有效，须整版换版。

修订后补录、晚到且跨过观察窗（领取日严格晚于曝光日 + window）的领取只进入 `rejected_late_pickups`，窗口末日仍可领取；超窗事件不参与标签编码，因此不可能由它把已签的零标签翻成正例。若同一曝光还因窗内补录发生 0→1，`late_pickup_positive_flips` 会列出这种伴随情形供复核，`signed_label_flipped_to_positive` 给出汇总标志。`takeover_id` 由两份源单据摘要派生，同一修订重跑不新增接管记录。

`read_effective_snapshot` 仅凭接管单（沿用行 + 接替行的 `after`，排除撤回行）重算快照，其校验和必须等于单子声明的 `effective_checksum`（`checksum_matches_order`）。
