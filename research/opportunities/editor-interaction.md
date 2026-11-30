# Web 编辑器与选择表达

## ED-01：普通拾取写入 QL 时不绑定装配实例

- **模块与现有实现**：前端以 `nodeId + entityId` 区分选取和高亮。选面后按定义下的 `entity_id` 查询尺寸、中心、类型，写入几何 QL 并要求 `exactly(1)`；普通 face/edge 等选择的节点和定义 ID 进注释，不成为查询条件。组件选择模式可以单独记录 node ID 字符串；特征选槽另有稳定引用机制，不能混同。[前端拾取](../../SimpleCADAPI/editor-web/src/App.tsx#L587-L608)、[属性查询](../../SimpleCADAPI/src/simplecadapi/editor/server.py#L1317-L1328)、[QL 与实例注释](../../SimpleCADAPI/src/simplecadapi/editor/selection.py#L42-L110)、[注释字段](../../SimpleCADAPI/src/simplecadapi/editor/selection.py#L126-L132)、[已有数据流](../architecture/data-flow.md)。
- **设计背景与局限**：可读的几何查询比一次性的三角形索引更便于 Agent 复用，且零件定义用局部坐标，可在不同放置下复用同一网格和查询。但两个不同放置的同定义实例，其对应面可共享同一 `entity_id` 和局部属性。仅消费 `selected_item` 可执行值的下游不能靠它区分两个实例；能读取注释的 Agent 仍有线索。
- **具体场景与状态**：装配里有左、右两个相同支架，用户点右件孔壁想针对这个安装位置检查或调整。**设计限制，源码确认**：普通选择表达式不绑定实例，不表示射线选错、浏览器错高亮，或项目完全不支持组件选择。未在浏览器复现选择、自动保存到下游的完整流程。
- **最小验证**：同一定义放置两个实例，在面模式分别点对应面，对照前端高亮节点、写回注释、两个 QL 表达式及用它们解析的结果；再对照组件模式和不同定义对象。记录“屏幕正确但可执行选区失去实例”的次数。现有 [场景属性测试](../../SimpleCADAPI/test/test_scene_preview.py#L163-L207) 不是重复实例回写测试。
- **影响、研究价值与边界**：关乎装配测量、约束添加和人–Agent 选区传达；可将对象拾取、局部空间与装配空间串起来。可能触及编辑器选择存储、occurrence 与 QL 的连接，不必先改 OCCT 拾取或网格。跨窗口状态见 [AC-01](agent-context.md)。

**暂不立项**：项目已有[零件级增量传输和缺块重发](../../SimpleCADAPI/test/test_incremental_preview.py#L92-L116)、[屏幕尺度 LOD](../../SimpleCADAPI/editor-web/src/scene/lod.ts#L9-L27)及[保持索引位置的 BVH](../../SimpleCADAPI/editor-web/src/scene/bvh.ts#L1-L6)。没有大型装配的时间分段与失真证据，不把“加 LOD/BVH”或“网格太慢”列作已发现的问题。
