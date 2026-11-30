# RT-01：同时间戳等长替换使热缓存返回旧几何

**分类**：已复现的 SDK/运行时缺陷。
**承接**：公共候选 [RT-01](../../../opportunities/parametric-runtime.md)。

## 现有实现

`file_digest`（[`runtime/deps.py:712-737`](../../../../SimpleCADAPI/src/simplecadapi/runtime/deps.py#L712-L737)）以 `(st_mtime_ns, st_size)` 记忆文件的 sha256 内容摘要：`settled`（mtime 距今 > 2 秒）且签名命中时直接复用缓存摘要，不重读。该摘要经 `dependency_digest`（[`deps.py:676-695`](../../../../SimpleCADAPI/src/simplecadapi/runtime/deps.py#L676-L695)）进入 per-cell 缓存目录名，也用于 `refresh_local_modules`（[`deps.py:221-245`](../../../../SimpleCADAPI/src/simplecadapi/runtime/deps.py#L221-L245)）判断本地模块是否变化。

## 根因

`(mtime, size)` 不是内容摘要的唯一代理：等长替换 + 用 `os.utime` 恢复原 mtime 会命中旧摘要。进程内 `_digests` 记忆使该错误跨多次 `run_notebook` 持续（长期编辑器进程正是此场景）。

## 证据（本轮运行时复现）

脚本：`E:/CAD/rt02-scratch/input-case/{driver,cold_driver}.py`、`module-case/{driver,cold_driver}.py`。模型：`width × 2 × 3` 的盒子（体积 = 6×width）。

**声明输入文件（`width.txt`）**，同进程暖记忆：

| 步骤 | 结果 |
| --- | --- |
| 写 `"10"`，mtime=now−5s，run(cache=True) | w=10, vol=60 |
| 写 `"20"`（等长），`os.utime` 恢复同 mtime，run(cache=True) | **w=10, vol=60（旧几何）** |
| run(cache=False) | w=20, vol=120 |
| 正常改 mtime 后 run(cache=True) | w=20, vol=120 |
| 冷进程（同戳 `"20"`，cache=True） | w=20, vol=120 |

**本地 Python 模块（`dims.py`：`WIDTH = 10.0` → `20.0`）**，同进程：

| 步骤 | 结果 |
| --- | --- |
| `WIDTH = 10.0`，mtime=now−5s，run(cache=True) | w=10, vol=60 |
| `WIDTH = 20.0`（等长），恢复同 mtime，run(cache=True) | **w=10, vol=60（旧几何）** |
| run(cache=False) | **w=10, vol=60（旧几何，仍失效）** |
| 正常改 mtime 后 run(cache=True) | w=20, vol=120 |
| 冷进程 | w=20, vol=120 |

## 触发场景

- 文件同步/还原工具（Dropbox/rsync/git checkout 等）保留源时间戳地替换文件。
- 长期运行的编辑器 kernel（`SimpleCadExecutor` 复用 `_digests` 与 `sys.modules`）内反复 run。

## 验证结果

**已复现，限定在安装版单进程探针**。相比公共候选，本轮新增两点：影响面含**本地模块**；本地模块场景**`cache=False` 也失效**（因为 `refresh_local_modules` 也吃旧摘要，`sys.modules` 里仍是旧模块对象）。

## 改善思路（候选，未实施）

1. `file_digest` 对「大小相同」的文件不要完全信任 (mtime,size)，或额外纳入 inode/ctime，或对已记忆项做内容抽查。
2. `refresh_local_modules` 的失效判断独立于 `file_digest` 的暖记忆（或强制在进程内检测本地模块变化时重读）。
3. 长期看可考虑内容寻址（content-addressed）替代元数据寻址。

## 预期工作量

小（改 `deps.py` 的摘要缓存策略 + 若干回归测试）。

## 课程相关性

中：缓存/摘要的失效粒度、元数据寻址 vs 内容寻址，是计算机系统与图形学共通的正确性问题；可联系「内容可寻址存储」与「失效判定」的权衡。

## 验收指标

同戳等长替换在暖进程下拿到新几何；`test/test_notebook_runtime.py`、`test_name_digests.py` 等现有回归不破。
