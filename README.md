# 手册速查

网页版手册/通告速查：本机 IndexedDB 存文档与中文术语表。

- 答复流程：一次合并意图 → 匹配知识点 → 抽取限制/步骤要点 → 结构化呈现（关键值加粗 + 出处）；下方保留知识点整块原文（含 ASCII 拓扑图）
- 类型次序（相关度接近时）：名词解释 → 限制数据 → 操作程序 → 工作原理；限重/门限类问题优先数值限制块，压低缩略语表
- 术语表：`lexicon.json` 仅由这五本卡片 KP 重建（`replace:true`，`builtFrom:a330-card-kp-only`）；检查更新会整表替换旧词包
- 拆分：PDF 仍可按可读大段切并写入本机
- 在线：https://itssteepturn-lgtm.github.io/manuals/（`manuals-shell-v19`；若仍见旧版，硬刷新或清站点 SW 缓存后再打开）
- 合并意图：词表命中保留、未命中跳过；回归 `node tools/test_intent_regression.mjs`
