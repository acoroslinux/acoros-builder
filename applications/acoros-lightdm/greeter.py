#!/usr/bin/python3 -I
"""Atlantic login screen for LightDM."""

from datetime import datetime
from gettext import gettext as _
import os
from pathlib import Path
import sys

WALLPAPER = Path("/usr/share/backgrounds/atlantic/acoros-yaru-dark-default.png")
CSS = b"""
window, menu, popover { background: #102127; color: white; }
* { font-family: Cantarell, Sans; font-size: 15px; color: white; }
#clock { font-size: 72px; font-weight: 300; }
#date { font-size: 18px; color: #e1e6e9; margin-bottom: 24px; }
entry, button { background: rgba(31,39,43,0.94); border: 1px solid #536066;
  border-radius: 8px; min-height: 34px; padding: 0 12px; box-shadow: none; text-shadow: none; }
entry, #login { min-height: 42px; }
button:hover, menuitem:hover { background: #394248; }
entry:focus, button:focus { border-color: #ff96a5; }
#login { background: #c82b49; font-weight: bold; border-color: transparent; }
#login:hover { background: #da3453; }
#login:focus { border-color: white; }
#status { color: #ffadb8; }
combobox button { border-radius: 4px; background: #182126; }
button:disabled { opacity: 0.65; }
.compact #clock { font-size: 46px; }
.compact #date { margin-bottom: 0; font-size: 15px; }
.compact entry, .compact #login { min-height: 32px; }
"""


class Atlantic:
    def __init__(self, api, greeter, wallpaper=WALLPAPER):
        self.api = api
        self.greeter = greeter
        self.phase = "ready"
        self.window = Gtk.Window()
        self.window.set_decorated(False)
        self.window.set_title("AçorOS Atlantic")
        self.window.connect("delete-event", lambda *_: True)
        self.window.connect("key-press-event", self.key)
        self.screen = self.window.get_screen()
        style = Gtk.CssProvider()
        style.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(self.screen, style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.image = GdkPixbuf.Pixbuf.new_from_file(str(wallpaper)) if wallpaper.is_file() else None
        self.window.connect("draw", self.paint)
        self.column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, halign=Gtk.Align.START)
        self.window.add(self.column)
        top = Gtk.Box(spacing=12)
        self.column.pack_start(top, False, False, 0)
        self.session = Gtk.ComboBoxText()
        self.session.get_accessible().set_name(_("Session"))
        for session in api.get_sessions():
            self.session.append(session.get_key(), session.get_name())
        self.session.set_active(0)
        default = greeter.get_default_session_hint()
        if default:
            self.session.set_active_id(default)
        top.pack_start(self.session, True, True, 0)
        self.layout = Gtk.ComboBoxText()
        self.layout.get_accessible().set_name(_("Keyboard layout"))
        layouts = api.get_layouts()
        for layout in layouts:
            self.layout.append(layout.get_name(), layout.get_name().replace("\t", " ").upper())
        current = api.get_layout()
        if current:
            self.layout.set_active_id(current.get_name())
        self.layout.connect("changed", self.set_layout, layouts)
        self.layout.set_no_show_all(not layouts)
        top.pack_start(self.layout, False, False, 0)
        for combo, width in ((self.session, 16), (self.layout, 6)):
            cell = combo.get_cells()[0]
            cell.set_property("ellipsize", Pango.EllipsizeMode.END)
            cell.set_property("max-width-chars", width)


        self.form = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, valign=Gtk.Align.CENTER)
        self.column.pack_start(self.form, True, True, 0)
        self.clock = Gtk.Label(name="clock", xalign=0)
        self.date = Gtk.Label(name="date", xalign=0)
        self.tick()
        GLib.timeout_add_seconds(1, self.tick)
        self.username = Gtk.Entry(placeholder_text=_("Username"))
        self.password = Gtk.Entry(placeholder_text=_("Password"), visibility=False)
        self.password.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        self.password.set_icon_from_icon_name(Gtk.EntryIconPosition.SECONDARY, "changes-prevent-symbolic")
        self.password.set_icon_activatable(Gtk.EntryIconPosition.SECONDARY, False)
        self.password.get_accessible().set_name(_("Password"))
        self.username.get_accessible().set_name(_("Username"))
        self.username.connect("changed", lambda *_: self.password.set_text(""))
        self.login = Gtk.Button(label=_("Login"), name="login")
        self.status = Gtk.Label(name="status", xalign=0, wrap=True, max_width_chars=36, lines=2,
                                ellipsize=Pango.EllipsizeMode.END)
        for widget in (self.clock, self.date, self.username, self.password, self.login, self.status):
            self.form.pack_start(widget, False, False, 0)
        self.username.connect("activate", lambda *_: self.password.grab_focus())
        self.password.connect("activate", self.submit)
        self.login.connect("clicked", self.submit)
        hint = greeter.get_select_user_hint()
        if not greeter.get_hide_users_hint():
            users = api.UserList.get_instance().get_users()
            if not hint and len(users) == 1:
                hint = users[0].get_name()
            names = Gtk.ListStore(str)
            for user in users:
                names.append([user.get_name()])
                if user.get_name() == hint and user.get_session():
                    self.session.set_active_id(user.get_session())
            completion = Gtk.EntryCompletion()
            completion.set_model(names)
            completion.set_text_column(0)
            self.username.set_completion(completion)
        self.username.set_text(hint or "")
        bottom = Gtk.Box(spacing=12)
        self.column.pack_end(bottom, False, False, 0)
        for allowed, label, action in ((api.get_can_restart(), _("Reboot"), api.restart),
                                        (api.get_can_shutdown(), _("Shutdown"), api.shutdown)):
            if allowed:
                button = Gtk.Button(label=label, width_request=96)
                button.connect("clicked", self.power, action)
                bottom.pack_start(button, False, False, 0)
        greeter.connect("show-prompt", self.prompt)
        greeter.connect("show-message", lambda _, message, kind: self.status.set_text(message))
        greeter.connect("authentication-complete", self.complete)
        greeter.connect("autologin-timer-expired", self.autologin)
        self.screen.connect("monitors-changed", self.position)
        self.position()
        self.window.show_all()
        (self.password if hint else self.username).grab_focus()

    def position(self, *_):
        display = self.window.get_display()
        monitor = display.get_primary_monitor() or display.get_monitor(0)
        rect = monitor.get_geometry()
        width, height = rect.width, rect.height
        self.window.move(rect.x, rect.y)
        self.window.resize(width, height)
        compact = height < 600
        context = self.window.get_style_context()
        (context.add_class if compact else context.remove_class)("compact")
        self.column.set_margin_start(min(180, width // 10))
        self.column.set_margin_top(10 if compact else min(42, height // 20))
        self.column.set_margin_bottom(self.column.get_margin_top())
        self.form.set_spacing(6 if compact else 12)
        self.form.set_size_request(min(350, width // 2), -1)

    def paint(self, window, cr):
        if self.image:
            width, height = window.get_allocated_width(), window.get_allocated_height()
            w, h = self.image.get_width(), self.image.get_height()
            scale = max(width / w, height / h)
            cr.save()
            cr.translate((width - w * scale) / 2, (height - h * scale) / 2)
            cr.scale(scale, scale)
            Gdk.cairo_set_source_pixbuf(cr, self.image, 0, 0)
            cr.paint()
            cr.restore()
            window.propagate_draw(self.column, cr)
            return True
        return False

    def tick(self):
        now = datetime.now()
        self.clock.set_text(now.strftime("%H:%M"))
        self.date.set_text(now.strftime(_("%A, %-d %B %Y")))
        return True

    def set_layout(self, combo, layouts):
        if combo.get_active() >= 0:
            self.api.set_layout(layouts[combo.get_active()])
            self.password.set_text("")

    def power(self, button, action):
        dialog = Gtk.MessageDialog(transient_for=self.window, modal=True,
                                   text=button.get_label() + "?")
        dialog.add_button(_("Cancel"), Gtk.ResponseType.CANCEL)
        dialog.add_button(button.get_label(), Gtk.ResponseType.OK)
        answer = dialog.run()
        dialog.destroy()
        if answer == Gtk.ResponseType.OK:
            try:
                action()
            except GLib.Error:
                self.status.set_text(_("Power operation failed."))

    def reset(self, message):
        self.phase = "ready"
        self.password.set_text("")
        self.password.set_visibility(False)
        self.password.get_accessible().set_name(_("Password"))
        self.password.set_placeholder_text(_("Password"))
        self.username.set_sensitive(True)
        self.password.set_sensitive(True)
        self.login.set_sensitive(True)
        self.login.set_label(_("Login"))
        self.status.set_text(message)
        self.password.grab_focus()

    def key(self, window, event):
        if event.keyval == Gdk.KEY_Escape:
            self.password.set_text("")
            if self.phase in ("waiting", "prompt"):
                self.phase = "cancel"
                self.greeter.cancel_authentication()
            elif self.phase == "ready":
                self.username.grab_focus()
            return True
        if self.phase == "ready":
            self.greeter.cancel_autologin()
        return False

    def submit(self, *_):
        if self.phase not in ("ready", "prompt"):
            return
        username = self.username.get_text().strip()
        if not username or not self.session.get_active_id():
            self.status.set_text(_("Enter a username and select a session."))
            self.username.grab_focus()
            return
        responding = self.phase == "prompt"
        self.phase = "waiting"
        self.greeter.cancel_autologin()
        self.status.set_text("")
        for widget in (self.login, self.username, self.password):
            widget.set_sensitive(False)
        try:
            if responding:
                answer = self.password.get_text()
                self.password.set_text("")
                ok = self.greeter.respond(answer)
            else:
                ok = self.greeter.authenticate(username)
            if not ok:
                self.reset(_("Unable to contact LightDM."))
        except GLib.Error:
            self.reset(_("Unable to contact LightDM."))

    def prompt(self, greeter, text, kind):
        if self.phase != "waiting":
            return
        secret = kind == self.api.PromptType.SECRET
        self.phase = "prompt"
        if secret and self.password.get_text():
            self.submit()
            return
        self.password.set_text("")
        self.password.set_visibility(not secret)
        self.password.get_accessible().set_name(text)
        self.password.set_placeholder_text(text)
        self.password.set_sensitive(True)
        self.login.set_sensitive(True)
        self.login.set_label(_("Continue"))
        self.status.set_text(text + _("  (Esc to cancel)"))
        self.password.grab_focus()

    def autologin(self, greeter):
        if self.phase == "ready":
            self.phase = "waiting"
            self.password.set_text("")
            session = greeter.get_autologin_session_hint()
            if session:
                self.session.set_active_id(session)
            self.username.set_sensitive(False)
            self.password.set_sensitive(False)
            self.login.set_sensitive(False)
            try:
                if not greeter.authenticate_autologin():
                    self.reset(_("Automatic login failed."))
            except GLib.Error:
                self.reset(_("Automatic login failed."))

    def complete(self, greeter):
        if self.phase == "cancel":
            self.reset("")
            return
        if self.phase not in ("waiting", "prompt"):
            return
        self.password.set_text("")
        if not greeter.get_is_authenticated():
            self.reset(_("Login failed. Please try again."))
            return
        self.phase = "starting"
        try:
            if greeter.start_session_sync(self.session.get_active_id()):
                return
        except GLib.Error:
            pass
        self.reset(_("Could not start the selected session."))


def main():
    global Gdk, GdkPixbuf, GLib, Gtk, Pango
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("LightDM", "1")
    gi.require_foreign("cairo")
    from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, LightDM, Pango

    greeter = LightDM.Greeter()
    if not greeter.connect_to_daemon_sync():
        raise RuntimeError("Unable to connect to LightDM")
    screen = Atlantic(LightDM, greeter)
    Gtk.main()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("Atlantic startup failed:", type(error).__name__, file=sys.stderr)
        os.execl("/usr/sbin/lightdm-gtk-greeter", "lightdm-gtk-greeter")
