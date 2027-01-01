# Security Policy

## Privacy and Data Handling

Dryless is intended to run locally. The app processes camera frames in memory and does not upload or store camera images or video.

The default folders for settings and numeric blink history are listed below.

- Windows uses `~/.dryless-redesign/`. It can import data from the older `~/.blink_reminder/` folder on first use.
- macOS uses `~/Library/Application Support/Dryless/`. It saves update preferences in the system preferences store.

## Update checks

Starting with v0.3.0, standard builds can request the latest public release from
`https://api.github.com/repos/yuejianli-z/Dryless/releases/latest`. GitHub receives
the network request, including the source IP address. Dryless sends no camera
frames, history or settings. You can turn off automatic checks in Settings.

Before prompting, Dryless checks the stable version tag, project URL and metadata
for a matching platform package. It opens the release page only when you click.
The check does not download, verify the signature of, or run an installer.

## Reporting Security Issues

If you find a security or privacy issue, please do not disclose it publicly first. Open a private security advisory on GitHub if available, or contact the maintainer through the repository's preferred contact channel.

## Known Distribution Notes

Release executables may be unsigned. Windows SmartScreen or antivirus software may display warnings for unsigned executables, especially for new open-source projects.

The 0.3.0 macOS build has only an ad hoc signature and lacks notarization. Gatekeeper blocked it in testing. A matching file checksum alone does not establish the developer’s identity.
