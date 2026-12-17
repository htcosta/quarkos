# quarkos kitty tab bar: every tab is a square button (a space inside on each side), with one cell
# of bar between the tabs, and one cell of bar before the first tab, so the bar floats inside the
# window and never touches its border (the same space below it comes from tab_bar_margin_height in
# kitty.conf;
# kitty's own tab_bar_margin_width is 0: with this drawing it painted the first cell in the tab's
# colour).
# It draws with the colours kitty already chose for the tab (active_tab_*, inactive_tab_* of the
# current dark or light theme file), so it follows the theme.
# kitty.conf has `tab_bar_style custom`; without this file kitty falls back to its "fade" style.
# kitty calls draw_tab twice: once to measure (for_layout, with all the room there is) and once to
# draw, with exactly the width the first call used.
from kitty.fast_data_types import Screen
from kitty.tab_bar import DrawData, ExtraData, TabBarData, draw_title

CHROME = 3  # a space, a space, and one cell of bar after the tab


def draw_tab(draw_data: DrawData, screen: Screen, tab: TabBarData, before: int, max_title_length: int, index: int, is_last: bool, extra_data: ExtraData) -> int:
    tab_fg = screen.cursor.fg
    tab_bg = screen.cursor.bg
    lead = 0
    if index == 1:  # one cell of bar before the first tab
        screen.cursor.fg = 0
        screen.cursor.bg = 0
        screen.draw(" ")
        screen.cursor.fg = tab_fg
        screen.cursor.bg = tab_bg
        lead = 1
    room = max_title_length - CHROME - lead
    if room < 1:
        screen.draw("…")
        return screen.cursor.x
    screen.draw(" ")
    draw_title(draw_data, screen, tab, index, room)
    extra = screen.cursor.x - (before + lead + 1 + room)
    if extra > 0:
        screen.cursor.x -= extra + 1
        screen.draw("…")
    screen.draw(" ")
    screen.cursor.bold = screen.cursor.italic = False
    screen.cursor.fg = 0
    screen.cursor.bg = 0
    screen.draw(" ")
    return screen.cursor.x
