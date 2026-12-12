# NetLab v3.20.2 发布说明

发布日期：2026-12-06

本版本完成 A01–A18 架构收敛的主要工作（A04 后台线程多应用隔离、A05 执行路径迁移仍待补齐）：Equation IR 进入编译链并支持显式执行、HTTP 应用工厂、插件安全边界与插件中心、工程 v8 / RuntimeSnapshot v1 持久化、科学数值验证、前端 E2E 与 Windows 桌面发行。

## 亮点

- **架构收敛**：`Model → ModelCompiler → CompiledModel(+equation_program) → Runtime → Engine/Backend` 成为统一执行链；Equation IR 已进入编译链并可由 Runtime 显式执行，生产交互 Scene 仍走 Engine（Equation 后端尚缺 AC 扫描/工作点），不支持模型保留 Engine 回退，FEM 保持冻结。
- **HTTP 工厂化**：`create_app()` 每次创建独立 `AppContainer`；project/analysis/blocks 路由通过请求作用域绑定解析当前应用容器，请求内多应用已隔离；无请求上下文的后台线程仍回退默认容器。
- **插件治理**：插件授权摘要绑定 manifest 与目录代码/资源内容（`plugin-content-1`），未验证插件默认拒绝；manifest 权限闸门 + 运行时审计守卫可拦截未授权的文件、网络、子进程与 ctypes 调用；插件中心新增安全页与 API 兼容信息。旧 `manifest-1` 授权在 manifest 摘要匹配时会一次性迁移为内容摘要授权，升级后无需重新授权；代码被改动后授权仍会失效。插件仍是受信任进程内模型，不提供 OS 级强制隔离。
- **持久化可靠性**：工程格式 v8 迁移链完整；RuntimeSnapshot 具备版本、SHA-256 校验和、模型指纹校验、原子保存与损坏拒绝。
- **科学验证**：新增独立解析解/NumPy MNA 参考与 Equation vs Engine 对拍；RC/RLC/运放等 19 项验证通过。
- **Windows 桌面版**：提供 PyInstaller 免安装目录与 Inno Setup 安装器，支持开始菜单、桌面快捷方式与静默安装/卸载；桌面桥支持用户在原生对话框选择任意盘符工程，并记住最近路径。

## 下载与校验

- Windows x64 安装器：`NetLab-Setup-3.20.2-win-x64.exe`（约 50 MiB）
- Windows x64 免安装包：`NetLab-3.20.2-win-x64-portable.zip`（约 73 MiB）
- Python 包：`netlab-3.20.2-py3-none-any.whl` / `netlab-3.20.2.tar.gz`
- 所有附件的校验值见 `SHA256SUMS-windows.txt` 与 `SHA256SUMS`。

## 安装

1. 下载并运行 `NetLab-Setup-3.20.2-win-x64.exe`。
2. 安装器当前未做代码签名，Windows SmartScreen 可能提示；请用同 Release 的 `SHA256SUMS-windows.txt` 核对安装包后选择“仍要运行”。
3. 首次启动若系统缺少 WebView2，请按提示安装 Microsoft Edge WebView2 Runtime。
4. 卸载不会删除用户工程、设置或插件数据。

## 已知限制

- 安装器未签名，正式分发前建议使用代码签名证书。
- 未在无 WebView2 的干净 Windows 虚拟机做升级/卸载回归；本机静默安装与卸载 smoke 已通过。
- Windows 安装器约 50 MiB，免安装压缩包约 73 MiB；解压后体积取决于科学计算依赖。
