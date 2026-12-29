#!/usr/bin/env python3
"""Tests of the file chooser portal backend (system_files/usr/libexec/quarkos/portal-filechooser).

GTK is not installed where the tests run, so `gi` is replaced by a small fake that records what the
program asks of it. That checks the program's own decisions (what a request turns into, what the
answer holds), not how GTK draws."""
import contextlib
import importlib.machinery
import io
import importlib.util
import os
import sys
import tempfile
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
PROGRAM = os.path.join(HERE, "..", "system_files", "usr", "libexec", "quarkos", "portal-filechooser")


class Widget:
    def __init__(self, **kw):
        self.kw, self.calls, self.kids, self.active, self.active_id = kw, [], [], False, None

    def __getattr__(self, name):
        def record(*a, **k):
            self.calls.append((name, a, k))
        return record

    def get_style_context(self):
        return Widget()

    def set_active(self, value):
        self.active = value

    def get_active(self):
        return self.active

    def set_active_id(self, value):
        self.active_id = value

    def get_active_id(self):
        return self.active_id

    def append(self, item_id, label):
        self.calls.append(("append", (item_id, label), {}))

    def pack_start(self, child, *a):
        self.kids.append(child)

    def get_children(self):
        return self.kids

    def called(self, name):
        return [c[1] for c in self.calls if c[0] == name]


class Container(Widget):
    pass


class Box(Container):
    pass


class Dlg(Container):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.buttons, self.filters, self.current_filter = [], [], None
        self.handlers, self.uris, self.uri, self.filename = {}, ["file:///a"], "file:///a", "/dest"
        self.filenames, self.content = ["/a"], Box()

    def add_button(self, label, response):
        self.buttons.append((label, response))
        return Widget()

    def add_filter(self, flt):
        self.filters.append(flt)

    def set_filter(self, flt):
        self.current_filter = flt

    def get_filter(self):
        return self.current_filter

    def connect(self, signal, callback):
        self.handlers[signal] = callback

    def get_uris(self):
        return self.uris

    def get_uri(self):
        return self.uri

    def get_filename(self):
        return self.filename

    def get_filenames(self):
        return self.filenames

    def get_content_area(self):
        return self.content

    def destroy(self):
        self.calls.append(("destroy", (), {}))


class PlacesSidebar(Widget):
    pass


class FileChooserWidget(Container):
    def emit(self, *a):
        self.calls.append(("emit", a, {}))


class Variant:
    def __init__(self, kind, value):
        self.kind, self.value = kind, value


class Flt(Widget):
    def set_name(self, name):
        self.name = name

    def add_pattern(self, p):
        self.calls.append(("pattern", p, {}))

    def add_mime_type(self, p):
        self.calls.append(("mime", p, {}))


def fake_gi():
    gtk = types.SimpleNamespace(
        Container=Container, Box=Box, FileChooserDialog=Dlg, FileFilter=Flt, Label=Widget, ComboBoxText=Widget,
        CheckButton=lambda label="": Widget(label=label),
        FileChooserAction=types.SimpleNamespace(OPEN="open", SAVE="save", SELECT_FOLDER="folder"),
        ResponseType=types.SimpleNamespace(ACCEPT=-3, CANCEL=-6),
        Orientation=types.SimpleNamespace(HORIZONTAL=0), init=lambda a: None)
    glib = types.SimpleNamespace(Variant=Variant, idle_add=lambda f: None, source_remove=lambda s: None,
                                 timeout_add_seconds=lambda s, f: "timer", set_prgname=lambda n: None,
                                 MainLoop=lambda: types.SimpleNamespace(quit=lambda: None, run=lambda: None), Error=OSError)
    gio = types.SimpleNamespace(File=types.SimpleNamespace(new_for_path=lambda p: types.SimpleNamespace(get_uri=lambda: "file://" + p)))
    gdk = types.SimpleNamespace(KEY_Escape=65307)
    repo = types.ModuleType("gi.repository")
    repo.Gtk, repo.GLib, repo.Gio, repo.Gdk = gtk, glib, gio, gdk
    gi = types.ModuleType("gi")
    gi.require_version = lambda *a: None
    gi.repository = repo
    return {"gi": gi, "gi.repository": repo}


def load():
    saved = {k: sys.modules.get(k) for k in ("gi", "gi.repository")}
    sys.modules.update(fake_gi())
    try:
        loader = importlib.machinery.SourceFileLoader("portal_filechooser", PROGRAM)
        spec = importlib.util.spec_from_loader("portal_filechooser", loader)
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        return mod
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v


pf = load()


class Invocation:
    def __init__(self):
        self.answers = []

    def return_value(self, v):
        self.answers.append(v)


class Svc:
    def __init__(self):
        self.closed = []

    def dialog_closed(self, d):
        self.closed.append(d)


def make(kind="open", title="", **options):
    inv, svc = Invocation(), Svc()
    d = pf.Dialog(svc, inv, "/handle/1", kind, title, options)
    return d, inv, svc


class Paths(unittest.TestCase):
    def test_a_nul_terminated_array_is_a_path(self):
        self.assertEqual(pf.path_from_bytes(b"/home/a/f\0"), "/home/a/f")
        self.assertEqual(pf.path_from_bytes(bytearray(b"/x\0\0")), "/x")

    def test_a_name_that_is_not_utf8_survives(self):
        got = pf.path_from_bytes(b"/home/\xff\xfe\0")
        self.assertEqual(os.fsencode(got), b"/home/\xff\xfe")

    def test_a_string_is_left_alone(self):
        self.assertEqual(pf.path_from_bytes("/x"), "/x")


class Building(unittest.TestCase):
    def test_open_save_and_savefiles_pick_the_action_and_the_labels(self):
        d, _, _ = make("open")
        self.assertEqual((d.dialog.kw["action"], d.dialog.kw["title"]), ("open", "Open File"))
        self.assertEqual(d.dialog.buttons, [("Cancel", -6), ("Select", -3)])
        d, _, _ = make("save")
        self.assertEqual((d.dialog.kw["action"], d.dialog.kw["title"]), ("save", "Save File"))
        self.assertEqual(d.dialog.buttons[1], ("Save", -3))
        d, _, _ = make("savefiles")
        self.assertEqual((d.dialog.kw["action"], d.dialog.kw["title"]), ("folder", "Save Files"))

    def test_a_folder_request_selects_a_folder_and_the_title_is_the_apps(self):
        d, _, _ = make("open", "Pick one", directory=True)
        self.assertEqual((d.dialog.kw["action"], d.dialog.kw["title"]), ("folder", "Pick one"))

    def test_the_accept_label_loses_its_mnemonic_underscore(self):
        d, _, _ = make("open", accept_label="_Upload")
        self.assertEqual(d.dialog.buttons[1][0], "Upload")

    def test_several_files_only_when_asked_and_only_for_open(self):
        self.assertEqual(make("open", multiple=True)[0].dialog.called("set_select_multiple"), [(True,)])
        self.assertEqual(make("open")[0].dialog.called("set_select_multiple"), [(False,)])
        self.assertEqual(make("save", multiple=True)[0].dialog.called("set_select_multiple"), [])

    def test_modal_unless_the_app_says_otherwise(self):
        self.assertEqual(make("open")[0].dialog.called("set_modal"), [(True,)])
        self.assertEqual(make("open", modal=False)[0].dialog.called("set_modal"), [(False,)])

    def test_filters_use_patterns_and_mime_types_and_the_current_one_is_set(self):
        spec = ("Text", [(0, "*.txt"), (1, "text/plain")])
        d, _, _ = make("open", filters=[spec, ("All", [(0, "*")])], current_filter=spec)
        self.assertEqual(len(d.dialog.filters), 2)
        first = d.dialog.filters[0]
        self.assertEqual([c[:2] for c in first.calls if c[0] in ("pattern", "mime")], [("pattern", "*.txt"), ("mime", "text/plain")])
        self.assertIs(d.dialog.current_filter, first)

    def test_a_current_filter_that_is_not_in_the_list_is_added(self):
        d, _, _ = make("open", filters=[("All", [(0, "*")])], current_filter=("Img", [(0, "*.png")]))
        self.assertEqual(len(d.dialog.filters), 2)
        self.assertEqual(d.dialog.filters[1].name, "Img")

    def test_the_dialog_is_shown_and_simplified_when_idle(self):
        d, _, _ = make("open")
        self.assertEqual(d.dialog.called("show_all"), [()])
        self.assertEqual(set(d.dialog.handlers), {"response", "key-press-event", "delete-event"})


class Location(unittest.TestCase):
    def test_an_existing_file_is_selected(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = os.path.join(tmp, "a.txt")
            open(f, "w").close()
            d, _, _ = make("open", current_file=f.encode() + b"\0")
            self.assertEqual(d.dialog.called("set_filename"), [(f,)])
            self.assertEqual(d.dialog.called("set_current_folder"), [])

    def test_a_file_that_is_not_there_gives_its_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            d, _, _ = make("save", current_file=os.path.join(tmp, "new.txt").encode() + b"\0", current_name="new.txt")
            self.assertEqual(d.dialog.called("set_current_folder"), [(tmp,)])
            self.assertEqual(d.dialog.called("set_current_name"), [("new.txt",)])

    def test_a_folder_that_is_not_there_gives_the_inbox(self):
        with fake_home() as home:
            d, _, _ = make("open", current_folder=b"/no/such/folder\0")
            self.assertEqual(d.dialog.called("set_current_folder"), [(os.path.join(home, "inbox"),)])

    def test_a_name_is_suggested_for_save_only(self):
        self.assertEqual(make("save", current_name="a.txt")[0].dialog.called("set_current_name"), [("a.txt",)])
        self.assertEqual(make("open", current_name="a.txt")[0].dialog.called("set_current_name"), [])


class Choices(unittest.TestCase):
    def test_a_choice_with_items_is_a_combo_and_one_without_is_a_check(self):
        d, _, _ = make("open", choices=[("enc", "Encoding", [("u8", "UTF-8"), ("l1", "Latin-1")], "l1"),
                                        ("zip", "Unpack", [], "true")])
        kinds = [(cid, has) for cid, _, has in d.choice_widgets]
        self.assertEqual(kinds, [("enc", True), ("zip", False)])
        self.assertEqual(d.choice_widgets[0][1].active_id, "l1")
        self.assertTrue(d.choice_widgets[1][1].active)
        self.assertEqual(d.dialog.called("set_extra_widget") != [], True)

    def test_the_first_item_is_the_default_of_a_combo(self):
        d, _, _ = make("open", choices=[("enc", "Encoding", [("u8", "UTF-8")], "")])
        self.assertEqual(d.choice_widgets[0][1].active_id, "u8")

    def test_the_read_only_switch_is_for_open_only(self):
        self.assertIsNotNone(make("open", writable=True)[0].read_only_check)
        self.assertIsNone(make("save", writable=True)[0].read_only_check)
        self.assertIsNone(make("open")[0].read_only_check)

    def test_no_choices_and_no_switch_add_no_extra_widget(self):
        self.assertEqual(make("open")[0].dialog.called("set_extra_widget"), [])


class Answers(unittest.TestCase):
    def answer(self, inv):
        self.assertEqual(len(inv.answers), 1)
        v = inv.answers[0]
        self.assertEqual(v.kind, "(ua{sv})")
        return v.value

    def test_cancel_answers_1_with_nothing(self):
        d, inv, svc = make("open")
        d.on_response(d.dialog, -6)
        self.assertEqual(self.answer(inv), (1, {}))
        self.assertEqual(svc.closed, [d])
        self.assertEqual(d.dialog.called("destroy"), [()])

    def test_open_answers_the_uris(self):
        d, inv, _ = make("open")
        d.dialog.uris = ["file:///a", "", "file:///b"]
        d.on_response(d.dialog, -3)
        code, results = self.answer(inv)
        self.assertEqual(code, 0)
        self.assertEqual(results["uris"].value, ["file:///a", "file:///b"])

    def test_save_answers_the_one_uri(self):
        d, inv, _ = make("save")
        d.dialog.uri = "file:///home/x/new.txt"
        d.on_response(d.dialog, -3)
        self.assertEqual(self.answer(inv)[1]["uris"].value, ["file:///home/x/new.txt"])

    def test_savefiles_joins_the_folder_and_the_names(self):
        d, inv, _ = make("savefiles", files=[b"a.txt\0", b"b.txt\0"])
        d.dialog.filename = "/dest"
        d.on_response(d.dialog, -3)
        self.assertEqual(self.answer(inv)[1]["uris"].value, ["file:///dest/a.txt", "file:///dest/b.txt"])

    def test_choices_the_filter_and_the_switch_are_answered(self):
        spec = ("Text", [(0, "*.txt")])
        d, inv, _ = make("open", filters=[spec], current_filter=spec, writable=True,
                         choices=[("enc", "Encoding", [("u8", "UTF-8")], "u8"), ("zip", "Unpack", [], "false")])
        d.choice_widgets[1][1].active = True
        d.read_only_check.active = True
        d.on_response(d.dialog, -3)
        results = self.answer(inv)[1]
        self.assertEqual(results["choices"].value, [("enc", "u8"), ("zip", "true")])
        self.assertEqual(results["current_filter"].value, ("Text", [(0, "*.txt")]))
        self.assertIs(results["writable"].value, False)

    def test_not_read_only_means_writable(self):
        d, inv, _ = make("open", writable=True)
        d.on_response(d.dialog, -3)
        self.assertIs(self.answer(inv)[1]["writable"].value, True)

    def test_a_request_is_answered_once(self):
        d, inv, svc = make("open")
        d.finish(1, {})
        d.finish(0, {"x": 1})
        d.close()
        self.assertEqual(len(inv.answers), 1)
        self.assertEqual(len(svc.closed), 1)

    def test_escape_cancels_even_in_the_location_field_and_other_keys_do_not(self):
        d, inv, _ = make("open")
        self.assertTrue(d.on_key(d.dialog, types.SimpleNamespace(keyval=65307)))
        self.assertEqual(self.answer(inv), (1, {}))
        d2, inv2, _ = make("open")
        self.assertFalse(d2.on_key(d2.dialog, types.SimpleNamespace(keyval=97)))
        self.assertEqual(inv2.answers, [])

    def test_closing_the_window_cancels(self):
        d, inv, _ = make("open")
        self.assertTrue(d.dialog.handlers["delete-event"](d.dialog, None))
        self.assertEqual(self.answer(inv), (1, {}))

    def test_the_portal_cancelling_a_request_answers_2(self):
        d, inv, _ = make("open")
        d.close()
        self.assertEqual(self.answer(inv), (2, {}))


@contextlib.contextmanager
def fake_home():
    """A home folder with inbox/, data/secret and a link in the inbox that leads to data."""
    saved = os.environ.get("HOME")
    with tempfile.TemporaryDirectory() as tmp:
        home = os.path.join(os.path.realpath(tmp), "me")
        os.makedirs(os.path.join(home, "inbox", "sub"))
        os.makedirs(os.path.join(home, "data"))
        open(os.path.join(home, "data", "secret"), "w").close()
        os.symlink(os.path.join(home, "data"), os.path.join(home, "inbox", "link"))
        os.environ["HOME"] = home
        try:
            yield home
        finally:
            if saved is None:
                del os.environ["HOME"]
            else:
                os.environ["HOME"] = saved


class InboxOnly(unittest.TestCase):
    def test_only_the_inbox_part_of_the_home_folder_is_allowed(self):
        with fake_home() as home:
            for inside in ("inbox", "inbox/a.txt", "inbox/sub/a.txt"):
                self.assertFalse(pf.outside_inbox(os.path.join(home, inside)), inside)
            for outside in ("", "data", "data/secret", "inbox-old/a", ".ssh/id", "inbox/../data/secret", "inbox/link/secret"):
                self.assertTrue(pf.outside_inbox(os.path.join(home, outside)), outside)
            for elsewhere in ("/usr/share/a.png", "/tmp/a", "/run/media/me/stick/a"):
                self.assertFalse(pf.outside_inbox(elsewhere), elsewhere)

    def test_a_pick_from_data_is_refused_and_the_dialog_stays_open(self):
        with fake_home() as home:
            secret = os.path.join(home, "data", "secret")
            for kind, options in (("open", {}), ("save", {}), ("savefiles", {"files": [b"a\0"]})):
                d, inv, _ = make(kind, **options)
                d.dialog.filenames, d.dialog.filename = [os.path.join(home, "inbox", "ok"), secret], secret
                d.on_response(d.dialog, -3)
                d.on_response(d.dialog, -3)
                self.assertEqual(inv.answers, [], kind)
                self.assertEqual(d.dialog.called("destroy"), [], kind)
                self.assertEqual(d.dialog.content.kids, [d.refusal], kind)
                self.assertIn("~/inbox", d.refusal.kw["label"])

    def test_a_pick_from_the_inbox_is_answered(self):
        with fake_home() as home:
            d, inv, _ = make("save")
            d.dialog.filename = os.path.join(home, "inbox", "new.txt")
            d.on_response(d.dialog, -3)
            self.assertEqual(inv.answers[0].value[0], 0)

    def test_the_dialog_starts_in_the_inbox_and_not_on_a_file_outside_it(self):
        with fake_home() as home:
            inbox = os.path.join(home, "inbox")
            for options in ({}, {"current_folder": os.path.join(home, "data").encode() + b"\0"}):
                self.assertEqual(make("open", **options)[0].dialog.called("set_current_folder"), [(inbox,)])
            d = make("save", current_file=os.path.join(home, "data", "secret").encode() + b"\0")[0]
            self.assertEqual(d.dialog.called("set_filename"), [])
            self.assertEqual(d.dialog.called("set_current_folder"), [(inbox,)])
            self.assertEqual(d.dialog.called("set_current_name"), [("secret",)])
            sub = os.path.join(inbox, "sub")
            d = make("open", current_folder=sub.encode() + b"\0")[0]
            self.assertEqual(d.dialog.called("set_current_folder"), [(sub,)])

    def test_without_an_inbox_the_dialog_still_opens(self):
        with fake_home() as home:
            os.unlink(os.path.join(home, "inbox", "link"))
            os.rmdir(os.path.join(home, "inbox", "sub"))
            os.rmdir(os.path.join(home, "inbox"))
            self.assertEqual(make("open")[0].dialog.called("set_current_folder"), [(home,)])


class Simplify(unittest.TestCase):
    def tree(self, d):
        side, chooser = PlacesSidebar(), FileChooserWidget()
        d.dialog.kids = [side, chooser]
        return side, chooser

    def test_the_sidebar_goes_and_the_location_field_opens_in_the_start_folder(self):
        d, _, _ = make("open", current_folder=os.path.expanduser("~").encode() + b"\0")
        side, chooser = self.tree(d)
        self.assertFalse(d.simplify())
        self.assertEqual(side.called("hide"), [()])
        self.assertEqual(chooser.called("emit"), [("location-popup", os.path.expanduser("~").rstrip("/") + "/")])

    def test_several_files_keep_the_breadcrumb_and_save_keeps_its_name_field(self):
        for kind, opts in (("open", {"multiple": True}), ("save", {})):
            d, _, _ = make(kind, **opts)
            side, chooser = self.tree(d)
            d.simplify()
            self.assertEqual(side.called("hide"), [()])
            self.assertEqual(chooser.called("emit"), [], kind)

    def test_a_gtk_that_differs_does_not_stop_the_dialog(self):
        d, _, _ = make("open")

        class Broken(PlacesSidebar):
            def hide(self):
                raise RuntimeError("different GTK")
        d.dialog.kids = [Broken()]
        self.assertFalse(d.simplify())


class Service(unittest.TestCase):
    def service(self):
        s = pf.Service()
        s.connection = types.SimpleNamespace(register_object=lambda *a: 7, unregister_object=lambda r: s.unregistered.append(r))
        s.unregistered = []
        pf.Gio.DBusNodeInfo = types.SimpleNamespace(new_for_xml=lambda xml: types.SimpleNamespace(interfaces=[object()]))
        return s

    def call(self, s, method, options=None):
        inv = Invocation()
        params = types.SimpleNamespace(unpack=lambda: ("/handle/9", "app", "win", "Title", options or {}))
        s.on_method_call(None, None, None, None, method, params, inv)
        return inv

    def test_a_request_opens_a_dialog_and_registers_it(self):
        s = self.service()
        inv = self.call(s, "OpenFile")
        self.assertEqual(inv.answers, [])
        self.assertEqual(list(s.dialogs), ["/handle/9"])
        self.assertEqual(s.dialogs["/handle/9"].registration, 7)
        self.assertIsNone(s.idle_source)

    def test_a_method_it_does_not_know_is_answered_with_2(self):
        s = self.service()
        with contextlib.redirect_stderr(io.StringIO()):
            inv = self.call(s, "Nope")
        self.assertEqual(inv.answers[0].value, (2, {}))
        self.assertEqual(s.dialogs, {})

    def test_the_last_dialog_closing_arms_the_idle_exit_and_unregisters(self):
        s = self.service()
        self.call(s, "SaveFile")
        s.dialogs["/handle/9"].finish(1, {})
        self.assertEqual(s.dialogs, {})
        self.assertEqual(s.unregistered, [7])
        self.assertEqual(s.idle_source, "timer")


if __name__ == "__main__":
    unittest.main()
