# 机制：序列化、网格生成与内容摘要

## 它解决什么

产品要能持久化（操作图 JSON、shape 二进制、B-Rep 指纹）、预览/导出要能网格化、缓存/重算要能摘要。本机制覆盖 io 层的三件事：序列化（两层）、网格生成（OCCT 三角化 + 拓扑映射）、内容摘要/指纹（sha256/brep_sha256 等），并顺带厘清「抗噪量化」在哪一层。

## 1. 序列化（两层，`io/`）

- **操作图 JSON**（[`graph.cpp:495-664`](../../../SimpleCADAPI/src/cpp/src/reactive/graph.cpp#L495-L664) 的 `OperationGraph::to_value/to_json`）：schema `"2.0"`、`producer_version`、`capabilities`，每节点 `node_id/op/params/inputs(ids)/output_count/tags/display/source/param_exprs/context/semantic_delta/topo_delta` + `edges`。恢复 `from_value`（`:789-854`）按依赖序重建、经 registry adopt 外来节点、重链 expressions/frames。操作图存的是**产生 B-Rep 的操作**，不是 B-Rep 字节。
- **Shape 状态 + B-Rep 二进制**（[`serialize.cpp:157-226`](../../../SimpleCADAPI/src/cpp/src/io/serialize.cpp#L157-L226)）：magic `"SCADSHAP"` + 40 字节头（u16 major/minor、u32 flags、u64 state_size/brep_size、u32 crc32）+ 状态紧凑编码 + `to_brep_bytes`。状态捕获 `format/version/root_kind/entities`（每实体 kind/index/topo_id/bindings/lineage/metadata/runtime）；派生 `"mesh."` runtime 键不落盘。**网格不序列化**——它是派生数据，按需重算并缓存。
- codec：`json.cpp`（RFC 8785 canonical + python 风格）、`value_codec.cpp`（紧凑二进制）、`tag_codec.cpp`（tag binding/witness 解码）。

## 2. 网格生成（`io/mesh.cpp`、`io/mesh_cache.cpp`）

- `meshed_copy`（[`mesh.cpp:35-47`](../../../SimpleCADAPI/src/cpp/src/io/mesh.cpp#L35-L47)）：`BRepBuilderAPI_Copy`（copyGeom/copyMesh 都 false，共享几何、不添东西）+ `BRepMesh_IncrementalMesh(IMeshTools_Parameters{...})`——调用者 shape 不受影响、不被别的线程污染。
- `extract_face`（[`mesh.cpp:55-92`](../../../SimpleCADAPI/src/cpp/src/io/mesh.cpp#L55-L92)）：读 `BRep_Tool::Triangulation`，变换到世界坐标；`TopAbs_REVERSED` 面翻转绕序（swap b/c）并取反法线；平滑法线来自 OCCT（`BRepLib_ToolTriangulatedShape::ComputeNormals`），否则 `node_normals_of` 面积加权。
- **三角→面/拓扑映射**：`build_solid_trimesh`（[`mesh.cpp:224-258`](../../../SimpleCADAPI/src/cpp/src/io/mesh.cpp#L224-L258)）同时遍历 meshed copy 与**原形状**，每个 `FaceTriangleRange{face_index,start,count,source_topo_id}` 记 `source_topo_id = solid.sub(original.Current()).topo_id()`——这是预览拾取能还原面的关键。
- `tessellate_solid`（[`mesh.cpp:306-353`](../../../SimpleCADAPI/src/cpp/src/io/mesh.cpp#L306-L353)）：`quantize(value, tolerance)=nearbyint(value/tolerance)` 焊接顶点、丢退化三角形、任何面三角化为空则抛错。焊接容差 `weld = clamp(linear_deflection*1e-7, 1e-9, 1e-7)`。
- 缓存：`mesh_cache.cpp` 进程级 LRU（≤32 条、≤256 MiB），key 是 `(TopoDS_Shape IsEqual, linear, angular)`，失败记进 `"mesh.error"`。

## 3. 内容摘要/指纹（`reactive/digest.cpp`、`io/hash.cpp`、`io/brep.cpp`）

两套自实现 SHA-256（无 OpenSSL）+ SHA-1（uuid5）/CRC-32：

- **表达式身份**：`expr_id = "<prefix>_" + sha256_hex(expr_signature).substr(0,16)`（`expr.cpp:53-55` 等）。签名只含**内容**——float 用 `float.hex()`、var 的 name/default/comment/tolerance/unit、expr 的 op + 操作数 id——不含 B-Rep。
- **节点 memo key**：`Session::node_key`（[`session.cpp:921-941`](../../../SimpleCADAPI/src/cpp/src/reactive/session.cpp#L921-L941)）= SHA-256(node_id + op + params.dump() + 上游输入 key 递归)，用于录制与 recompute 的「未变/复用」判定。
- **稳定锚 tie-break**：`params_digest`（[`element_ref.cpp:438-449`](../../../SimpleCADAPI/src/cpp/src/reactive/element_ref.cpp#L438-L449)）排除 ref/node_id/selected 键。
- **B-Rep 指纹**：`brep_sha256 = sha256_tagged(canonical_brep_bytes(shape))`（[`brep.cpp:88-90`](../../../SimpleCADAPI/src/cpp/src/io/brep.cpp#L88-L90)）；`canonical_brep_bytes`（`:75-86`）反复 `BinTools::Write→Read` 直到循环、取循环最小元——规范化序列化使同一拓扑指纹相同；写时**不含三角/法线**（`BinTools_FormatVersion_VERSION_4`）。
- **序列化帧完整性**：`crc32(body)`（[`serialize.cpp:170-183`](../../../SimpleCADAPI/src/cpp/src/io/serialize.cpp#L170-L183)）。

## 4. 「抗噪量化」的归属（澄清）

CHANGELOG #87 的「抗噪量化 `_q`」**不在 C++ 这些文件里**，而在 Python 侧 [`artifacts/geometry_interface.py:34-51`](../../../SimpleCADAPI/src/simplecadapi/artifacts/geometry_interface.py#L34-L51)：`_q` 把 `value/tolerance` 先扣到粗二进网格再舍入，使 BREP 往返后坐在量化边界上的值仍落到同一整数。C++ 层的 `canonical_brep_bytes`/`brep_sha256` 是更低层的原语，`_q` 在其上实现。这符合公共 [geometry-processing](../../opportunities/geometry-processing.md) 的「抗噪量化修复」记录。

## 5. 与性能的关系（现状与缺口）

- 建模侧：操作符单个提速在 arm6 模型上没体现，因为时间在 notebook 运行时（digest/cache/pickle）而非建模（[`ARCHITECTURE.md:133-136`](../../../SimpleCADAPI/src/cpp/ARCHITECTURE.md#L133-L136)）。
- 缓存侧：assembly 是「百 MB pickle 压约 10 倍、restore 约 1 秒」；`_CellMemory` 省磁盘 unpickle。网格有 LRU、预览有增量/LOD/BVH（模块 D）。
- **缺口**：几何 / 摘要 / 序列化 / 网格 / 传输之间没有可靠分段测量，无法确认任何新性能瓶颈（与公共 [open-questions](../../progress/open-questions.md) 一致）。稳定引用解析的 O(N²) 扫描已有预算（[`stable-refs-design.md:358-372`](../../../SimpleCADAPI/design-docs/stable-refs-design.md#L358-L372)），但那是设计预算不是实测。
