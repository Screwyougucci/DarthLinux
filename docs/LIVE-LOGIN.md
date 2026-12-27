# Darth Linux live-session login

Darth Linux uses a dedicated unprivileged `darth` account in the live ISO. The live account is created at boot by a systemd oneshot that is guarded by `/run/archiso`; it is not created by the installed-system setup helper.

The live desktop is configured to sign in automatically as `darth`. A first-time user should not have to guess `root`, enter a root password, or create an account manually.

The live account has passwordless sudo only inside the disposable live environment so graphical system tools can request administrative actions without a password prompt. Do not copy this sudoers rule to an installed system. Changes made in the live session are temporary unless saved to another drive.

Release checks must confirm:
- the setup service runs before LightDM;
- the account is not root and belongs to the expected desktop hardware groups;
- the sudoers file passes `visudo -c`;
- autologin is configured for `darth`, not root;
- installed-system tooling does not install the live-only setup service or sudoers file.
