"""About page documenting protection scope, honest limits, and emergency hotkey."""

from __future__ import annotations

from PySide6.QtWidgets import QLabel, QTextBrowser, QVBoxLayout, QWidget


class AboutPage(QWidget):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("<h2>KeyHunt for Windows</h2>"))

        browser = QTextBrowser()
        browser.setHtml(
            """
            <h3>What KeyHunt Protects Against</h3>
            <ul>
              <li>Unapproved USB HID keyboards (gated via Raw Input discovery and user-mode hook suppression until you click Trust).</li>
              <li>Automated, high-speed, or machine-uniform keystroke bursts (via Speed, Timing CV, and Rate detectors).</li>
              <li>Known signature patterns and SHA-256 blocklisted files on removable USB drives.</li>
            </ul>

            <h3>Honest Limitations</h3>
            <ul>
              <li><b>Timing checks are heuristics.</b> An attacker who randomizes delays sufficiently can evade them.</li>
              <li><b>User-mode suppression is not a driver-level block.</b> A few keystrokes may get through before detection; device allowlisting reduces this but does not remove it. For stronger kernel-level control, administrators can configure <i>Windows Device Installation Restrictions</i> via Group Policy.</li>
              <li><b>File scanning is signature-based.</b> It catches known patterns only, not new or heavily obfuscated malware. It is not a replacement for antivirus.</li>
              <li><b>Windows 10/11 64-bit only.</b> Linux and Wayland are out of scope for this build.</li>
            </ul>

            <h3>Emergency Unlock Hotkey</h3>
            <p>Press <b>Ctrl + Alt + Shift + K</b> at any time to immediately release all keyboard locks and pause protection.</p>
            """
        )
        layout.addWidget(browser)
