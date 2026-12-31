#!/usr/bin/env python3
"""Writes the desktop files of one theme from the design tokens (design/palette.py): per mode (dark, light) the sway colors and
wallpaper, the waybar stylesheet, the mako config, the Alacritty and sofka colours, the lock screen CSS (gtklock.css) and the
greeter's CSS. Run from the repo root: python3 design/gen-sway.py   (QUARKOS_THEME=NAME for another theme than iris;
QUARKOS_OUT=DIR to write only the files of the theme into DIR, as quarkos theme add does)."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import palette as g
from wrapcomments import wrap_comments
SF = os.path.join(os.path.dirname(HERE), "system_files")
OUT = os.environ.get("QUARKOS_OUT") or os.path.join(SF, "usr/share/quarkos/themes", g.NAME)
v = g.val


def write(rel, text):
    p = os.path.join(OUT, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w").write(wrap_comments(text, css=rel.endswith(".css")))


def rgba(c):  # '#RRGGBBAA' or '#RRGGBB' -> 'rgba(r, g, b, a)'
    r, gr, b = (int(c[i:i + 2], 16) for i in (1, 3, 5))
    a = int(c[7:9], 16) / 255 if len(c) > 7 else 1.0
    return f"rgba({r}, {gr}, {b}, {a:.2f})"


def nohash(c, alpha="ff"):
    return c[1:7].lower() + alpha


# The wallpaper links (see quarkos theme wallpaper): the only wallpaper path that any
# generated file names.
BG_LINK = "/etc/quarkos/background"


def mix(a, b, t):
    """'#RRGGBB' a over b at strength t (0 to 1), as '#RRGGBB'."""
    ca = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(y + (x - y) * t):02X}" for x, y in zip(ca, cb))


WAYBAR_STYLE = """
* {
    font-family: "Inter", "JetBrainsMono Nerd Font Mono", sans-serif;
    font-size: 13px;
    font-weight: 500;
    border: none;
    border-radius: 0;
    min-height: 0;
}
/* the bar itself has no background and no line: the wallpaper shows through, and only the buttons are drawn */
window#waybar {
    background: transparent;
    color: @text;
}
/* workspace numbers, the VPN slots, the battery and the control center button are the same kind of button: square, with the same space around each */
#workspaces button, #custom-control, #battery, #custom-vpn, #custom-headset {
    padding: 0 11px;
    margin: 3px 3px;
    color: @button_text;
    background: @button;
}
#workspaces {
    margin-left: 3px;
}
#custom-control {
    margin-right: 6px;
}
/* the gear and the headset microphone are a lone icon: larger than the text of the other buttons */
#custom-control, #custom-headset {
    padding: 0 12px;
    font-size: 16px;
}
#workspaces button:hover, #custom-control:hover, #battery:hover, #custom-vpn:hover, #custom-headset:hover {
    background: @rule;
    color: @text;
    box-shadow: none;
}
/* the focused workspace is the one button in the accent colour (accent-solid with the text colour on
   it); every other button is a plain fill: the window colour on a dark wallpaper, a tan a step darker
   than the wallpaper on a light one */
#workspaces button.focused {
    background: @accent_solid;
    color: @on_accent;
    font-weight: 600;
}
#workspaces button.urgent {
    background: @error;
    color: @canvas;
}
#mode {
    background: @accent_2_solid;
    color: @on_accent_2;
    padding: 0 10px;
    margin: 3px 3px;
}
#clock {
    padding: 0 10px;
    color: @text;
}
/* the battery and the VPN buttons: the text in the normal colour; the state only changes the colour of the text (the VPN states are below) */
#battery, #custom-vpn {
    color: @text;
}
/* the clock is one button (group/clockbox) holding two modules: the date and the time, both in the text colour */
#clockbox {
    background: @button;
    margin: 3px 3px;
    padding: 0 9px;
}
#clockbox #clock {
    padding: 0 3px;
}
#clock.date {
    color: @text;
}
#clock.time {
    color: @text;
}
/* the one VPN button (quarkos recipes status --bar): a shield and how many of the VPN clients that are
   installed are connected. It has the same background as every other button; only the shield and the
   count take the colour of the state, and the shield changes shape too. All connected: the accent
   colour; some: the normal text; none: muted; one needs a login: the warning tone; a service that is
   not running: the error tone. */
#custom-vpn.all {
    color: @accent;
}
#custom-vpn.some {
    color: @text;
}
#custom-vpn.none {
    color: @text_muted;
}
#custom-vpn.attention {
    color: @warning;
}
#custom-vpn.stopped {
    color: @error;
}
/* the microphone of a Bluetooth headset is on (call mode, lower sound quality) */
#custom-headset.call {
    color: @error;
}
#battery.warning {
    color: @warning;
}
#battery.critical {
    color: @error;
}
#battery.charging {
    color: @accent;
}
/* the tooltips are the notifications: the window colour, a one pixel line, square, the text colour,
   12 px of room */
tooltip {
    background: @window;
    border: 1px solid @line_strong;
}
tooltip label {
    color: @text;
    padding: 6px;
}
"""

for t in ("dark", "light"):
    A = lambda k: v(t, k)
    # every tab and every window has the same normal line, the rule colour halfway to the strong
    # line colour, in focus or not (the title bars draw it on their four sides, the windows on
    # theirs). The tab in focus is the solid accent with the text of the active workspace button;
    # the others have the fill of an inactive workspace button; the tab of a window that rang the
    # bell has the soft error fill. The focus of a window is also its opacity (sway-focus-fade).
    LINE = mix(A('rule'), A('line-strong'), 0.5)
    BTN = A('button')
    # a link kept by quarkos theme wallpaper: sway, the lock screen and the greeter all read these
    # two links and nothing else
    wall = f"{BG_LINK}/{t}.png"
    write(f"{t}/sway-colors.conf", f"""# quarkos {g.NAME} {t} colors for sway (generated by design/gen-sway.py from the design system tokens).
# class                  border      background  text        indicator   child_border
# One normal line on every tab and window. The tab or row in focus is the solid accent, the others
# the fill of an inactive workspace button; a bell in a window gives its title the soft error fill.
client.focused           {LINE} {A('accent-solid')} {A('on-accent')} {LINE} {LINE}
client.focused_inactive  {LINE} {BTN} {A('text')} {LINE} {LINE}
client.unfocused         {LINE} {BTN} {A('text')} {LINE} {LINE}
client.urgent            {LINE} {A('error-soft')} {A('error')} {LINE} {LINE}
client.placeholder       {A('window')} {A('window')} {A('text-muted')} {A('window')} {A('window')}
client.background        {A('canvas')}
output * bg {wall} fill
""")
    # sofka (the Kubernetes terminal UI, replaces k9s): its skin is a set of 25 swatches named like
    # Catppuccin's. One drop-in per mode, linked as ~/.config/sofka/conf.d/10-quarkos-skin.toml by
    # quarkos theme. The base skin only matters for swatches not named here (none).
    # background = false:
    # the views keep the terminal's own background. lavender is the cursor bar and the focus colour,
    # so it is the iris accent; mauve is the second accent.
    black = "#000000"
    sw = {
        "rosewater": mix(A("accent"), A("text"), 0.45),
        "flamingo": mix(A("ansi-bright-red"), A("accent"), 0.5),
        "pink": A("ansi-bright-magenta"),
        "mauve": A("accent-2"),
        "red": A("error"),
        "maroon": mix(A("error"), A("canvas"), 0.72),
        "peach": A("accent"),
        "yellow": A("warning"),
        "green": A("success"),
        "teal": A("ansi-cyan"),
        "sky": A("ansi-bright-cyan"),
        "sapphire": A("ansi-bright-blue"),
        "blue": A("info"),
        "lavender": A("accent-solid"),
        "text": A("text"),
        "subtext1": mix(A("text"), A("text-muted"), 0.45),
        "subtext0": A("text-muted"),
        "overlay1": mix(A("text-muted"), A("line-strong"), 0.5),
        "overlay0": A("line-strong"),
        "surface2": mix(A("selection"), A("line-strong"), 0.5),
        "surface1": A("selection"),
        "surface0": A("raised"),
        "base": A("canvas"),
        "mantle": A("window"),
        "crust": mix(black, A("canvas"), 0.35 if t == "dark" else 0.07),
    }
    body = "".join(f'{k} = "{c.lower()}"\n' for k, c in sw.items())
    # the terminal: Alacritty reads this through the import of /etc/alacritty/alacritty.toml, linked
    # as ~/.config/quarkos/alacritty-theme.toml by quarkos theme
    pal = ("black", "red", "green", "yellow", "blue", "magenta", "cyan", "white")
    ansi = lambda pre: "".join(f'{n} = "{A(pre + n)}"\n' for n in pal)
    write(f"{t}/alacritty.toml", f"""# quarkos {g.NAME} {t} colors for Alacritty (generated by design/gen-sway.py from the theme): the
# terminal palette. The background is the canvas of the theme, so the 0.96 opacity of the window
# lets the wallpaper through the same way as in the other windows.
[colors.primary]
foreground = "{A('text')}"
background = "{A('canvas')}"

[colors.cursor]
text = "{A('canvas')}"
cursor = "{A('accent')}"

[colors.selection]
text = "{A('text')}"
background = "{A('selection')}"

[colors.search]
matches = {{ foreground = "{A('on-accent')}", background = "{A('accent-solid')}" }}
focused_match = {{ foreground = "{A('canvas')}", background = "{A('accent-2')}" }}

[colors.footer_bar]
foreground = "{A('text')}"
background = "{A('selection')}"

[colors.hints]
start = {{ foreground = "{A('on-accent')}", background = "{A('accent-solid')}" }}
end = {{ foreground = "{A('text')}", background = "{A('selection')}" }}

[colors.normal]
{ansi('ansi-')}
[colors.bright]
{ansi('ansi-bright-')}
# Colours that are not among the 16 of the terminal, as numbers 16 to 19 of the 256-colour table:
# the accent, the second accent, the strong line and the colour of numbers in code. The prompt, ls
# and bat use these numbers (starship.toml, eza.colors, bat.tmTheme), so that what is already
# printed takes the new colours when the theme changes; a hex colour in the output would stay as it
# was.
[[colors.indexed_colors]]
index = 16
color = "{A('accent')}"

[[colors.indexed_colors]]
index = 17
color = "{A('accent-2')}"

[[colors.indexed_colors]]
index = 18
color = "{A('line-strong')}"

[[colors.indexed_colors]]
index = 19
color = "{A('syntax-number')}"
""")
    write(f"{t}/sofka-skin.toml", f"""# quarkos {g.NAME} {t} skin for sofka (generated by design/gen-sway.py from the theme).
# Linked as ~/.config/sofka/conf.d/10-quarkos-skin.toml by quarkos theme, so it follows the
# theme; a running sofka reads it again with :reload.
# Your own ~/.config/sofka/config.toml and the files after this one in conf.d/ win over it.
[skin]
name = "{'catppuccin-mocha' if t == 'dark' else 'catppuccin-latte'}"
background = false

[skin.colors]
{body}""")
    defs = "".join(f"@define-color {k.replace('-', '_')} {rgba(A(k))};\n" for k in (
        "canvas", "window", "raised", "selection", "rule", "line", "line-strong", "text", "text-muted", "accent", "accent-solid",
        "on-accent", "accent-border", "accent-2-solid", "on-accent-2", "success", "warning", "error", "info", "button-text",
        "warning-soft", "error-soft"))
    # the colour of the buttons: on a dark wallpaper the window colour a little see-through, on a
    # light one the tan token (see palette.py), solid
    defs += f"@define-color button {rgba(A('button') + 'db') if t == 'dark' else rgba(A('button'))};\n"
    write(f"{t}/waybar.css", f"/* quarkos {g.NAME} {t} waybar stylesheet (generated by design/gen-sway.py) */\n" + defs + WAYBAR_STYLE)
    write(f"{t}/mako.conf", f"""# quarkos {g.NAME} {t} mako (generated by design/gen-sway.py)
font=Inter 10
# the window colour with a one pixel line, square, the title in the accent colour and the text in
# the normal colour
background-color={A('window')}
text-color={A('text')}
border-color={A('line-strong')}
progress-color=over {A('selection')}
markup=1
format=<span foreground="{A('accent')}"><b>%s</b></span>\\n%b
border-size=1
padding=12
width=360
margin=12
anchor=top-right
default-timeout=6000
icons=0

[urgency=high]
border-color={A('error')}
default-timeout=0
""")
    # the box of the lock screen and the login screen: the terminal's colour (the canvas) a little
    # see-through in the light theme, the window colour in the dark one, with a one pixel line
    card_bg = rgba(A('canvas') + 'f5') if t == "light" else rgba(A('window') + 'f0')
    # the help text of an empty field: a soft grey on the dark box, the muted text colour on the
    # light one. The shadow keeps the wordmark readable over any wallpaper.
    placeholder = A('text-muted') if t == "light" else "#8A8D94"
    logo_shadow = rgba(A('canvas') + 'b3') if t == "light" else "rgba(0, 0, 0, 0.55)"
    # the hardware key in the field that asks for the PIN, and the larger one of the touch step: a
    # stroke in the accent colour of the mode, the same drawing at two line widths
    for name, width in (("key", "1.3"), ("key-touch", "0.9")):
        write(f"{t}/{name}.svg", f"""<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 16 16" fill="none" stroke="{A('accent-solid')}" stroke-width="{width}" stroke-linecap="round"><rect x="3.5" y="1.5" width="9" height="13" rx="2.5"/><circle cx="8" cy="9.5" r="2"/><path d="M6.5 4.5H9.5"/></svg>
""")
    write(f"{t}/gtklock.css", f"""/* quarkos {g.NAME} {t} lock screen (quarkos-lock; generated by design/gen-sway.py). One square box over the
   wallpaper: the time and the date, the user name and the password field (a line, not a box). The
   wordmark floats at the bottom of the screen, outside the box. */
* {{
    font-family: "Inter", sans-serif;
    font-size: 15px;
}}
@define-color placeholder_text_color {placeholder};
window {{
    background-color: {A('ground')};
    background-image: url("{wall}");
    background-size: cover;
    background-position: center;
    color: {A('text')};
}}
#card {{
    background-color: {card_bg};
    border: 1px solid {A('line-strong')};
    border-radius: 0;
    padding: 34px 40px 26px 40px;
}}
#wordmark {{
    -gtk-icon-shadow: 0 2px 12px {logo_shadow};
}}
#user-label {{
    color: {A('text-muted')};
    font-size: 13px;
}}
entry {{
    background-color: transparent;
    background-image: none;
    color: {A('text')};
    caret-color: {A('accent-solid')};
    border: none;
    border-bottom: 1px solid {A('line-strong')};
    border-radius: 0;
    padding: 10px 2px 8px 2px;
    min-height: 22px;
    min-width: 316px;
    box-shadow: none;
}}
entry:focus {{
    border-bottom-color: {A('accent-solid')};
    box-shadow: none;
}}
entry:disabled {{
    opacity: 0.6;
}}
entry selection {{
    background-color: {A('accent-solid')};
    color: {A('on-accent')};
}}
#message-box #error-label, #warning-label {{
    color: {A('error')};
    font-size: 13px;
    min-height: 18px;
}}
#message-box label {{
    color: {A('text-muted')};
    font-size: 13px;
}}
#message-box #touch-label {{
    color: {A('text')};
}}
#switch {{
    background-color: transparent;
    background-image: none;
    color: {A('accent-solid')};
    border: none;
    border-radius: 0;
    padding: 4px 6px;
    box-shadow: none;
    text-shadow: none;
}}
#switch label {{
    color: {A('accent-solid')};
    font-size: 13px;
}}
#switch:hover {{
    opacity: 0.8;
}}
#clock-label {{
    color: {A('text')};
    font-size: 44px;
    font-weight: 300;
}}
#date-label {{
    color: {A('text-muted')};
    font-size: 13px;
}}
""")
    # the login screen: the same box, drawn by quarkos-greeter in cage. "12spx" is 12 px times the
    # panel scale (quarkos-greeter replaces it; cage does not scale clients). The login screen is
    # one machine setting (/etc/quarkos/theme.conf, dark by default), so each mode has its own file.
    write(f"{t}/greeter.css", f"""/* quarkos {g.NAME} {t} greeter (quarkos-greeter in cage). Generated by design/gen-sway.py from the design
   system tokens. The same square box as the lock screen (gtklock.css): the time and the date, two
   fields and a line for the message. The wordmark floats at the bottom of the screen. */
* {{
    font-family: "Inter", sans-serif;
    font-size: 15spx;
}}
@define-color placeholder_text_color {placeholder};
window#greeter {{
    background-color: {A('ground')};
    background-image: url("{wall}");
    background-size: cover;
    background-position: center;
    color: {A('text')};
}}
#card {{
    background-color: {card_bg};
    border: 1px solid {A('line-strong')};
    border-radius: 0;
    padding: 34spx 44spx 26spx 44spx;
}}
#wordmark {{
    -gtk-icon-shadow: 0 2spx 12spx {logo_shadow};
}}
entry {{
    background-color: transparent;
    background-image: none;
    color: {A('text')};
    caret-color: {A('accent-solid')};
    border: none;
    border-bottom: 1px solid {A('line-strong')};
    border-radius: 0;
    padding: 10spx 2spx 8spx 2spx;
    min-height: 22spx;
    box-shadow: none;
}}
entry:focus {{
    border-bottom-color: {A('accent-solid')};
    box-shadow: none;
}}
entry:disabled {{
    opacity: 0.6;
}}
entry selection {{
    background-color: {A('accent-solid')};
    color: {A('on-accent')};
}}
#message {{
    color: {A('error')};
    font-size: 13spx;
    min-height: 18spx;
}}
#message.hint {{
    color: {A('text-muted')};
}}
#message.touch {{
    color: {A('text')};
}}
#switch {{
    background-color: transparent;
    background-image: none;
    color: {A('accent-solid')};
    border: none;
    border-radius: 0;
    padding: 4spx 6spx;
    box-shadow: none;
    text-shadow: none;
}}
#switch label {{
    color: {A('accent-solid')};
    font-size: 13spx;
}}
#switch:hover {{
    opacity: 0.8;
}}
#clock {{
    color: {A('text')};
    font-size: 44spx;
    font-weight: 300;
}}
#date {{
    color: {A('text-muted')};
    font-size: 13spx;
}}
""")
print(f"desktop theme files written: {g.NAME}")
