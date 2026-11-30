> 本地环境准备见 [RUNNING.md](RUNNING.md)。当前执行环境不提供 Docker，不要先尝试 `docker compose`。

# 临期食品捐赠推荐训练切片

区域食物银行算法运营员用它处理食品捐赠配对曝光日志，取得可审计的领取预测训练样本与隔离记录。按事件时点连接供给快照，区分补录与可见时间，待领取窗口结束才形成监督信号。

## 启动与演示

```bash
docker compose up -d --build --wait
docker compose exec -T app python -m pantry_pit.cli assemble-samples --summary
docker compose exec -T app python -m pantry_pit.cli assemble-samples --case exception --summary
docker compose exec -T app python -m pantry_pit.cli inspect exposure_clock
docker compose exec -T app pytest -q
```

- 接口文档 `http://127.0.0.1:18285/docs`


调用 `/api/scenarios/regular` 或 `/api/scenarios/exception` 取业务单据，将其中的 `values` 原样 POST 到 `/api/run`。单独执行阶段时，可在接口文档里查看阶段契约。

CLI 的 `--input` 支持 JSON 文件与标准输入 `-`。`--stop-at` 可以在任一阶段停算。可将完整输出保存到文件，再执行 `verify <决策单路径> --input <原单据路径>` 核对。

运行 `compare <原单据路径> <修订单据路径>` 可以得到变更阶段和业务交接动作。HTTP 可将两份单据作为 `original` 和 `amendment` 提交给 `/api/compare`。

[业务规格](docs/SPEC.md)
