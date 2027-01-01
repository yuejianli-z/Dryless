# Contributing to Dryless

Use [the Windows guide](../windows/README.md) or [the macOS guide](../macos/README.md) to build and test the app. Both projects share [these behavior and regression checks](../docs/FEATURE_PARITY.md).

- Keep camera processing on the device and never save frames or video.
- Keep application bundles, build outputs, personal settings and history out of Git.
- Use only the [credited portrait](../docs/readme-assets/README.md) for screenshots. Keep it out of runtime packages.
- Add a regression test for a behavior change. Describe the checks you ran and any hardware tests still needed.
- Update both language guides for changes to features and controls. Put version-specific changes in the release notes.
