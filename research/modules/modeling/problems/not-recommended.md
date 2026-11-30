# 不建议立项的方向

第二轮结合第一轮的 C++ 子调查与运行时验证，明确以下方向**不建议**作为组员任务立项（避免为覆盖模块硬造候选）。

## 1. 几何内核（曲线曲面 / 布尔 / 网格）

未发现现行版本可单独立项的内核缺陷。已有的防线与证据（见公共 [geometry-processing](../../../opportunities/geometry-processing.md)）：

- 布尔/圆角：`assert_blend_valid`（[`blend_diagnosis.cpp:513-527`](../../../../SimpleCADAPI/src/cpp/src/ops/features/blend_diagnosis.cpp#L513-L527)）对有效输入拒绝无效输出；cut/intersect 默认 `clean=True` 统一同域面，清理失败保留原结果（[`kernel/booleans.cpp:92-111`](../../../../SimpleCADAPI/src/cpp/src/kernel/booleans.cpp#L92-L111)）。
- B-Rep 指纹：`canonical_brep_bytes` 规范化序列化 + 抗噪量化（`_q`，Python 侧 [`artifacts/geometry_interface.py:34-51`](../../../../SimpleCADAPI/src/simplecadapi/artifacts/geometry_interface.py#L34-L51)）。
- 网格：`meshed_copy` 在副本上三角化、项目管理容差/绕序/法线/面→topo_id 映射（[`mesh.cpp`](../../../../SimpleCADAPI/src/cpp/src/io/mesh.cpp)）。

MV-01 暴露的是**示例前置验证与诊断**缺陷，不是 OCCT 运算错误。

## 2. 稳定引用（ElementRef）

状态机完整（ok / split / merged / lost / anchor_ambiguous），有全套历史测试（[`test_element_ref_history.py`](../../../../SimpleCADAPI/test/test_element_ref_history.py)）与逐操作族的 tracker。未发现普遍误绑。普通视口选区是模块 D 的独立问题（ED-01）。

## 3. 装配约束求解、草图求解器

均自研且可插拔（`scad-native` 草图求解器、装配约束求解），有诊断与测试；未发现可复现的缺陷线索，除非后续测量暴露具体瓶颈。

## 结论

可立项的空间集中在**示例/验证契约层**（MV-01、MV-02）与**运行时缓存/失效**（RT-01、PF-01），不在几何内核本身。
