# 参与 Dryless 开发 · Contributing to Dryless

## 简体中文

请按 [Windows 构建指南](../windows/README.md) 或 [macOS 构建指南](../macos/README.md) 编译和测试。两个平台共用一份[功能说明与回归检查清单](../docs/FEATURE_PARITY.md)。

提交改动前，请确认以下事项。

- 摄像头画面只在本机内存中处理，不保存或上传图像、视频。
- 应用包、构建产物、个人设置和历史记录都留在本机。
- 截图需要人像时，只使用[已注明来源的示例照片](../docs/readme-assets/README.md)。请勿将照片打入应用包。
- 改变功能行为时，补上对应的回归测试。请在提交说明中列出已完成的检查和仍需真机验证的项目。
- 功能或操作方式有变化时，同步更新[中文指南](../README.md)和[英文指南](../README.en.md)。具体版本的改动写入发布说明。

## English

Build and test the app with the [Windows guide](../windows/README.md) or [macOS guide](../macos/README.md). Both platforms share the same [behavior and regression checks](../docs/FEATURE_PARITY.md).

Before submitting a change, check the following.

- Process camera frames in memory on the device. Never save or upload images or video.
- Keep app bundles, build outputs, personal settings and history out of Git.
- If a screenshot needs a portrait, use only the [credited sample](../docs/readme-assets/README.md). Keep it out of app packages.
- Add a regression test when behavior changes. Describe the checks you ran and any hardware tests still needed.
- Update the [Chinese guide](../README.md) and [English guide](../README.en.md) when features or controls change. Put version-specific changes in the release notes.
