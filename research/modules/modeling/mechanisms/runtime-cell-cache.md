# 机制：notebook 运行时、cell 依赖图与缓存

## 它解决什么

`sca run` / `sca edit` 要能反复执行参数化 notebook，且改一个文件/参数只重算受影响的 cell、其余从缓存恢复。marimo 只按 cell code + 读取值 key 缓存，看不到 SimpleCAD notebook 还依赖的「本地模块、子 notebook、声明 inputs」，所以 SDK 在 marimo 之上叠了一层 per-cell 依赖摘要与 per-digest 存储。本机制覆盖执行、依赖分析、digest、缓存与产品投影。

## 1. 执行与每 cell 一个 session

- `run_notebook`（[`runner.py:130-181`](../../../SimpleCADAPI/src/simplecadapi/runtime/runner.py#L130-L181)）：读 `[tool.simplecadapi]` 头（`config.py`），用 marimo 的 `AppScriptRunner` 逐 cell 执行，`Evaluator(SimpleCadExecutor(scope), lifecycles)`。
- `SimpleCadExecutor`（[`executor.py:105-147`](../../../SimpleCADAPI/src/simplecadapi/runtime/executor.py#L105-L147)）：每个 cell 在独立 `GraphSession`（shared_lineage、cell key 作 namespace）里录制；先尝试缓存恢复，未命中则跑 body、`_store` 写缓存。
- cell key（[`cells.py:51-63`](../../../SimpleCADAPI/src/simplecadapi/runtime/cells.py#L51-L63)）= `c` + code 的 sha256 前 8 位（feature cell 用 slug 前缀），是 node id 的命名空间——node id 按 cell code 计数，缓存恢复不碰撞。
- 源映射：`NotebookCells` 把 frame 的 compile 文件名/行号映射回 cell 代码，cell 相对源位置可转文件位置。

## 2. 依赖静态分析（`deps.py`）

`cell_module_files`（[`deps.py:378-491`](../../../SimpleCADAPI/src/simplecadapi/runtime/deps.py#L378-L491)）为每个 cell 算出它依赖的外部文件，三类来源：

1. **本地模块**：AST 静态跟踪 `import`（`local_modules`/`_follow_imports`），相对导入、子包、模块又 import 的模块都算；`from m import x` 是**名字级**依赖（`NameDep`，改 `x` 的定义才失效，否则回退整文件）。
2. **子 notebook**：`use(...)` 的字面路径可静态 digest（`children.py::notebook_digest`，含其递归依赖）；计算路径的 `use` 依赖上一次 run 记录的 `deps.json`。
3. **声明 inputs**：`[tool.simplecadapi] inputs` 是每个 cell 的公共依赖。

`ancestors` 算「读过谁」，因为 marimo 按 cell code 而非值 key 上游——上游依赖的文件变化要沿数据流向下传播。

## 3. digest（`deps.py`）

- `file_digest`（[`deps.py:712-737`](../../../SimpleCADAPI/src/simplecadapi/runtime/deps.py#L712-L737)）：sha256 内容摘要，**以 (mtime_ns, size) 记忆**；`settled`（mtime 距今 > 2s）且签名命中时直接复用，否则重读。这是 RT-01 的根因（等长替换 + 保留 mtime → 旧摘要，见 [findings](../findings.md)）。
- `dependency_digest`（[`deps.py:676-695`](../../../SimpleCADAPI/src/simplecadapi/runtime/deps.py#L676-L695)）：对文件摘要 + `generator_profile()`（SDK/OCCT 版本、python abi、platform、semantic registry version，[`build/keys.py:237-246`](../../../SimpleCADAPI/src/simplecadapi/build/keys.py#L237-L246)）+ marimo 版本做 sha256，取 16 位。
- `CellDigests.digest`（[`cache.py:180-197`](../../../SimpleCADAPI/src/simplecadapi/runtime/cache.py#L180-L197)）：per-cell 拼「use 标记 + saved 参数 tag + 名字依赖 tag + 文件摘要」，kernel 模式下 `dynamic` 依赖的 cell 不缓存（只能 run 才知道）。

## 4. 缓存（`cache.py`）

- 存储布局 `<state>/cache/<digest>/`（`state_dir` = `__marimo__/simplecad-native/<file>/<id>`）。条目由 marimo 的 `LazyLoader` pickle，`CompressedFileStore` 对 ≥1KB 条目做 zlib level 1（assembly 百 MB pickle 压约 10 倍，解压在 reader 线程放 GIL）。
- `CellCache`（[`cache.py:391-609`](../../../SimpleCADAPI/src/simplecadapi/runtime/cache.py#L391-L609)）：一个 store 一个 digest；恢复时先 `_load_lineage`（把该 cell 的节点读回进程 registry，见 `runtime/lineage.py`），节点缺失则降级重跑该 cell；`teardown` 写条目 + 存 lineage + 存 `_CellMemory`。
- `_CellMemory`（[`cache.py:264-312`](../../../SimpleCADAPI/src/simplecadapi/runtime/cache.py#L264-L312)）：编辑器 kernel 长进程的内存缓存（默认 12 条），跨 `run` 复用已恢复/已跑对象，省去磁盘 unpickle（六轴臂 assembly 约 1 秒）。正确性靠 `_semantic_state`（`AnyShape._semantic_revision`）检测 shape 是否被原地改（apply_tag 等），改了则 drop 内存条目。
- `prune`：保留本次 run 用到的 digest + 上一次的，其余删除；回到旧值仍即时恢复。

## 5. 产品投影（`projection.py`）

- `find_product`（[`projection.py:128-174`](../../../SimpleCADAPI/src/simplecadapi/runtime/projection.py#L128-L174)）：找 id == notebook id、且不被其它 cell 读的那个 Part/Assembly；`kind="part"` 时可隐式把唯一 open solid 包成 Part（多体则 `SeveralOpenBodiesError`）。
- `project_product`（[`projection.py:273-334`](../../../SimpleCADAPI/src/simplecadapi/runtime/projection.py#L273-L334)）：重建一个 definition session，只 adopt 达产品的节点及其上游（死节点——预览、实验——不进定义），注册表达式/frame/tolerance requirements，走 `finish_part/assembly_definition`。

## 与其它机制的关系

- 缓存命中也要恢复操作节点（lineage），节点本身见 [operation-graph-and-recompute](operation-graph-and-recompute.md)。
- 编辑器 kernel 复用同一套缓存（`executor._kernel_cache`，`memory=True`），差异是 kernel 有 `_CellMemory` 且只留最近 64 个 digest。
- 缓存正确性边界（RT-01）与两条读文件路径的分工见 [findings](../findings.md)。
