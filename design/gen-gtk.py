#!/usr/bin/env python3
"""Writes the GTK3 themes of one quarkos theme (dark and light) from the design tokens (design/palette.py):
system_files/usr/share/quarkos/themes/NAME/<mode>/gtk/{index.theme,gtk-3.0/gtk.css}. Run from the repo root: python3 design/gen-gtk.py
(QUARKOS_THEME=NAME for another theme than iris; QUARKOS_OUT=DIR to write only the files of the theme into DIR, as quarkos-theme add
does). quarkos-theme-switch links each folder as ~/.local/share/themes/quarkos-<mode>, which is where GTK looks for it.

What they style: every GTK3 window, in practice the file chooser that xdg-desktop-portal-gtk shows for Brave and other apps (GTK4 and
libadwaita apps ignore the theme name; the image has none). The theme imports GTK's built-in Adwaita (for all the widget structure:
sizes, arrows, the check marks) and then replaces its colours and flattens its gradients with the quarkos tokens.
quarkos-theme-switch sets the gtk-theme key together with the colour scheme, so the theme follows the dark/light switch live."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import palette as g
from wrapcomments import wrap_comments
SF = os.path.join(os.path.dirname(HERE), "system_files")
OUT = os.environ.get("QUARKOS_OUT") or os.path.join(SF, "usr/share/quarkos/themes", g.NAME)


def rgba(c, a=None):  # '#RRGGBB[AA]' -> 'rgba(r, g, b, a)' (GTK3 CSS has no 8 digit hex)
    r, gr, b = (int(c[i:i + 2], 16) for i in (1, 3, 5))
    if a is None:
        a = int(c[7:9], 16) / 255 if len(c) > 7 else 1.0
    return f"rgba({r}, {gr}, {b}, {a:.2f})"


def mix(a, b, t):
    """'#RRGGBB' a over b at strength t (0 to 1)."""
    ca = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(y + (x - y) * t):02X}" for x, y in zip(ca, cb))


def solid(c):
    return c[:7]


def css(mode):
    v = lambda k: g.val(mode, k)
    canvas, window, raised, selection = v("canvas"), v("window"), v("raised"), v("selection")
    line, strong = rgba(v("line")), v("line-strong")
    text, muted = v("text"), v("text-muted")
    accent, asolid, ahover, onacc = v("accent"), v("accent-solid"), v("accent-solid-hover"), v("on-accent")
    err, ok, warn = v("error"), v("success"), v("warning")
    base = "gtk-contained-dark.css" if mode == "dark" else "gtk-contained.css"
    # the hover tone of a row (between the window and the selection colour) and the colour of a
    # pressed primary button (a deeper accent)
    hov = mix(selection, window, 0.55)
    apress = mix(asolid, v("canvas"), 0.78) if mode == "dark" else mix(asolid, v("text"), 0.8)

    # generated: the states of the buttons (see the comment above {states} in the template)
    def sel(prefixes, base, states):
        return ",\n".join(f"{pf}{base}{st}" for pf in prefixes for st in states)

    flatten = "background-image: none; box-shadow: none; text-shadow: none; -gtk-icon-shadow: none;"
    where = ["", "headerbar ", ".titlebar ", "headerbar.titlebar ", "dialog headerbar ", ".dialog-action-area ", "actionbar "]
    n_normal, n_hover = ["", ":focus", ":backdrop", ":backdrop:focus"], [":hover", ":focus:hover", ":backdrop:hover"]
    n_press = [":active", ":checked", ":hover:active", ":active:hover", ":focus:active", ":focus:hover:active", ":checked:hover", ":focus:checked",
               ":backdrop:active", ":backdrop:checked", ":backdrop:hover:active"]
    n_off = [":disabled", ":backdrop:disabled", ":disabled:hover", ":disabled:active", ":disabled:checked", ":disabled:hover:active"]
    prim = "button.suggested-action"
    sec = "button:not(.suggested-action):not(.destructive-action):not(.flat):not(.titlebutton)"
    flat = "button.flat:not(.suggested-action)"
    blocks = [
        # the main button: iris, a lighter iris on hover, a deeper accent pressed
        (sel(where, prim, n_normal), f"background-color: {asolid}; color: {onacc}; border-color: {asolid};"),
        (sel(where, prim, n_hover), f"background-color: {ahover}; color: {onacc}; border-color: {ahover};"),
        (sel(where, prim, n_press), f"background-color: {apress}; color: {onacc}; border-color: {apress};"),
        (sel(where, prim, n_off), f"background-color: {selection}; color: {muted}; border-color: {line};"),
        # the other buttons (Cancel, the filter, the location): the raised colour, the selection
        # colour on hover, accent text and border pressed
        (sel(where[:3], sec, n_normal), f"background-color: {raised}; color: {text}; border-color: {strong};"),
        (sel(where[:3], sec, n_hover), f"background-color: {selection}; color: {text}; border-color: {strong};"),
        (sel(where[:3], sec, n_press), f"background-color: {selection}; color: {accent}; border-color: {accent};"),
        (sel(where[:3], sec, n_off), f"background-color: {window}; color: {muted}; border-color: {line};"),
        # flat icon buttons (search, new folder, back, forward)
        (sel(where[:3], flat, n_normal), "background-color: transparent; border-color: transparent;"),
        (sel(where[:3], flat, n_hover), f"background-color: {selection}; border-color: transparent;"),
        (sel(where[:3], flat, n_press), f"background-color: {selection}; color: {accent}; border-color: {accent};"),
        (sel(where[:3], flat, n_off), f"background-color: transparent; color: {muted}; border-color: transparent; opacity: 0.6;"),
    ]
    states = "\n".join(f"{selectors} {{ {flatten} {decl} }}" for selectors, decl in blocks)
    # the focus ring of the keyboard: one accent line, two pixels outside the control
    ring = ",\n".join(f"{b}:focus" for b in ("button", "combobox button", "button.suggested-action", "button.flat", "checkbutton", "radiobutton", "switch"))
    states += f"\n{ring} {{ outline-style: solid; outline-width: 1px; outline-color: {accent}; outline-offset: 2px; }}"

    return f"""/* quarkos GTK3 theme, {mode}. Generated by design/gen-gtk.py from the design system tokens; do not edit. */
@import url("resource:///org/gtk/libgtk/theme/Adwaita/{base}");

@define-color theme_fg_color {text};
@define-color theme_text_color {text};
@define-color theme_bg_color {window};
@define-color theme_base_color {canvas};
@define-color theme_selected_bg_color {asolid};
@define-color theme_selected_fg_color {onacc};
@define-color insensitive_bg_color {window};
@define-color insensitive_fg_color {muted};
@define-color insensitive_base_color {canvas};
@define-color theme_unfocused_fg_color {muted};
@define-color theme_unfocused_text_color {text};
@define-color theme_unfocused_bg_color {window};
@define-color theme_unfocused_base_color {canvas};
@define-color theme_unfocused_selected_bg_color {selection};
@define-color theme_unfocused_selected_fg_color {text};
@define-color unfocused_insensitive_color {strong};
@define-color borders {strong};
@define-color unfocused_borders {line};
@define-color warning_color {warn};
@define-color error_color {err};
@define-color success_color {ok};
@define-color wm_title {text};
@define-color wm_unfocused_title {muted};
@define-color wm_highlight transparent;
@define-color wm_borders_edge transparent;
@define-color wm_bg_a {window};
@define-color wm_bg_b {window};
@define-color wm_border {line};
@define-color wm_button_hover_color_a {selection};
@define-color wm_button_hover_color_b {selection};
@define-color wm_button_active_color_a {selection};
@define-color wm_button_active_color_b {selection};
@define-color wm_button_active_color_c {selection};
@define-color content_view_bg {canvas};
@define-color text_view_bg {canvas};

* {{
    text-shadow: none;
    -gtk-icon-shadow: none;
}}

window, dialog, .background {{
    background-color: {window};
    color: {text};
}}

/* header bar: flat, one hairline under it */
headerbar, .titlebar {{
    background-image: none;
    background-color: {window};
    color: {text};
    border: none;
    border-bottom: 1px solid {strong};
    box-shadow: none;
    min-height: 40px;
}}
headerbar:backdrop, .titlebar:backdrop {{
    background-color: {window};
    color: {muted};
}}
headerbar .title {{ font-weight: 600; }}
headerbar .subtitle {{ color: {muted}; }}

/* buttons */
button {{
    background-image: none;
    background-color: {raised};
    color: {text};
    border: 1px solid {strong};
    border-radius: 0;
    box-shadow: none;
    padding: 4px 12px;
    min-height: 24px;
}}
button:hover {{
    background-image: none;
    background-color: {selection};
    border-color: {strong};
    box-shadow: none;
}}
button:active, button:checked {{
    background-image: none;
    background-color: {selection};
    color: {accent};
    border-color: {accent};
    box-shadow: none;
}}
button:disabled {{
    background-image: none;
    background-color: {window};
    color: {muted};
    border-color: {line};
}}
button:focus {{ outline-color: {accent}; }}
button.flat, headerbar button.flat, button.image-button.flat {{
    background-color: transparent;
    border-color: transparent;
}}
button.flat:hover {{ background-color: {selection}; }}
button.suggested-action, headerbar button.suggested-action {{
    background-image: none;
    background-color: {asolid};
    color: {onacc};
    border-color: {asolid};
}}
button.suggested-action:hover {{ background-color: {ahover}; border-color: {ahover}; }}
button.suggested-action:disabled {{ background-color: {selection}; color: {muted}; border-color: {line}; }}
button.destructive-action {{
    background-image: none;
    background-color: {err};
    color: {canvas if mode == "dark" else v("raised")};
    border-color: {err};
}}
headerbar button, headerbar button.titlebutton {{
    background-image: none;
    box-shadow: none;
}}

/* entries, spin buttons, search */
entry, spinbutton, spinbutton:not(.vertical) {{
    background-image: none;
    background-color: {canvas};
    color: {text};
    caret-color: {accent};
    border: 1px solid {strong};
    border-radius: 0;
    box-shadow: none;
    min-height: 24px;
}}
entry:focus, spinbutton:focus {{
    border-color: {accent};
    box-shadow: inset 0 0 0 1px {accent};
}}
entry:disabled {{ color: {muted}; background-color: {window}; }}
entry selection, textview text selection, label selection {{
    background-color: {asolid};
    color: {onacc};
}}
entry image {{ color: {muted}; }}

/* lists, trees, text views: the file list */
.view, iconview, textview text, treeview.view {{
    background-color: {canvas};
    color: {text};
}}
.view:selected, .view:selected:focus, iconview:selected, treeview.view:selected, treeview.view:selected:focus {{
    background-color: {selection};
    color: {text};
}}
textview text:selected {{
    background-color: {asolid};
    color: {onacc};
}}
treeview.view {{ border-color: {line}; }}
treeview.view:hover {{ background-color: {hov}; }}
treeview.view:selected:hover {{ background-color: {selection}; color: {text}; }}
treeview.view header button {{
    background-image: none;
    background-color: {window};
    color: {muted};
    border: none;
    border-bottom: 1px solid {strong};
    border-right: 1px solid {line};
    border-radius: 0;
    box-shadow: none;
    font-weight: 600;
}}
treeview.view header button:hover {{ background-color: {selection}; color: {text}; }}
list, listview {{ background-color: {canvas}; color: {text}; }}
list row, row {{ background-color: transparent; color: {text}; }}
list row:hover, row:hover {{ background-color: {hov}; }}
list row:selected, row:selected {{ background-color: {selection}; color: {text}; }}
scrolledwindow {{ border-color: {strong}; }}
scrolledwindow viewport {{ background-color: {canvas}; }}

/* the places sidebar of the file chooser */
.sidebar, placessidebar, placessidebar.sidebar, placessidebar list {{
    background-color: {window};
    color: {text};
    border-color: {strong};
}}
placessidebar row {{ color: {text}; border-radius: 0; margin: 1px 6px; }}
placessidebar row:hover {{ background-color: {hov}; }}
placessidebar row:selected, placessidebar row:selected:hover {{ background-color: {selection}; color: {text}; }}
placessidebar row:selected image, placessidebar row:selected label {{ color: {text}; }}
placessidebar separator {{ background-color: {strong}; }}

/* the file chooser list shows names only: the coloured (blue) folder and file icons clash with the palette, and GTK has no setting to
   hide them, so they are scaled to nothing (the places sidebar and the buttons keep their symbolic icons) */
filechooser treeview.view,
filechooser treeview.view:hover,
filechooser treeview.view:selected,
filechooser treeview.view:selected:focus {{
    -gtk-icon-transform: scale(0);
}}

/* path bar, filter combo, popovers, menus */
.path-bar button, pathbar button {{ border-radius: 0; }}
/* GTK's linked buttons drop the right border of every button but the last, which left the current folder open on its right side */
.linked.path-bar > button.toggle:checked:not(:last-child) {{
    border-right-style: solid;
    border-right-width: 1px;
    border-right-color: {accent};
}}
combobox button, combobox button.combo {{ background-image: none; }}
popover, popover.background, .popup, menu, .menu, .context-menu {{
    background-color: {raised};
    color: {text};
    border: 1px solid {strong};
    border-radius: 0;
    box-shadow: 0 6px 18px {rgba("#000000", 0.35)};
}}
popover.background {{ padding: 2px; }}
menu menuitem, .menu menuitem, modelbutton {{ color: {text}; border-radius: 0; padding: 4px 8px; }}
menu menuitem:hover, .menu menuitem:hover, modelbutton:hover {{ background-color: {selection}; color: {text}; }}
menuitem:disabled, modelbutton:disabled {{ color: {muted}; }}
separator {{ background-color: {strong}; min-height: 1px; min-width: 1px; }}
tooltip, tooltip.background {{
    background-color: {raised};
    color: {text};
    border: 1px solid {strong};
    border-radius: 0;
    box-shadow: none;
}}
tooltip * {{ color: {text}; }}

/* check boxes, radios, switches */
check, radio {{
    background-image: none;
    background-color: {canvas};
    border: 1px solid {strong};
    box-shadow: none;
    color: {onacc};
}}
check:checked, radio:checked, check:indeterminate, radio:indeterminate {{
    background-image: none;
    background-color: {asolid};
    border-color: {asolid};
    color: {onacc};
}}
check:hover, radio:hover {{ border-color: {accent}; }}
switch {{
    background-image: none;
    background-color: {raised};
    border: 1px solid {strong};
    color: {text};
    box-shadow: none;
}}
switch:checked {{ background-color: {asolid}; border-color: {asolid}; color: {onacc}; }}
switch slider {{
    background-image: none;
    background-color: {text};
    border: none;
    box-shadow: none;
}}
scale trough {{ background-image: none; background-color: {raised}; border: 1px solid {strong}; }}
scale highlight {{ background-image: none; background-color: {asolid}; border: none; }}
scale slider {{ background-image: none; background-color: {text}; border: 1px solid {strong}; box-shadow: none; }}
progressbar trough {{ background-image: none; background-color: {raised}; border: 1px solid {strong}; }}
progressbar progress {{ background-image: none; background-color: {asolid}; border: none; }}

/* scroll bars: thin, no arrows */
scrollbar {{ background-color: transparent; border: none; }}
scrollbar slider {{
    background-color: {strong};
    border: 2px solid transparent;
    border-radius: 0;
    min-width: 8px;
    min-height: 8px;
}}
scrollbar slider:hover {{ background-color: {muted}; }}
scrollbar slider:active {{ background-color: {accent}; }}
scrollbar trough {{ background-color: transparent; }}

/* the same colours while the window does not have the focus: Adwaita greys that state out with literal colours of its own (a grey list
   and a blue selected row in the sidebar) */
window:backdrop, dialog:backdrop, .background:backdrop {{ background-color: {window}; color: {text}; }}
button:backdrop {{ background-image: none; background-color: {raised}; color: {muted}; border-color: {strong}; }}
button:backdrop:disabled {{ background-color: {window}; color: {muted}; border-color: {line}; }}
entry:backdrop, spinbutton:backdrop {{ background-image: none; background-color: {canvas}; color: {text}; border-color: {strong}; }}
.view:backdrop, treeview.view:backdrop, list:backdrop, listview:backdrop, iconview:backdrop, textview text:backdrop,
scrolledwindow viewport:backdrop {{ background-color: {canvas}; color: {text}; }}
.view:selected:backdrop, treeview.view:selected:backdrop, row:selected:backdrop, placessidebar row:selected:backdrop,
placessidebar row:selected:backdrop label, placessidebar row:selected:backdrop image {{ background-color: {hov}; color: {muted}; }}
.sidebar:backdrop, placessidebar:backdrop, placessidebar list:backdrop {{ background-color: {window}; color: {text}; }}
treeview.view header button:backdrop {{ background-image: none; background-color: {window}; color: {muted}; }}
check:backdrop, radio:backdrop {{ background-image: none; background-color: {canvas}; border-color: {strong}; }}
scrollbar slider:backdrop {{ background-color: {strong}; }}
notebook > header:backdrop {{ background-color: {window}; }}

/* The primary button (Select, Open, Save) in every state. Adwaita paints it with a blue background-IMAGE per state (focused, unfocused,
   pressed, disabled), and an image covers background-color, so every state needs background-image: none as well. */
button.suggested-action:backdrop,
button.suggested-action:active, button.suggested-action:checked,
button.suggested-action:backdrop:active, button.suggested-action:backdrop:checked {{
    background-image: none; background-color: {asolid}; color: {onacc}; border-color: {asolid}; box-shadow: none; text-shadow: none; -gtk-icon-shadow: none;
}}
button.suggested-action:disabled, button.suggested-action:backdrop:disabled,
button.suggested-action:disabled:active, button.suggested-action:disabled:checked,
button.suggested-action:backdrop:disabled:active, button.suggested-action:backdrop:disabled:checked {{
    background-image: none; background-color: {selection}; color: {muted}; border-color: {line}; box-shadow: none; text-shadow: none; -gtk-icon-shadow: none;
}}
button.suggested-action.flat, button.suggested-action.flat:backdrop, button.suggested-action.flat:disabled, button.suggested-action.flat:backdrop:disabled {{
    background-image: none; background-color: transparent; border-color: transparent; color: {accent}; box-shadow: none; text-shadow: none;
}}
/* checked boxes, selected text, links and the other places Adwaita puts its blue */
check:checked:hover, radio:checked:hover, check:indeterminate:hover, radio:indeterminate:hover {{
    background-image: none; background-color: {ahover}; border-color: {ahover}; color: {onacc};
}}
check:checked:backdrop, radio:checked:backdrop, check:indeterminate:backdrop, radio:indeterminate:backdrop {{
    background-image: none; background-color: {asolid}; border-color: {asolid}; color: {onacc};
}}
.view.content-view.check:not(list), .view.content-view.check:hover:not(list), .view.content-view.check:active:not(list),
.view.content-view.check:checked:not(list), .view.content-view.check:checked:hover:not(list), .view.content-view.check:checked:active:not(list) {{
    background-image: none; background-color: {asolid}; border-color: {asolid}; color: {onacc};
}}
.view text:selected:focus, .view text:selected {{ background-color: {asolid}; color: {onacc}; }}
label:disabled selection, label:backdrop selection:disabled {{ background-color: {selection}; color: {muted}; }}
treeview.view:disabled:selected, treeview.view:disabled:selected:backdrop, treeview.view.expander:selected:backdrop {{ color: {muted}; }}
treeview.view.trough:selected:focus {{ background-color: {selection}; border-color: {strong}; }}
treeview.view button.dnd:active, treeview.view acceleditor > label {{ background-color: {asolid}; color: {onacc}; }}
spinbutton:focus:not(.vertical), treeview entry.flat:focus {{ border-color: {accent}; }}
spinbutton:not(.vertical) image:active, spinbutton:not(.vertical) progress {{ background-color: {asolid}; color: {onacc}; }}
paned > separator:selected {{ background-color: {asolid}; }}
button:link > label, button:link > label:active, button:link > label:backdrop {{ color: {accent}; }}
button:link > label:visited, *:selected button:link > label:visited {{ color: {accent}; }}
button:link > label:hover {{ color: {ahover}; }}
stacksidebar row.needs-attention > label {{ background-image: radial-gradient({accent}, {accent}); }}

/* Adwaita's remaining hard-coded blues (these selectors are as specific as its own, so they are repeated here) */
* {{ -gtk-secondary-caret-color: {accent}; }}
row.activatable:selected:backdrop, placessidebar row.sidebar-row:selected:backdrop {{ background-color: {selection}; color: {text}; }}
treeview.view:selected, treeview.view:selected:backdrop {{ border-left-color: transparent; }}
treeview.view.expander:selected {{ color: {text}; }}
rubberband, .rubberband, treeview.view rubberband, .content-view rubberband {{
    border: 1px solid {accent};
    background-color: {rgba(accent, 0.2)};
}}
notebook > header.top > tabs > tab:checked {{ box-shadow: inset 0 -3px {accent}; }}
notebook > header.bottom > tabs > tab:checked {{ box-shadow: inset 0 3px {accent}; }}
scrollbar slider:hover:active {{ background-color: {accent}; }}
scrollbar button:active, scrollbar button:checked {{ color: {accent}; }}
switch:backdrop:checked {{ background-color: {asolid}; border-color: {asolid}; }}
menubar > menuitem:hover, .menubar > menuitem:hover {{ box-shadow: inset 0 -3px {accent}; color: {text}; }}
button.suggested-action.flat {{ color: {accent}; }}
.selection-mode headerbar, .selection-mode.titlebar:not(headerbar) {{ background-image: none; background-color: {asolid}; color: {onacc}; }}

/* tabs, notebooks, frames, info bars, links */
notebook > header {{ background-color: {window}; border-color: {strong}; }}
notebook > header > tabs > tab {{ background-image: none; background-color: transparent; color: {muted}; border-color: transparent; }}
notebook > header > tabs > tab:checked {{ background-color: {canvas}; color: {text}; border-color: {strong}; }}
notebook > stack {{ background-color: {canvas}; }}
frame > border, .frame {{ border-color: {strong}; }}
infobar, infobar.info, infobar.question, infobar.warning, infobar.error {{ background-color: {raised}; color: {text}; border: 1px solid {strong}; }}
infobar.error {{ border-color: {err}; }}
infobar.warning {{ border-color: {warn}; }}
*:link, *:visited, button:link, button:visited {{ color: {accent}; }}
label.dim-label, .dim-label {{ color: {muted}; }}
*:disabled {{ color: {muted}; }}
*:selected {{ background-color: {asolid}; color: {onacc}; }}
*:focus {{ outline-color: {rgba(accent, 0.6)}; }}
/* the file picker design (approved 2026-12-15): every state of the buttons, in every place a button sits
   Adwaita sets the primary button in the header bar (Save, Open) with selectors that are more specific than a plain `button.suggested-action:hover`, which is where the
   blue came back on a click. Every combination of state and place is spelled out here, in the order normal, hover, pressed, disabled, and last in the file. */
{states}
"""



for mode in ("dark", "light"):
    d = os.path.join(OUT, mode, "gtk")
    os.makedirs(os.path.join(d, "gtk-3.0"), exist_ok=True)
    open(os.path.join(d, "index.theme"), "w").write(
        f"[Desktop Entry]\nType=X-GNOME-Metatheme\nName=quarkos-{mode}\nComment=quarkos {mode} theme (generated by design/gen-gtk.py)\n"
        f"Encoding=UTF-8\n\n[X-GNOME-Metatheme]\nGtkTheme=quarkos-{mode}\nMetacityTheme=quarkos-{mode}\nIconTheme=Adwaita\n")
    open(os.path.join(d, "gtk-3.0", "gtk.css"), "w").write(wrap_comments(css(mode), css=True))
    print("wrote", d)
