# 任务三证据：训练快照与录像复查

快照是一次请求/应答，用服务；复查是长任务，需要进度和取消，用动作。

## 快照服务

服务：`/preview/save_snapshot`  
类型：`std_srvs/srv/Trigger`  
保存目录参数：`snapshot_dir`，默认 `runs/snapshots/`

尚未收到图像时的应答（[snapshot_empty.txt](snapshot_empty.txt)）：

```text
success=False
message='Cannot save snapshot: no /ball/debug_image has been received yet'
```

收到带检测圈的标注图后的应答（[snapshot_success.txt](snapshot_success.txt)）：

```text
success=True
message='/tmp/task3_snapshots/snapshot_1796128699_734631765.png'
```

保存的标注图已复制到 [snapshot.png](snapshot.png)：

![saved snapshot](snapshot.png)

服务重启入口：

```bash
ros2 launch ball_vision ball_pipeline.launch.py video:="$PWD/assets/clip_a.mp4" \
  paused:=true snapshot_input:=true snapshot_dir:=runs/snapshots

ros2 service call /preview/save_snapshot std_srvs/srv/Trigger "{}"
```

恢复供图后再次调用即可保存当前缓存的最新 `/ball/debug_image`。验证时使用片段 A 第 80 帧循环视频保证画面存在检测圈；服务应答中的路径可直接打开。

## 录像复查动作

动作：`/ball/review`  
类型：`ball_review_interfaces/action/ReviewBag`

### 完整跑完

命令：

```bash
ros2 run ball_vision review_client "$PWD/assets/reference_bag" \
  --start-frame 75 --frame-count 30
```

输出（[review_complete.log](review_complete.log)）：

```text
Goal accepted
Feedback: 10 frames, 2 detections
Feedback: 20 frames, 2 detections
Feedback: 30 frames, 6 detections
Status: SUCCEEDED
Result: Completed requested segment; frames=30; detections=6
```

### 中途取消

命令：

```bash
ros2 run ball_vision review_client "$PWD/assets/reference_bag" \
  --start-frame 15 --frame-count 90 --cancel-after 0.5
```

输出（[review_cancel.log](review_cancel.log)）：

```text
Goal accepted
Feedback: 10 frames, 0 detections
Feedback: 20 frames, 0 detections
Cancellation acknowledged
Status: CANCELED
Result: Canceled; these counts are partial; frames=24; detections=0
```

取消后的统计只覆盖已经处理的 24 帧，未完成请求的 90 帧。

## 复跑

```bash
source /opt/ros/jazzy/setup.bash
source ros2_ws/install/setup.bash

# 启动带快照订阅和复查动作的链路
ros2 launch ball_vision ball_pipeline.launch.py video:="$PWD/assets/clip_a.mp4" \
  paused:=true snapshot_input:=true review:=true

# 未收到图像时调用
ros2 service call /preview/save_snapshot std_srvs/srv/Trigger "{}"

# 恢复供图，收到检测标注图后调用
ros2 param set /video_source paused false
ros2 service call /preview/save_snapshot std_srvs/srv/Trigger "{}"

# 两次复查
ros2 run ball_vision review_client "$PWD/assets/reference_bag" --start-frame 75 --frame-count 30
ros2 run ball_vision review_client "$PWD/assets/reference_bag" --start-frame 15 --frame-count 90 --cancel-after 0.5
```
