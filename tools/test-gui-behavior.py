#!/usr/bin/env python3
"""Behavior tests for the GTK applications. External services and system changes are mocked."""
from __future__ import annotations

import csv
import json
import os
import importlib.machinery
import importlib.util
import itertools
import sys
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, GLib, Gio

_APP_INSTANCE_COUNTER = itertools.count(1)

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
Gtk.init()


class ImmediateThread:
    """Run worker functions inline so CI can assert their results deterministically."""
    def __init__(self, target=None, args=(), kwargs=None, daemon=None):
        self.target = target
        self.args = args
        self.kwargs = kwargs or {}

    def start(self):
        self.target(*self.args, **self.kwargs)

    def join(self, timeout=None):
        return None


class ImmediateGLib:
    SOURCE_REMOVE = GLib.SOURCE_REMOVE
    SOURCE_CONTINUE = GLib.SOURCE_CONTINUE

    @staticmethod
    def idle_add(callback, *args, **kwargs):
        return callback(*args)

    @staticmethod
    def timeout_add(*args, **kwargs):
        return 1

    @staticmethod
    def timeout_add_seconds(*args, **kwargs):
        return 1

    @staticmethod
    def source_remove(*args, **kwargs):
        return True


DIALOGS = []


class DialogStub:
    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs
        self.response_callback = None
        self.destroyed = False
        self.message = kwargs.get("text", "")
        self.detail = ""
        self.secondary = ""
        DIALOGS.append(self)

    def connect(self, signal, callback):
        if signal == "response":
            self.response_callback = callback

    def add_button(self, *args, **kwargs):
        return None

    def set_secondary_text(self, value):
        self.secondary = value

    def set_message(self, value):
        self.message = value

    def set_detail(self, value):
        self.detail = value

    def present(self, *args, **kwargs):
        return None

    def show(self, *args, **kwargs):
        return None

    def destroy(self):
        self.destroyed = True

    def respond(self, response):
        if self.response_callback:
            self.response_callback(self, response)


class GtkProxy:
    MessageDialog = DialogStub
    AlertDialog = DialogStub

    def __getattr__(self, name):
        return getattr(Gtk, name)


class FakeProcess:
    def __init__(self, args=None):
        self.args = args
        self.returncode = None
        self.terminated = False
        self.killed = False

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = 0

    def kill(self):
        self.killed = True
        self.returncode = -9

    def wait(self, timeout=None):
        if self.returncode is None:
            self.returncode = 0
        return self.returncode


def result(returncode=0, stdout="", stderr=""):
    return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)


def subprocess_stub(run=None, popen=None):
    return SimpleNamespace(
        run=run or (lambda *a, **k: result()),
        Popen=popen or (lambda args, **kwargs: FakeProcess(args)),
        TimeoutExpired=subprocess.TimeoutExpired,
        DEVNULL=subprocess.DEVNULL,
        STDOUT=subprocess.STDOUT,
        PIPE=subprocess.PIPE,
    )


class ModuleView:
    """Dictionary-style access to the real module globals used by its functions."""
    def __init__(self, module):
        self.module = module

    def __getitem__(self, key):
        return getattr(self.module, key)

    def __setitem__(self, key, value):
        setattr(self.module, key, value)


def load_tool(name):
    module_name = "darth_test_" + name.replace("-", "_")
    loader = importlib.machinery.SourceFileLoader(module_name, str(TOOLS / name))
    spec = importlib.util.spec_from_loader(module_name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    loader.exec_module(module)
    module.Gtk = GtkProxy()
    module.GLib = ImmediateGLib()
    module.threading = SimpleNamespace(Thread=ImmediateThread)
    return ModuleView(module)


def first_window(app):
    windows = app.get_windows()
    if windows:
        return windows[0]
    raise AssertionError("GTK application did not create a window")


def start_app(namespace, class_name):
    app = namespace[class_name]()
    # Each test gets a distinct D-Bus application ID. Gtk.Application objects
    # remain exported after quit() until finalization, so reusing IDs collides.
    app.set_application_id(f"org.darthlinux.Test{next(_APP_INSTANCE_COUNTER)}")
    app.register(None)
    app.do_activate()
    return app


def widgets(root):
    # Hold Python wrappers while walking the GTK tree. Storing only id(widget)
    # permits wrapper IDs to be reused during iteration and can skip siblings.
    seen = []

    def visit(widget):
        if widget is None or any(widget is existing for existing in seen):
            return
        seen.append(widget)
        yield widget
        if isinstance(widget, Gtk.Window):
            child = widget.get_child()
            if child is not None:
                yield from visit(child)
        if isinstance(widget, Gtk.Notebook):
            for index in range(widget.get_n_pages()):
                yield from visit(widget.get_nth_page(index))
        if hasattr(widget, "get_first_child"):
            child = widget.get_first_child()
            while child is not None:
                current = child
                child = child.get_next_sibling()
                yield from visit(current)

    yield from visit(root)


def buttons(root):
    return [widget for widget in widgets(root) if isinstance(widget, Gtk.Button)]


def find_button(root, label):
    for button in buttons(root):
        if button.get_label() == label:
            return button
    raise AssertionError("Could not find button: " + label)


def set_text_buffer(view, value):
    buf = view.get_buffer()
    buf.set_text(value)
    return buf


class GtkBehaviorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="darth-gui-")
        self.home = Path(self.temp.name) / "home"
        self.home.mkdir()
        self.old_home = os.environ.get("HOME")
        os.environ["HOME"] = str(self.home)
        DIALOGS.clear()

    def tearDown(self):
        if self.old_home is None:
            os.environ.pop("HOME", None)
        else:
            os.environ["HOME"] = self.old_home
        self.temp.cleanup()

    def test_ai_manager_download_model_selection_local_server_and_stop(self):
        ns = load_tool("darth-ai-manager")
        model_dir = Path(self.temp.name) / "models"
        log_dir = Path(self.temp.name) / "logs"
        ns["MODEL_DIR"] = model_dir
        ns["LOG_DIR"] = log_dir
        ns["SERVER_LOG"] = log_dir / "server.log"
        ns["shutil"] = SimpleNamespace(which=lambda name: "/fake/" + name if name in ("hf", "llama-server") else None)
        launches = []
        processes = []

        def fake_popen(args, **kwargs):
            launches.append(list(args))
            proc = FakeProcess(args)
            processes.append(proc)
            return proc

        ns["subprocess"] = subprocess_stub(popen=fake_popen)
        app = start_app(ns, "AIManager")

        app.repo.set_text("not a valid repository")
        app.filename.set_text("../bad.gguf")
        app.download_model()
        self.assertIn("valid Hugging Face", app.status.get_text())
        self.assertEqual(launches, [])

        app.repo.set_text("-owner/repository")
        app.filename.set_text("valid.gguf")
        before = len(launches)
        app.download_model()
        self.assertIn("valid Hugging Face repository ID", app.status.get_text())
        self.assertEqual(len(launches), before)
        app.repo.set_text("bartowski/Qwen2.5-3B-Instruct-GGUF")
        app.filename.set_text("--config.gguf")
        app.download_model()
        self.assertIn("exact GGUF filename only", app.status.get_text())
        self.assertEqual(len(launches), before)
        app.filename.set_text("Qwen2.5-3B-Instruct-Q4_K_M.gguf")
        self.assertNotEqual(
            ns["model_directory_for_repo"]("owner--one/repo"),
            ns["model_directory_for_repo"]("owner/one--repo"),
            "Different Hugging Face repository IDs must never collide on disk.",
        )
        app.download_model()
        self.assertEqual(launches[0][0:3], ["hf", "download", "bartowski/Qwen2.5-3B-Instruct-GGUF"])
        self.assertTrue(app.cancel_button.get_sensitive())
        downloaded_model = (model_dir / "bartowski%2FQwen2.5-3B-Instruct-GGUF" /
                            "Qwen2.5-3B-Instruct-Q4_K_M.gguf")
        downloaded_model.parent.mkdir(parents=True, exist_ok=True)
        downloaded_model.write_bytes(b"GGUF test model header")
        app.download_proc.returncode = 0
        app.poll_download()
        self.assertIn("Download completed and GGUF header verified", app.status.get_text())
        self.assertIn(str(downloaded_model), app.models)

        before = len(launches)
        app.download_model()
        self.assertEqual(len(launches), before, "An existing model must not be overwritten.")
        self.assertIn("already exists", app.status.get_text())

        outside = Path(self.temp.name) / "outside-models"
        outside.mkdir()
        symlinked_target = model_dir / "untrusted%2Frepo"
        symlinked_target.symlink_to(outside, target_is_directory=True)
        app.repo.set_text("untrusted/repo")
        app.filename.set_text("escape.gguf")
        before = len(launches)
        app.download_model()
        self.assertIn("symbolic link", app.status.get_text())
        self.assertEqual(len(launches), before)

        app.repo.set_text("bartowski/Qwen2.5-3B-Instruct-GGUF")
        app.filename.set_text("dangling.gguf")
        dangling_target = model_dir / "bartowski%2FQwen2.5-3B-Instruct-GGUF" / "dangling.gguf"
        dangling_target.symlink_to(outside / "missing.gguf")
        app.download_model()
        self.assertIn("not a valid GGUF", app.status.get_text())
        self.assertFalse((outside / "missing.gguf").exists())

        corrupt_model = model_dir / "corrupt.gguf"
        corrupt_model.write_bytes(b"not a model")
        app.refresh_models()
        self.assertNotIn(str(corrupt_model), app.models)

        app.filename.set_text("cancelled.gguf")
        app.download_model()
        cancelled_proc = app.download_proc
        app.cancel_download()
        self.assertTrue(cancelled_proc.terminated)
        cancelled_proc.returncode = -15
        app.poll_download()
        self.assertIn("Download cancelled", app.status.get_text())
        self.assertIsNone(app.download_target)

        local_repo = model_dir / "bartowski%2FQwen2.5-3B-Instruct-GGUF"
        local_repo.mkdir(parents=True, exist_ok=True)
        local_model = local_repo / "Qwen2.5-3B-Instruct-Q4_K_M.gguf"
        local_model.write_bytes(b"GGUF test model header")
        app.refresh_models()
        self.assertIn(str(local_model), app.models)

        ns["port_is_available"] = lambda: False
        before = len(launches)
        app.run_model()
        self.assertIn("port 8080 is already in use", app.status.get_text())
        self.assertEqual(len(launches), before)
        ns["port_is_available"] = lambda: True
        app.run_model()
        server_args = launches[-1]
        self.assertIn("--host", server_args)
        self.assertEqual(server_args[server_args.index("--host") + 1], "127.0.0.1")
        self.assertEqual(server_args[server_args.index("--model") + 1], str(local_model))
        server = app.server_proc
        app.apply_server_probe(server, True)
        self.assertTrue(app.server_ready)
        self.assertIn("ready", app.server_status.get_text())
        app.open_chat()
        self.assertEqual(launches[-1], ["xdg-open", "http://127.0.0.1:8080"])
        app.stop_server()
        self.assertTrue(server.terminated)
        if getattr(app, "server_log_handle", None):
            app.server_log_handle.close()
        app.quit()

    def test_control_center_launcher_buttons_forward_commands(self):
        ns = load_tool("darth-control-center")
        ns["run"] = lambda args: "vpn:wireguard" if args and args[0] == "nmcli" else "active"
        ns["firewall_rules_status"] = lambda: "Darth ruleset loaded"
        launched = []
        app = start_app(ns, "ControlCenter")
        app.open_app = lambda command: launched.append(list(command))
        win = first_window(app)
        all_buttons = buttons(win)
        self.assertGreaterEqual(len(all_buttons), 19)
        for button in all_buttons:
            button.emit("clicked")
        self.assertGreaterEqual(len(launched), 18)
        flattened = [" ".join(command) for command in launched]
        for expected in ("virt-manager", "nm-connection-editor", "darth-notes",
                         "darth-proxy", "darth-ai-manager", "darth-settings",
                         "darth-watchtower", "darth-driver-manager", "darth-store",
                         "darth-guardian", "darth-sentinel", "darth-recovery",
                         "darth-privacy", "darth-lockdown", "darth-redlab"):
            self.assertTrue(any(expected in command for command in flattened), expected)
        app.quit()

    def test_driver_manager_refresh_runs_all_inventory_checks(self):
        ns = load_tool("darth-driver-manager")
        calls = []
        ns["run"] = lambda args: calls.append(list(args)) or "fixture: " + args[0]
        app = start_app(ns, "App")
        self.assertEqual(len(calls), 6)
        report = next(w for w in widgets(first_window(app)) if isinstance(w, Gtk.TextView))
        initial = report.get_buffer().get_text(report.get_buffer().get_start_iter(), report.get_buffer().get_end_iter(), True)
        for heading in ("PCI DEVICES", "USB DEVICES", "NETWORK", "GRAPHICS", "FIRMWARE ERRORS", "BLOCK DEVICES"):
            self.assertIn(heading, initial)
        find_button(first_window(app), "Refresh hardware inventory").emit("clicked")
        self.assertEqual(len(calls), 12)
        self.assertTrue(all(call for call in calls))
        app.quit()

    def test_notes_utf8_save_open_and_document_state(self):
        ns = load_tool("darth-notes")
        app = start_app(ns, "Notes")
        target = Path(self.temp.name) / "notes-λ.txt"
        app.buffer.set_text("Darth Linux notes\nUnicode: café ✓\n")
        self.assertTrue(app.dirty)
        app.write_file(target)
        self.assertTrue(target.is_file())
        self.assertEqual(target.read_text(encoding="utf-8"), "Darth Linux notes\nUnicode: café ✓\n")
        self.assertFalse(app.dirty)
        self.assertIn(target.name, app.window.get_title())

        app.buffer.set_text("unsaved replacement")
        self.assertTrue(app.dirty)

        class File:
            def get_path(self):
                return str(target)

        class Chooser:
            def get_file(self):
                return File()
            def destroy(self):
                self.destroyed = True

        chooser = Chooser()
        app.open_response(chooser, Gtk.ResponseType.ACCEPT)
        self.assertEqual(app.buffer.get_text(app.buffer.get_start_iter(), app.buffer.get_end_iter(), True),
                         "Darth Linux notes\nUnicode: café ✓\n")
        self.assertFalse(app.dirty)
        self.assertEqual(app.path, target)
        self.assertTrue(chooser.destroyed)
        app.new_file()
        self.assertIsNone(app.path)
        self.assertFalse(app.dirty)
        app.quit()

    def test_proxy_profile_validation_persistence_test_and_firefox_config(self):
        ns = load_tool("darth-proxy")
        config_dir = Path(self.temp.name) / "config"
        config_file = config_dir / "proxy-profiles.json"
        profile_root = Path(self.temp.name) / "mozilla"
        ns["CONFIG_DIR"] = config_dir
        ns["CONFIG_FILE"] = config_file
        ns["PROFILE_ROOT"] = profile_root
        curl_inputs = []
        launches = []

        def fake_run(args, **kwargs):
            curl_inputs.append((list(args), kwargs.get("input", "")))
            return result(0, "203.0.113.7\n")

        def fake_popen(args, **kwargs):
            launches.append(list(args))
            return FakeProcess(args)

        ns["subprocess"] = subprocess_stub(run=fake_run, popen=fake_popen)
        app = start_app(ns, "ProxyApp")
        app.name.set_text("CI Proxy")
        app.kind.set_selected(0)
        app.host.set_text("proxy.example.test")
        app.port.set_text("8000")
        app.username.set_text("customer-session-{session}")
        app.password.set_text("secret")
        app.save_profile()
        self.assertTrue(config_file.is_file())
        self.assertEqual(stat.S_IMODE(config_file.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(config_dir.stat().st_mode), 0o700)
        saved = json.loads(config_file.read_text(encoding="utf-8"))
        self.assertEqual(saved["profiles"][0]["name"], "CI Proxy")

        app.test_proxy()
        self.assertIn("succeeded", app.status.get_text())
        self.assertIn("proxy-user =", curl_inputs[0][1])
        self.assertIn("secret", curl_inputs[0][1])

        app.launch_selected()
        self.assertIn("Firefox does not accept HTTP proxy credentials", app.status.get_text())
        self.assertEqual(launches, [])

        app.kind.set_selected(1)
        app.username.set_text("")
        app.password.set_text("")
        app.launch_selected()
        self.assertEqual(launches[0][0], "firefox")
        profile_dirs = list(profile_root.glob("darth-proxy-*"))
        self.assertEqual(len(profile_dirs), 1)
        user_js = profile_dirs[0] / "user.js"
        self.assertEqual(stat.S_IMODE(user_js.stat().st_mode), 0o600)
        prefs = user_js.read_text(encoding="utf-8")
        self.assertIn("network.proxy.socks_version", prefs)
        self.assertIn("network.proxy.socks_remote_dns", prefs)

        app.port.set_text("70000")
        with self.assertRaises(ValueError):
            app.read_form()
        app.port.set_text("8000")
        app.profile_select.set_selected(1)
        app.delete_profile()
        self.assertEqual(app.data["profiles"], [])
        self.assertEqual(json.loads(config_file.read_text(encoding="utf-8"))["profiles"], [])
        app.quit()

    def test_settings_update_flow_is_previewed_and_commands_are_scoped(self):
        ns = load_tool("darth-settings")
        calls = []
        popens = []

        def fake_run(args, **kwargs):
            args = list(args)
            calls.append(args)
            if args[0] == "checkupdates":
                return result(0, "linux 6.1 -> 6.2\nmesa 24.0 -> 24.1\n")
            if args[0] == "flatpak":
                return result(0, "Flatpak update simulation complete\n")
            return result(0, "simulated transaction complete\n")

        def fake_popen(args, **kwargs):
            popens.append(list(args))
            return FakeProcess(args)

        ns["shutil"] = SimpleNamespace(which=lambda name: "/fake/" + name if name in ("checkupdates", "flatpak", "pkexec") else None)
        ns["subprocess"] = subprocess_stub(run=fake_run, popen=fake_popen)
        launched = []
        ns["launch"] = lambda args: launched.append(list(args)) or True
        app = start_app(ns, "DarthSettings")
        win = first_window(app)

        find_button(win, "Restart audio services").emit("clicked")
        self.assertIn(["systemctl", "--user", "restart", "pipewire", "pipewire-pulse", "wireplumber"], popens)
        find_button(win, "Test speakers").emit("clicked")
        self.assertIn(["speaker-test", "-c", "2", "-t", "wav", "-l", "1"], popens)

        check = find_button(win, "Check for updates")
        install = find_button(win, "Install system updates")
        flatpak = find_button(win, "Update Flatpak apps")
        self.assertFalse(install.get_sensitive())
        check.emit("clicked")
        self.assertTrue(install.get_sensitive())
        self.assertIn("2 system package update(s)", next(w for w in widgets(win) if isinstance(w, Gtk.Label) and "system package update(s)" in w.get_text()).get_text())

        install.emit("clicked")
        self.assertIn(["pkexec", "/usr/bin/pacman", "-Syu", "--noconfirm"], calls)
        log = self.home / ".local/state/darth-linux/system-update.log"
        self.assertTrue(log.is_file())
        self.assertIn("simulated transaction", log.read_text(encoding="utf-8"))

        flatpak.emit("clicked")
        self.assertIn(["flatpak", "update", "--user", "--assumeyes", "--noninteractive"], calls)
        app.do_launch(["fixture-launcher", "--safe-arg"])
        self.assertIn(["fixture-launcher", "--safe-arg"], popens)
        self.assertTrue(len(buttons(win)) >= 20)
        app.quit()

    def test_store_search_filters_official_repos_by_open_source_license_and_previews_dependencies(self):
        ns = load_tool("darth-store")
        calls = []
        remote_output = {"value": "flathub https://dl.flathub.org/repo/\n"}

        def fake_run(args, **kwargs):
            args = list(args)
            calls.append(args)
            if args[:2] == ["pacman", "-Ss"]:
                return result(0, "extra/firefox 130.0-1 [installed]\n    Fast browser\ncore/linux 6.10-1\n    Linux kernel\nchaotic-aur/unsafe 1.0-1\n    Third-party package\n")
            if args[:2] == ["pacman", "-Si"] and args[-1] == "extra/vim":
                return result(0, "Repository : extra\nName : vim\nLicenses : MIT\n")
            if args[:2] == ["pacman", "-Si"] and args[-1] == "custom-proprietary":
                return result(0, "Repository : extra\nName : custom-proprietary\nLicenses : LicenseRef-Proprietary\n")
            if args[:2] == ["pacman", "-Si"] and args[-1] == "openapp":
                return result(0, "Repository : extra\nName : openapp\nLicenses : MIT\n")
            if args[:2] == ["pacman", "-Si"] and args[-1] == "thirdparty-shadow":
                return result(0, "Repository : chaotic-aur\nName : thirdparty-shadow\nLicenses : MIT\n")
            if args[:2] == ["pacman", "-Si"]:
                return result(0, "Repository : extra\nName : firefox\nLicenses : MPL-2.0\n\nRepository : core\nName : linux\nLicenses : GPL-2.0-only\n")
            if args[:2] == ["pacman", "-Sp"]:
                return result(0, "extra/vim 9.1-1\nextra/libfoo 1.2-1\n")
            if args[:2] == ["pacman", "-Q"] and len(args) == 3:
                return result(0, f"{args[2]} 9.1-1\n")
            if args[:2] == ["flatpak", "remotes"]:
                return result(0, remote_output["value"])
            return result(0, "simulated package operation\n")

        ns["subprocess"] = subprocess_stub(run=fake_run)
        ns["shutil_which"] = lambda name: "/fake/" + name
        app = start_app(ns, "Store")

        self.assertTrue(ns["Store"].is_open_source_license("GPL-3.0-or-later AND MIT"))
        self.assertTrue(ns["Store"].is_open_source_license("BSD-3-Clause"))
        self.assertFalse(ns["Store"].is_open_source_license("custom"))
        self.assertFalse(ns["Store"].is_open_source_license("GPL-private-custom"))
        self.assertFalse(ns["Store"].is_open_source_license("BSL-1.0"))
        self.assertFalse(ns["Store"].is_open_source_license("OFL-1.1"))
        app.entry.set_text("browser")
        app.search()
        self.assertIn("2 packages with recognized open-source licenses", app.status.get_text())
        flattened = " ".join(
            w.get_text() for w in widgets(app.results) if isinstance(w, Gtk.Label)
        )
        self.assertIn("firefox", flattened)
        self.assertIn("linux", flattened)
        self.assertIn("MPL-2.0", flattened)
        self.assertIn("Installed", flattened)
        self.assertNotIn("unsafe", flattened)
        self.assertEqual(
            sum(button.get_label() == "Install…" for button in buttons(app.results)), 1,
            "The already-installed Firefox result must not offer a duplicate install action.",
        )

        before = len(calls)
        app.confirm_install("extra/vim", "Vim")
        self.assertEqual(calls[-2], ["pacman", "-Si", "--", "extra/vim"])
        self.assertEqual(calls[-1][:2], ["pacman", "-Sp"])
        self.assertIn("Declared open-source license: MIT", DIALOGS[-1].secondary)
        self.assertIn("extra/libfoo", DIALOGS[-1].secondary)
        DIALOGS[-1].respond(Gtk.ResponseType.NO)
        self.assertFalse(any(call[:3] == ["pkexec", "pacman", "-S"] for call in calls[before:]))

        app.confirm_install("extra/vim", "Vim")
        DIALOGS[-1].respond(Gtk.ResponseType.YES)
        self.assertIn(["pkexec", "pacman", "-S", "--needed", "--noconfirm", "--", "extra/vim"], calls)
        self.assertIn("Verified installed package: vim 9.1-1", app.status.get_text())

        before = len(calls)
        app.confirm_install("custom-proprietary")
        self.assertIn("Installation was blocked", app.status.get_text())
        self.assertFalse(any(call[:2] == ["pacman", "-Sp"] for call in calls[before:]))
        before = len(calls)
        app.confirm_install("chaotic-aur/untrusted")
        self.assertIn("Only official Arch repository packages", app.status.get_text())
        self.assertEqual(len(calls), before)

        before = len(calls)
        app.confirm_install("thirdparty-shadow")
        self.assertIn("official Arch repository", app.status.get_text())
        self.assertFalse(any(call[:2] == ["pacman", "-Sp"] for call in calls[before:]))

        app.confirm_install("openapp")
        self.assertEqual(calls[-2], ["pacman", "-Si", "--", "openapp"])
        self.assertEqual(calls[-1][-1], "extra/openapp",
                         "Unqualified catalog packages must be pinned to their verified official repository.")
        self.assertIn("Official package target: extra/openapp", DIALOGS[-1].secondary)
        DIALOGS[-1].respond(Gtk.ResponseType.NO)

        app.confirm_flatpak("Bad app", "--delete-data")
        self.assertIn("Invalid Flatpak application ID", app.status.get_text())

        app.confirm_flatpak("Firefox", "org.mozilla.firefox")
        DIALOGS[-1].respond(Gtk.ResponseType.YES)
        self.assertIn(["flatpak", "install", "--user", "--noninteractive", "--assumeyes",
                       "flathub", "org.mozilla.firefox"], calls)
        self.assertIn("Installed and verified Firefox", app.status.get_text())
        self.assertFalse(app.busy)

        # A remote with the expected name but a different URL must not be trusted.
        remote_output["value"] = "flathub https://evil.example/repo/\n"
        before = len(calls)
        app.confirm_flatpak("Firefox", "org.mozilla.firefox")
        DIALOGS[-1].respond(Gtk.ResponseType.YES)
        self.assertIn("unexpected URL", app.status.get_text())
        self.assertFalse(any(call[:2] == ["flatpak", "install"] for call in calls[before:]))
        app.quit()

    def test_store_aur_search_is_read_only_and_warns_about_unreviewed_build_scripts(self):
        import io
        import json
        import urllib.parse

        ns = load_tool("darth-store")
        calls = []
        payload = {
            "type": "search",
            "results": [{
                "Name": "sample-aur", "Version": "1.2-1",
                "Description": "Community test package", "Maintainer": "maintainer",
                "NumVotes": 42, "OutOfDate": None,
            }],
        }
        response = io.BytesIO(json.dumps(payload).encode("utf-8"))
        requested = []
        ns["urllib"] = SimpleNamespace(
            parse=urllib.parse,
            request=SimpleNamespace(
                Request=lambda url, headers: requested.append((url, headers)) or url,
                urlopen=lambda request, timeout: response,
            ),
        )
        ns["subprocess"] = subprocess_stub(run=lambda args, **kwargs: calls.append(list(args)) or result())
        app = start_app(ns, "Store")
        app.source_selector.set_selected(1)
        app.entry.set_text("sample aur")
        app.search()

        labels = " ".join(w.get_text() for w in widgets(app.results) if isinstance(w, Gtk.Label))
        self.assertIn("sample-aur", labels)
        self.assertIn("not thoroughly vetted", labels)
        self.assertIn("License and build scripts are not independently verified", labels)
        self.assertIn("42 votes", labels)
        self.assertEqual(requested[0][0], "https://aur.archlinux.org/rpc/v5/search/sample%20aur?by=name-desc")
        self.assertTrue(any(isinstance(w, Gtk.LinkButton) and "sample-aur" in w.get_uri()
                            for w in widgets(app.results)))
        self.assertFalse(any(b.get_label() in ("Install…", "Install from AUR")
                             for b in buttons(app.results)))
        self.assertEqual(calls, [], "AUR search must not run Pacman, makepkg, or downloaded build scripts.")
        app.quit()

    def test_store_installed_listing_launch_check_and_safe_removal(self):
        ns = load_tool("darth-store")
        calls = []

        def fake_run(args, **kwargs):
            args = list(args)
            calls.append(args)
            if args == ["pacman", "-Q"]:
                return result(0, "firefox 130.0-1\nvim 9.1-1\nlinux 6.10-1\n")
            if args[:2] == ["flatpak", "list"]:
                return result(0, "org.mozilla.firefox\tFirefox\t1.0\n")
            if args == ["pacman", "-Ql", "firefox"]:
                return result(0, "firefox /usr/share/applications/firefox.desktop\n")
            if args == ["pacman", "-Ql", "vim"]:
                return result(0, "vim /usr/bin/vim\n")
            return result(0, "simulated operation\n")

        ns["subprocess"] = subprocess_stub(run=fake_run)
        ns["shutil_which"] = lambda name: "/fake/" + name
        fake_desktop = SimpleNamespace(
            launch=lambda files, context: True,
            get_name=lambda: "Firefox",
        )
        ns["Gio"] = SimpleNamespace(
            ApplicationFlags=Gio.ApplicationFlags,
            DesktopAppInfo=SimpleNamespace(new=lambda desktop_id: fake_desktop),
        )
        ns["os"] = SimpleNamespace(path=SimpleNamespace(isfile=lambda path: path.endswith(".desktop")))
        app = start_app(ns, "Store")
        app.installed()
        labels = " ".join(w.get_text() for w in widgets(app.results) if isinstance(w, Gtk.Label))
        self.assertIn("firefox", labels)
        self.assertIn("vim", labels)
        self.assertIn("linux", labels)
        self.assertIn("Firefox", labels)
        self.assertIn("Protected system component", labels)
        self.assertEqual(
            sum(button.get_label() == "Remove…" for button in buttons(app.results)), 3,
            "Core system packages must not expose a removal button.",
        )

        before = len(calls)
        app.confirm_remove("linux")
        self.assertIn("protected system component", app.status.get_text())
        self.assertEqual(len(calls), before)

        launched_paths = []
        app.launch_desktop_file = lambda path: launched_paths.append(path) or (True, "Firefox")
        app.test_launch("firefox")
        self.assertIn("Launch request accepted", app.status.get_text())
        self.assertEqual(launched_paths, ["/usr/share/applications/firefox.desktop"])
        app.test_launch("vim")
        self.assertIn("no launch test was claimed", app.status.get_text())
        app.test_flatpak_launch("org.mozilla.firefox")
        self.assertIn("Launch request accepted for Firefox", app.status.get_text())

        app.confirm_remove("firefox")
        DIALOGS[-1].respond(Gtk.ResponseType.NO)
        self.assertNotIn(["pkexec", "pacman", "-R", "--noconfirm", "--", "firefox"], calls)
        app.confirm_remove("firefox")
        DIALOGS[-1].respond(Gtk.ResponseType.YES)
        self.assertIn(["pkexec", "pacman", "-R", "--noconfirm", "--", "firefox"], calls)

        app.confirm_flatpak_remove("Firefox", "org.mozilla.firefox")
        DIALOGS[-1].respond(Gtk.ResponseType.YES)
        self.assertIn(["flatpak", "uninstall", "--user", "--noninteractive", "--assumeyes",
                       "org.mozilla.firefox"], calls)
        before = len(calls)
        app.confirm_flatpak_remove("Bad app", "--delete-data")
        self.assertIn("Invalid Flatpak application ID", app.status.get_text())
        self.assertEqual(len(calls), before)
        app.quit()

    def test_store_flathub_setup_verifies_flatpak_and_user_remote(self):
        ns = load_tool("darth-store")
        calls = []

        def fake_run(args, **kwargs):
            args = list(args)
            calls.append(args)
            if args[:3] == ["pkexec", "pacman", "-S"]:
                return result(0, "installed flatpak")
            if args == ["pacman", "-Q", "flatpak"]:
                return result(0, "flatpak 1.0-1\n")
            if args[:2] == ["flatpak", "remote-add"]:
                return result(0, "remote added")
            if args[:2] == ["flatpak", "remotes"]:
                return result(0, "flathub https://dl.flathub.org/repo/\n")
            return result()

        ns["subprocess"] = subprocess_stub(run=fake_run)
        ns["shutil_which"] = lambda name: None if name == "flatpak" else "/fake/" + name
        app = start_app(ns, "Store")
        app.enable_flathub()
        install = ["pkexec", "pacman", "-S", "--needed", "--noconfirm", "--", "extra/flatpak"]
        self.assertIn(install, calls)
        self.assertLess(calls.index(["pacman", "-Q", "flatpak"]),
                        next(i for i, call in enumerate(calls) if call[:2] == ["flatpak", "remote-add"]))
        self.assertTrue(any(call == ["flatpak", "remotes", "--user", "--columns=name,url"] for call in calls))
        self.assertIn("enabled and verified", app.status.get_text())
        self.assertFalse(app.busy)
        app.quit()

        ns = load_tool("darth-store")
        calls = []

        def failed_verify(args, **kwargs):
            args = list(args)
            calls.append(args)
            if args[:3] == ["pkexec", "pacman", "-S"]:
                return result(0, "package manager returned success")
            if args == ["pacman", "-Q", "flatpak"]:
                return result(1, "", "package not found")
            return result()

        ns["subprocess"] = subprocess_stub(run=failed_verify)
        ns["shutil_which"] = lambda name: None if name == "flatpak" else "/fake/" + name
        app = start_app(ns, "Store")
        app.enable_flathub()
        self.assertIn("Flatpak is not installed", app.status.get_text())
        self.assertFalse(any(call[:2] == ["flatpak", "remote-add"] for call in calls))
        self.assertFalse(app.busy)
        app.quit()

    def test_watchtower_metrics_theme_and_private_csv_export(self):
        ns = load_tool("darth-watchtower")
        sample = {
            "CPU": "12.5%",
            "Memory": "1024 / 8192 MiB",
            "Disk": "45.0% used (100 GiB free)",
            "Network": "RX 1.0 MiB total · TX 2.0 MiB total",
            "Firewall service": "active",
            "Darth firewall rules": "loaded",
            "ClamAV daemon": "inactive",
            "Kernel": "6.10-test",
        }
        ns["metrics"] = lambda: dict(sample)
        app = start_app(ns, "App")
        self.assertEqual(app.values, sample)
        for key, value in sample.items():
            self.assertEqual(app.labels[key].get_text(), value)
        app.theme.set_selected(1)
        app.style()
        app.export()
        exports = list(self.home.glob("darth-watchtower-*.csv"))
        self.assertEqual(len(exports), 1)
        self.assertEqual(stat.S_IMODE(exports[0].stat().st_mode), 0o600)
        with exports[0].open(newline="", encoding="utf-8") as stream:
            rows = list(csv.reader(stream))
        self.assertEqual(rows[0], ["metric", "value", "captured_local"])
        self.assertIn(["Kernel", "6.10-test", rows[1][2]], rows)
        self.assertTrue(any(d.message == "Report exported" for d in DIALOGS))
        app.quit()


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(GtkBehaviorTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
