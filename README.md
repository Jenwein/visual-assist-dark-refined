# Visual Assist Dark Refined

Visual Studio 2026 的 Visual Assist 风格深色主题。基础配色来自 Ivan Dmitryiyev 的 Visual Assist Dark Theme（MIT，许可证见 `base/LICENSE.txt`），主题未定义的颜色取自 VS 自带的 Dark。

## 安装

1. 关闭 Visual Studio，双击 `dist` 里的 `.vsix` 安装。
2. 打开 VS，在“工具 > 主题”里选 **Visual Assist Dark Refined**。

支持 Visual Studio 2026 的 Community、Professional 和 Enterprise，在 Community 18.11 上测试过。

## 改颜色

1. 编辑 `theme.toml`。颜色项的名字见 [微软的颜色项列表](https://learn.microsoft.com/en-us/visualstudio/extensibility/ux-guidelines/theme-color-token-reference)。
2. 把 `version` 调高，例如 `1.0.0` 改为 `1.0.1`，这样可以直接覆盖安装。
3. 生成安装包：

```powershell
uv run build_theme.py
```

## 文件

| 文件 | 用途 |
|---|---|
| `theme.toml` | 主题名、版本和所有颜色调整 |
| `build_theme.py` | 生成安装包 |
| `base/` | 基础主题、图标和许可证 |
| `dist/` | 生成的安装包 |
