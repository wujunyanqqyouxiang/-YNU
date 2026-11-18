# 提交包校验工具

`verify_contest_package.py` 使用 Python 标准库检查 ZIP 路径安全、SHA-256 清单、文件哈希与隔离解压；配合 `--full` 会生成虚构测试数据库、运行完整 pytest 并核对 rev49 的 17 份来源指纹。

从提交包根目录运行：

```powershell
python 提交包工具/verify_contest_package.py ../AI智能体测试挑战赛-云小助与AgentGuard-20261113-rev49.zip `
  --stage-dir . `
  --extract-to D:/AgentGuard-rev49-verify `
  --full `
  --json D:/CodexBuildAgentGuard-20261113/rev49-final-verification.json
```

目标解压目录与 JSON 输出文件必须事先不存在；校验器拒绝覆盖。完整测试会在解压副本中创建 `项目/yxy-agent/data/campus.db`，不要把生成数据库复制回提交包。

`test_verify_contest_package.py` 覆盖路径穿越、重复路径、禁止文件、合成缓存例外及当前 rev49 批次来源文件选择。
