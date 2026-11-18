# 参赛包完整性核验

这组工具可以在压缩前检查未压缩文件夹，也可以在你自行压缩后检查 ZIP。核验过程只读取目标目录或文件，不会改写它们。

## 压缩前核验文件夹

从参赛包根目录运行：

```powershell
python 提交包工具/verify_contest_folder.py .
```

它会逐项比对 SHA-256 清单、检查缺少和多出的文件，并拒绝密钥、数据库、缓存、日志、ZIP 嵌套文件及路径异常。

## 自行压缩后核验 ZIP

```powershell
python 提交包工具/verify_contest_package.py .\你的参赛包.zip
```

完整回归工具只在新建的隔离解压目录中运行；它不会覆盖已有目录。

## 运行核验工具自身的单元测试

需要 Python 与 pytest：

```powershell
python -m pytest 提交包工具/test_verify_contest_folder.py 提交包工具/test_verify_contest_package.py -q
```
