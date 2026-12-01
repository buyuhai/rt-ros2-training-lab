# 任务四证据：预览实时性与复盘完整性

## 时效要求

预览用的结果有效期定为 **100 ms**：从源端发布原图的时间戳到预览收到对应检测结果，年龄超过 100 ms 即视为过期。场边预览给教练/操作员看，优先保证新鲜度，不要求每个源帧都有检测结果；训练复盘则要求原始帧完整入包，检测结果缺口可离线补算。

## 对照组设置

片段 A 两组都使用 30 FPS、50 ms 单帧处理时间、Best Effort、图像订阅深度 1、有效期 100 ms。基线是 `fifo`，最多保留 10 个待处理帧；候选是 `latest`，待处理队列只保留 1 个最新帧。两者都在检测节点内部队列满时丢弃旧帧，原图录包独立订阅 `/camera/image_raw`，不经过该队列。

```bash
python3 ros2_ws/scripts/benchmark.py assets/clip_a.mp4 runs/task04_a_fifo \
  --policy fifo --delay-ms 50 --valid-age-ms 100
python3 ros2_ws/scripts/benchmark.py assets/clip_a.mp4 runs/task04_a_latest \
  --policy latest --delay-ms 50 --valid-age-ms 100
python3 ros2_ws/scripts/benchmark.py assets/clip_b.mp4 runs/task04_b_latest \
  --policy latest --delay-ms 50 --valid-age-ms 100
```

## 数据

| 片段/策略 | 发布 | 处理 | 跳过 | 收到 | 有效 | 年龄 P95 | 原图入包 | 缺录 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A / fifo，待处理 10 | 116 | 87 | 29 | 87 | 3 | 550.93 ms | 116 | 0 |
| A / latest，待处理 1 | 116 | 78 | 38 | 78 | 78 | 83.88 ms | 116 | 0 |
| B / latest，待处理 1 | 101 | 68 | 33 | 68 | 68 | 84.54 ms | 101 | 0 |

完整字段见 [metrics.csv](metrics.csv)，各轮原始汇总见 [a_fifo_summary.csv](a_fifo_summary.csv)、[a_latest_summary.csv](a_latest_summary.csv) 和 [b_latest_summary.csv](b_latest_summary.csv)。启动日志中可见：

```text
subscription_depth=1 pending_policy=fifo   pending_depth=10 simulated_delay_ms=50
subscription_depth=1 pending_policy=latest pending_depth=1  simulated_delay_ms=50
```

原图缺录按 `source.csv` 的源端时间戳与录包内 `/camera/image_raw` 的 header 时间戳逐帧核对；三轮的 `missing_raw.csv` 都只有表头，缺录数均为 0。

## 选择

片段 A 的 fifo 基线只有 3/87 条结果在 100 ms 内，年龄 P95 为 550.93 ms，未达到预览时效要求；latest 的 78/78 条结果都在有效期内，P95 为 83.88 ms，达到 100 ms 要求。代价是处理覆盖率从 87/116 降到 78/116，旧帧在检测节点的待处理队列中被丢弃。选择 latest。50 ms 处理下结果间隔约 50 ms，上一份结果在等待下一份时可能短暂进入 `STALE`；这是旧结果过期语义，收到新结果后立即恢复，有效结果数按接收时年龄统计。

片段 B 使用相同设置复验，68/68 条结果在有效期内，P95 为 84.54 ms；原图 101/101 入包、缺录 0。片段 B 支持该选择，即新鲜度目标仍满足，且没有牺牲原始帧完整性。若训练复盘要求每个源帧都附带检测结果，latest 的 78/116 和 68/101 覆盖率不足；当前复盘只要求原图完整，检测可由单独回放补算。

## 暂停与恢复

暂停供图 2.0 秒后恢复，状态节选见 [pause_resume_excerpt.log](pause_resume_excerpt.log)：

```text
PAUSED
STATE STALE
STATE STREAM_LOST
RESUMED
STATE NO_DETECTION
STATS received=180 ...
```

暂停后旧结果先过期，随后触发结果流中断；恢复供图后收到新的结果，`STATS received` 从 164 增加到 180。未检出状态为 `NO_DETECTION`，过期状态为 `STALE`，断流状态为 `STREAM_LOST`。

结论：latest 达到自定的 100 ms 预览时效要求，fifo 基线未达到；两方案的原图录包都没有缺录。
