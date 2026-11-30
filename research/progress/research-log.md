# 调研日志

## 2026-11-30：第一轮整体调研

- **源码基线**：Git `master`，完整 commit 为 `389d430667679d5fda3188956b023542aa4237f2`（`ci(release): accept a .postN tag`）；开始时 `git status --short --branch` 为 `## master...origin/master`，未报告文件变更。工作区 `E:/CAD` 包含仓库 `SimpleCADAPI/`；知识库初建于仓库内，现位于同级的 `E:/CAD/research/`。上游身份用 `gh repo view PhySpace/SimpleCADAPI` 核对，未拉取或切换分支。
- **官方文档与设计记录**：阅读 README、示例指南、Skill 设计、C++ 层架构、稳定引用和单实体 Part 决策。README 的延迟和对比基准只作为官方报告；`multi-solid-design.md` 已被新决策替代。
- **源码与测试阅读**：从 Python 的公开入口核对到 C++ 绑定、原生操作和 OCCT，再沿 runtime、scene、editor、exporter 的边界整理数据对象。阅读了 [notebook runtime](../../SimpleCADAPI/test/test_notebook_runtime.py)、[ElementRef 历史](../../SimpleCADAPI/test/test_element_ref_history.py)、[preview LOD](../../SimpleCADAPI/test/test_preview_lod.py)、[editor](../../SimpleCADAPI/test/test_editor.py) 等测试作为设计与预期行为的证据，不等同于执行结果。
- **实际运行**：Windows 11、Python `3.13.9`、已有 `E:/CAD/.venv` 中的 `simplecadapi 2.3.0.post1`；安装在 `site-packages`，没有 `direct_url.json`，未验证原生二进制与本地 commit 逐字节一致。使用仓库原样法兰盘 notebook 副本，在新的临时目录经 `sca run`、`sca export` 验证。未安装依赖、未构建源码、未写入原示例目录。命令见[法兰盘案例](../cases/modeling-workflow.md)。

| 实际命令/观察 | 结论 |
| --- | --- |
| 默认八孔 `sca run … --out default.scadpkg` | 成功，`flange-plate` / `single_solid`，14 `ran`，最终 17 面，报告体积 97055.323 mm³。 |
| 仅 `--set BOLT_COUNT=6` | 退出码 2；运行时报告同一 cell 还定义 `BOLT_D` 和 `BOLT_PCD`。与 [`_check_overrides`](../../SimpleCADAPI/src/simplecadapi/runtime/runner.py#L446-L473) 一致。 |
| `--set BOLT_COUNT=6 --set BOLT_D=11.0 --set BOLT_PCD=84.5` | 成功，6 `ran` / 7 `cached` / 1 `skipped`；最终 15 面、体积 98955.987 mm³，产品 `content_hash` 从 `2dbb5d50…` 变为 `91f2ab3c…`。 |
| 重复上一组覆盖 | 1 `ran` / 12 `cached` / 1 `skipped`，产品 `content_hash` 保持 `91f2ab3c…`。重复参数不是“所有 cell 完全不运行”。 |
| `sca export six.scadpkg --output-dir .` | STEP、STL、OBJ 均非空；STEP 报告 `AP242DIS`，文件头含 `AP242`。STL 与 OBJ 报告 `opencascade-brep-tessellation`、各 6528 个三角形。 |
| `sca skill install --help` | 已安装 CLI 确认需要 `--target TARGET`；未执行安装。 |

以上计数是此次 smoke test 的可观察结果，不是耗时基准。浏览器编辑/拾取、全量测试、外部 CAD 往返、大模型生成效果和复杂装配均未实测，详见[开放问题](open-questions.md)。文档检查覆盖索引、相对链接和源码行号；未运行 Mermaid 渲染器。

## 第三阶段横向探索

- **范围与基线**：按 [research02.md](../../research02.md) 审阅 Agent 协作、Skill、建模与验证、runtime、跨平台表示、几何处理、Web 编辑器七个方面。源码仍为 `master` / `389d430667679d5fda3188956b023542aa4237f2`，未拉取或修改源仓库；新增内容位于仓库外 `E:/CAD/research/opportunities/`。
- **上游对照**：用 GitHub CLI 查询全部状态的公开 Issue，并阅读 [#87](https://github.com/PhySpace/SimpleCADAPI/issues/87)、[#88](https://github.com/PhySpace/SimpleCADAPI/issues/88)、[#89](https://github.com/PhySpace/SimpleCADAPI/issues/89) 的问题描述，均已关闭。分别对应指纹量化、布尔后圆角、只读运行/导出；以[当前变更记录](../../SimpleCADAPI/CHANGELOG.md#L42-L59)区分历史复现与本版行为。未下载或执行 Issue 附件。CADIR 论文未能通过直连读取，仅引用 README 对其出处的说明。
- **环境**：Windows，`E:/CAD/.venv/Scripts/python.exe -I`，Python `3.13.9`、SimpleCADAPI `2.3.0.post1`、marimo `0.25.0`。SDK 仍是已安装版，与 `pyproject.toml` 版本号相同，不代表原生二进制由当前 checkout 本地构建。探针均用临时工作目录，未修改源示例。

| 小验证 | 可复现口径 | 结果及边界 |
| --- | --- | --- |
| 输入缓存失效 | 同一进程运行临时 marimo notebook：PEP 723 声明 `inputs = ["width.txt"]`，一 cell 用 `Path(__file__).with_name("width.txt").read_text()` 读宽，下一 cell 建 `width × 2 × 3` 的 `Part`。先写 `b"10"`、设 mtime 为当前时刻减 5 秒并运行；换 `b"20"`、用 `os.utime(..., ns=(old, old))` 恢复旧 mtime；依次跑默认、`cache=False`、改变 mtime 后默认。 | 先确认文件大小和 mtime 实测相等；四次宽为 `10 / 10 / 20 / 20`，体积 `60 / 60 / 120 / 120`。只有同戳热缓存的几何过期；未测普通文件更新以外的更多平台。 |
| 相邻孔边界 | `run_notebook` 跑原样法兰 notebook，`cache=False`，对照默认 8 与 `BOLT_COUNT=24/25`；后两例一起传 `BOLT_D=11.0, BOLT_PCD=84.5`。用原生 `BRepCheck_Analyzer`、圆柱面面积 `π×11×10` ±1%（与示例验收一致）核对返回实体。 | 8/24 孔有效且相应完整孔壁数量正确；25 孔下游 `Pieces.get_volume` 报错，没有交付实体。非加工验证。 |
| 阵列录制与脚本生成 | 同源默认法兰，读取 `validated_part_feature_graph(run.definition)` 的 `graph.nodes` 与 `expression_graph.nodes`；将定义 `scad.capture` 成 `.scadpkg`，分别调用三套 `translate_product_package_to_…_script`，仅 `compile(..., 'exec')`。 | 记录图有 7 个旋转、1 个平移、无孔数表达式；FreeCAD、SolidWorks、Fusion 360 脚本均生成且通过语法检查，没有执行目标程序或验证其几何、原生树及改参。 |

未做全量测试、原生源码重编译、复杂模型性能归因、双编辑器或浏览器复现、Agent 多会话对照、真实 CAD 往返。候选分级见[索引](../opportunities/README.md)；本阶段不选题、不设计实现。
