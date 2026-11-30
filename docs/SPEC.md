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
