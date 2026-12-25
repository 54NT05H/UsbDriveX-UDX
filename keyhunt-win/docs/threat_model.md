# Threat model

KeyHunt is intended for Windows 10/11 workstations where someone wants visibility into keyboard automation and suspicious files on removable media. It is a user-mode utility, not a complete endpoint security product.

## What it tries to address

- **Unapproved keyboard devices:** Raw Input enumeration and the low-level keyboard hook are used to identify and suppress unknown or blocked keyboards.
- **Fast or highly regular key bursts:** speed, timing-variation, and rate heuristics can raise findings and trigger the configured response.
- **Known suspicious file patterns:** a read-only scanner checks SHA-256 values and local byte-pattern rules, and separately flags selected executable/script extensions.

## Limits and risks

- **Device attribution is not dependable yet.** The hook event does not identify its Raw Input device. This build associates it with the most recently received Raw Input handle, which may belong to another keyboard. Per-device blocking needs Windows testing and more reliable event correlation.
- **The hook is user-mode.** Input can arrive before KeyHunt reacts, and hook registration failures are not currently reported as a clear inactive state.
- **Timing is only a heuristic.** Human typing varies, and automated input can vary its timing too. The synthetic evaluation does not show real-world accuracy.
- **File signatures are limited.** Unknown malware and altered files may not match the local rules. KeyHunt does not replace antivirus or safe handling of removable media.
- **Privileges matter.** In limited mode, input blocking is disabled. Windows Device Installation Restrictions can provide stronger device controls, but KeyHunt does not configure Group Policy.
