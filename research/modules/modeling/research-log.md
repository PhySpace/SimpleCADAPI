# 调研日志：模块 B — CAD 建模、几何计算与运行时

## 基线

- **源码基线**：Git `master`，commit `389d430667679d5fda3188956b023542aa4237f2`（`ci(release): accept a .postN tag`）。开始时 `git status --short --branch` 为 `## master...origin/master`，无文件变更。本轮未拉取、未切换分支、未修改源仓库。
- **工作区**：`E:/CAD`，仓库在 `E:/CAD/SimpleCADAPI/`，知识库在仓库外同级 `E:/CAD/research/`。本模块目录 `E:/CAD/research/modules/modeling/` 为新增。
- **环境**：Windows 11；`E:/CAD/.venv` 中的 `simplecadapi 2.3.0.post1`，Python `3.13.9`、marimo `0.25.0`。安装版与 `pyproject.toml` 版本号一致，未验证原生二进制与本地 checkout 逐字节一致。
- **本轮方式**：纯源码/文档/测试阅读，未运行新的 smoke test。MV-01 与 RT-01 的最小复现已在[第三阶段](../../progress/research-log.md#第三阶段横向探索)完成，本轮只做源码级确认与边界分析，不重跑。

## 阅读范围与证据来源

| 主题 | 阅读的文件（关键） |
| --- | --- |
| Python 公开 API 与绑定 | `src/simplecadapi/__init__.py`（公开面与别名）、`_glue/__init__.py`（install 入口）、`_glue/compat.py`（错误翻译/signature/docstring/Pieces 包装）、`_cpp/errors.py`（SimpleCADError）、`_glue/pieces.py`（Pieces 语义）、`_glue/session.py`（GraphSession 的 Python 侧） |
| 绑定层 | `src/cpp/bindings/python/bind_ops_geometry.cpp`（L1-320：box/cylinder/circle/spline 等绑定、Length/Point3/Direction3 caster、docstring 约定） |
| Notebook runtime | `runtime/{runner,executor,cache,deps,params,projection,config,children,cells,lineage,_marimo}.py`（全读） |
| 容差与构建身份 | `params/tolerance.py`（worst_case 区间 + rss 敏感性传播）、`build/keys.py`（generator_profile）、`build/dependencies.py`（FileInput/read_stable_file/snapshot_file_inputs） |
| 设计文档 | `src/cpp/ARCHITECTURE.md`（分层/约定/错误规范/移植映射）、`design-docs/part-holds-one-solid.md`、`design-docs/stable-refs-design.md`（TopoDelta/ElementRef/tag view） |
| 示例（建模验证） | `examples/flange_plate/{flange_plate.py,REQUIREMENTS.md,verify.py}`（全读） |
| 测试覆盖 | `test/test_notebook_runtime.py`、`test_element_ref_history.py`、`test_cell_memory.py`、`test_cell_cache_store.py`、`test_cache_lineage_entries.py`、`test_name_digests.py`、`test_error_diagnostics_{boolean,blend_ql,sketch,sweep_loft}.py`、`test_boolean_clean.py`（函数清单级） |
| 公共调研 | `research/{README,architecture/*,overview/*,cases/modeling-workflow,progress/*,opportunities/*}`（全读） |
| C++ 子调查 | `core/`、`kernel/`、`topo/`、`semantic/`、`ops/{geometry,features}/`、`sketch/`、`ql/`、`reactive/`、`io/`（由三个并行只读子调查覆盖，结论并入 architecture.md 与 mechanisms/） |

## 已建立的证据要点（供各文档引用）

1. **两层拆分**：建模 API 在 C++（`src/cpp/`，pybind11 扩展 `simplecadapi._cpp`），Python 侧是转发/适配（`_glue/`、`_native/`）。`__init__.py` 从 `simplecadapi._cpp` 批量导入并打别名；`compat.prepare` 一次性把 `scad::Error` 翻译成 `SimpleCADError`、给 pybind11 builtin 补 signature/docstring、装 Pieces 包装和 GraphSession 录制包装。
2. **cell 缓存叠在 marimo 之上**：marimo 按 cell code + 读取值 key 缓存；SDK 在其上叠 per-cell 依赖摘要（本地模块/子 notebook/声明 inputs），条目存在 `<state>/cache/<digest>/`。digest 由 `dependency_digest`（deps.py:676）算出，含 `generator_profile()`（SDK/OCCT 版本、python abi、platform、semantic registry version）与 marimo 版本。
3. **RT-01 根因**：`file_digest`（deps.py:712-737）以 (mtime_ns, size) 记忆内容摘要；`settled`（mtime 距今 > 2s）且签名命中时直接复用，不重读。等长替换 + 保留 mtime → 旧摘要 → 命中旧缓存。对比 `build/dependencies.read_stable_file`（43-112）每次都完整读并校验前后 stat 身份，是"产品定义快照"的健壮路径，两者分工不同。
4. **每 cell 一个 GraphSession**：`SimpleCadExecutor` 为每个 cell 起独立 `GraphSession`（shared_lineage），cell key 作 namespace（cells.py:51-63），源位置按 cell 映射。缓存恢复时 lineage 节点随 entry 一起写/读（runtime/lineage.py），保证恢复值带操作图。
5. **产品投影**：`find_product`（projection.py:128）按 notebook id 找唯一未被读的 Part/Assembly；`project_product` 重建 definition session，只收达产品的节点；`kind="part"` 可隐式把唯一 open solid 包成 Part（`SeveralOpenBodiesError` 处理多体）。
6. **Pieces 语义**：`cut_rsolid` 切分时返回 `Pieces(list)`；`compat.with_signature` 按 `SPLITS/TAKES_PIECES` 决定逐 piece 还是整体应用。Pieces 是 notebook 值不是产品（part-holds-one-solid.md:81-82）。这是 MV-01 下游 AttributeError 的机制来源。
7. **容差传播**：`params/tolerance.py` 在标量表达式图（Var/Expr/Const）上做 worst_case（区间算术 + affine 依赖感知）与 rss（一阶敏感性）传播，用 Fraction/Decimal 保证精度，拒绝跨越奇异点/定义域。

## 待办 / 未覆盖（第一轮）

- 未重跑 MV-01/RT-01（已有第三阶段最小复现，本轮静态确认）。
- 未构建本地原生二进制，未验证安装版与 checkout 逐字节一致。
- 未读 `recording/serializer.py`、`build/definition.py` 全文（产品定义/打包细节，仅在投影/快照处引用）。
- 未做性能分段测量（大装配耗时分布仍缺，见 [open-questions](open-questions.md)）。

---

# 第二轮：运行时验证与性能测量

**基线**：源码仍为 `master` / `389d430667679d5fda3188956b023542aa4237f2`，未改动源仓库。运行环境 Windows 11 / Python `3.13.9` / 安装版 `simplecadapi 2.3.0.post1`（**未验证与本地 checkout 构建逐字节一致**，运行时结论严格限定在安装版探针）。验证脚本全部位于仓库外 `E:/CAD/rt02-scratch/`（`input-case`、`module-case`、`mv01-case`、`perf-case`）。

## 运行时验证（实际运行）

| 验证 | 命令/脚本 | 结果 |
| --- | --- | --- |
| RT-01 声明输入 | `rt02-scratch/input-case/driver.py`（暖进程）+ `cold_driver.py`（冷进程） | 同戳等长替换暖进程得旧几何 w=10；cache=False / 冷进程 / 正常改 mtime 均 w=20。**已复现**。 |
| RT-01 本地模块 | `rt02-scratch/module-case/driver.py` + `cold_driver.py` | 同戳等长替换暖进程得旧几何，**且 cache=False 也失效**（`refresh_local_modules` 吃旧摘要不 drop 旧模块）。冷进程正确。**已复现，比声明输入更严重**。 |
| MV-01 孔阵边界 | `rt02-scratch/mv01-case/driver.py`（24/25 孔，cache=False） | 24 孔相邻距 11.029mm 成功、24 独立孔壁；25 孔相邻距 10.591mm 守卫不拦截，`AttributeError: 'Pieces' object has no attribute 'get_volume'`。**已复现**。 |

## 性能测量（u_link_motor_mount，2 部件装配）

- **子进程端到端**（`perf-case/measure.py`）：import 1.48s；冷启动(cache=True) 27.87s；暖(cache 命中) 3.07s；无缓存重建 7.81s。注意：冷 vs 无缓存的 20s 差距经 cProfile 对照判定为**测量顺序的 OS 冷启动假象**，非 cache 写入真有 20s 开销。
- **进程内分段**（`perf-case/segment.py`）：无缓存重建 6.15s；pickle 装配 0.122s（12.9 MB）、两部件 0.074s。
- **cProfile 归因**（`profile_cold.py`/`profile_nocache.py`，冷/无缓存两档接近）：`validate_graph_ownership`（投影 lineage 解析）~7.2s、`prefetch.wait` ~5.5–5.8s、依赖摘要（`digest`+`names_tag`+`definition_digest`）~4.5s、marimo cache 机制 ~2.3s；实际 OCCT 几何与 BRep pickle 均不在前列。**结论：运行时（投影/摘要/调度）主导，非几何内核**；但 cProfile 会放大纯 Python 开销，标「尚待验证」，详见 [problems/pf01](problems/pf01-projection-lineage-cost.md)。

## 静态排查

- 示例参数守卫普遍用裸 `assert`：`flange_plate.py:104-120`、`integrated_bldc_joint_actuator/dimensions.py:204-216`、`l_link_motor_mount/dimensions.py:310-317`；多数示例（11/18）无 `REQUIREMENTS.md` 也无守卫。见 [problems/mv02](problems/mv02-guard-assert.md)。

## 第二轮产出

- `research/modules/modeling/problems/`：`README.md`（索引）+ `rt01-cache-invalidation.md`、`mv01-flange-hole-overlap.md`、`mv02-guard-assert.md`、`pf01-projection-lineage-cost.md`、`not-recommended.md`。
- 同步更新本日志、[findings](findings.md)、[open-questions](open-questions.md)、[README](README.md)。
