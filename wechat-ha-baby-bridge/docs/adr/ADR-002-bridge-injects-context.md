# ADR-002: 由 Bridge 注入 Baby Buddy 上下文

状态：已接受（Phase 0）

## 决策

第一版由 Bridge 按请求构造最小、脱敏的 Baby Buddy 上下文并传给 `agent-runner`；Agent 不自主访问 Baby Buddy API。

## 原因

这保持最小权限：Agent 不持有 Baby Buddy token 或写权限，也不会自行扩大查询范围。Bridge 可以执行用户授权、字段白名单、超时、错误映射、审计关联和上下文最小化。

## 后果

复杂问答的上下文范围受 Bridge 能力限制；未来若扩展，也应通过新增受限 Bridge API，而不是将上游凭据交给 Agent。
