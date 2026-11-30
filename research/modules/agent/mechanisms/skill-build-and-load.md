# 机制：Skill 的目录组织、编译、安装与"加载"

## 要解决什么问题

SimpleCADAPI 有 400+ 个公开 API 页面（`docs/skill/references/docs/api/` 等），若让外部 Agent 一次读全，上下文成本极高（skill-design 记载改造前中位 1,493 行 / p90 2,501 行）。同时不同编码宿主（Claude Code、Codex、OpenCode、ZCode…）的 skill 发现机制、并行读取工具、TODO 工具各不相同。需要：把一套知识**编译**成每个宿主能直接消费的形态，并保证"渐进加载"的结构约束不被后续编辑破坏。

## 目录组织（源树）

`docs/skill/` 是一棵**未编译的源树**，分层如下（契约见 [`skill-design.md`](../../../SimpleCADAPI/docs/skill-design.md#L18-L28)）：

```text
SKILL.md                        路由：模式、路线表 + 首读集合、always-on 规则（≤130 行）
references/workflows/           任务生命周期（每个有 Read now / Read when / Unattended mode）
references/workflows/<name>/    长工作流的角色/阶段页（角色开始时读）
references/domains/             能力（某类任务 SDK 提供什么）
references/discipline/          推理、不变量、规则（core-rules、operating-modes 等）
references/docs/guides/         运行时工作原理
references/docs/api|stdlib|core/  生成的签名页（禁止手改）
```

全树 515 文件，其中 `references/docs/api/`（约 330 个签名页）、`docs/stdlib/`、`docs/core/` 是 `tools/auto_docs_gen.py` 从源码签名生成的，其余为手写。顶层 `references/README.md` 是全部页面的分层索引（由 lint 强制与真实文件一致）。

## 编译：条件编译成 7 个 target

- 配置 [`skillproj.toml`](../../../SimpleCADAPI/skillproj.toml)：`[skill] name="simplecadapi" source="docs/skill"`，`[build] targets = [omp, opencode, zcode, claudecode, codex, dsh, kimicode]`，每个 target 一个输出目录（`skills/simplecadapi-<target>`，git 忽略）。
- 编译器 [`skill/compiler.py`](../../../SimpleCADAPI/src/simplecadapi/skill/compiler.py) 的唯一工作是解析 HTML 注释式指令并做条件裁剪：
  - `<!-- skill:if claudecode,zcode --> ... <!-- skill:endif -->`（正向名 + `!` 否定，无 else 无嵌套）。
  - `Condition.parse`（L70-108）对**未知 target 名、重名、空表达式、未配对/嵌套指令**全部 fail-loud——一个字符拼写错误也不能静默丢内容。
  - `_collect_blocks`（L234-280）fence-aware：代码块内的指令按字面文本对待。
  - `compile_text`（L283-306）裁剪 + 折叠空行；`verify_output`（L351-371）断言产物无残留指令、`SKILL.md` frontmatter 的 `name` 与配置一致。
- 编译是纯文件操作：不发明布局、不移动文件，只为每个 target 裁剪出对应的 `SKILL.md` 和页面。二进制文件原样拷贝。

## 安装：`sca skill install --target <harness>`

- 命令组 [`skill/cli.py`](../../../SimpleCADAPI/src/simplecadapi/skill/cli.py)：`sca skill targets|where|install`。**`--target` 必填**（L28-30），`--force` 覆盖已有同名 skill。
- 打包时 wheel 内不直接带编译产物，而是带源树作为包资源；安装时用 [`skill/runtime.py`](../../../SimpleCADAPI/src/simplecadapi/skill/runtime.py) 的 `bundled_project()` 定位源树（L15-20），`build_skill()`（L37-63）先编译到临时目录、校验 `SKILL.md`、再原子替换目标目录（失败保留旧产物，见 `test_skill_cli.py::test_compilation_failure_preserves_destination`）。
- 安装目的地解析链 [`addon/home.py::resolve_paths`](../../../SimpleCADAPI/src/simplecadapi/addon/home.py#L114-L128)：CLI flag `--skills-dir` > 环境变量 `SCA_SKILLS_DIR` > `~/.sca/config.toml` 的 `skills_dir` > 默认 `~/.agents/skills`。`--force` 拒绝替换非 skill 目录/同名不同 skill/符号链接（`_check_destination` L23-34）。

## "加载"：SDK 不做运行时加载

关键事实：**SimpleCADAPI 不加载、不发现、不执行这个 Skill**。`sca skill install` 只是把编译产物放到宿主的 skill 目录；之后由宿主（Claude Code / Codex / OpenCode …）按它自己的 skill 机制读取。SDK 侧对"渐进加载"的全部保证都发生在**构建期**（lint），而非运行时——见下一节。

## 与 `sca addon` 的区别（避免混淆）

`skills-lock.json` 里锁的是 `marimo-team/marimo-pair` 这个**外部** skill（addon 系统的依赖锁定），与 SDK 自带编译的 `simplecadapi` skill 不是一回事。`sca addon` 安装的是 `.scadpkg` 技能/工具（面向模型交互），`sca skill` 安装的是给编码 Agent 读的知识树，两者只共享路径解析。

## 测试覆盖

- [`test/test_skill_lint.py`](../../../SimpleCADAPI/test/test_skill_lint.py)：每条 lint 规则在"坏树"上必须报错（parametrize 9 种破坏），真实树 `lint==[]`。
- [`test/test_skill_cli.py`](../../../SimpleCADAPI/test/test_skill_cli.py)：编译选中 target、默认/优先级目的地、`--force` 保护、失败保留旧产物、`sca skill where` 不落盘、未知 target 无 traceback。
- [`test/test_auto_docs_gen.py`](../../../SimpleCADAPI/test/test_auto_docs_gen.py)：API/stdlib 页生成、大小写文件名冲突、v2 model API 等。
