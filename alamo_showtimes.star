"""
Applet: Alamo Showtimes
Summary: Alamo Drafthouse showtimes
Description: Scrolling list of movies, posters and showtimes for one Alamo Drafthouse theater.
"""

load("http.star", "http")
load("render.star", "canvas", "render")
load("schema.star", "schema")
load("time.star", "time")

FEED_URL = "https://drafthouse.com/s/mother/v2/schedule/market/%s"
FEED_TTL = 600  # seconds
POSTER_TTL = 86400

# (market slug, cinema id, time zone, menu label, short header label)
THEATERS = [
    ("sf", "0801", "America/Los_Angeles", "San Francisco (New Mission)", "SF"),
    ("sf", "0803", "America/Los_Angeles", "Mountain View", "MTN VIEW"),
    ("sf", "0802", "America/Los_Angeles", "Santa Clara (Valley Fair)", "VALLEY FR"),
    ("los-angeles", "1701", "America/Los_Angeles", "Los Angeles (DTLA)", "DTLA"),
    ("austin", "0004", "America/Chicago", "Austin: South Lamar", "S LAMAR"),
    ("austin", "0008", "America/Chicago", "Austin: Mueller", "MUELLER"),
    ("austin", "0007", "America/Chicago", "Austin: Lakeline", "LAKELINE"),
    ("austin", "0003", "America/Chicago", "Austin: Village", "VILLAGE"),
    ("austin", "0006", "America/Chicago", "Austin: Slaughter Lane", "SLAUGHTER"),
    ("boston", "2901", "America/New_York", "Boston: Seaport", "SEAPORT"),
    ("charlottesville", "2401", "America/New_York", "Charlottesville", "CVILLE"),
    ("chicago", "1801", "America/Chicago", "Chicago: Wrigleyville", "WRIGLEY"),
    ("corpus-christi", "2001", "America/Chicago", "Corpus Christi", "CORPUS"),
    ("dc-metro-area", "1102", "America/New_York", "DC: Crystal City", "CRYSTAL"),
    ("dc-metro-area", "1101", "America/New_York", "DC: Bryant Street", "BRYANT ST"),
    ("dfw", "0702", "America/Chicago", "DFW: Cedars", "CEDARS"),
    ("dfw", "0707", "America/Chicago", "DFW: Denton", "DENTON"),
    ("dfw", "0706", "America/Chicago", "DFW: Lake Highlands", "HIGHLANDS"),
    ("dfw", "0703", "America/Chicago", "DFW: Las Colinas", "COLINAS"),
    ("dfw", "0701", "America/Chicago", "DFW: Richardson", "RICHARDSON"),
    ("denver", "0401", "America/Denver", "Denver: Littleton", "LITTLETON"),
    ("denver", "0402", "America/Denver", "Denver: Sloans Lake", "SLOANS LK"),
    ("denver", "0403", "America/Denver", "Denver: Westminster", "WESTMNSTR"),
    ("indianapolis", "3101", "America/New_York", "Indianapolis", "INDY"),
    ("laredo", "1501", "America/Chicago", "Laredo", "LAREDO"),
    ("nyc", "2101", "America/New_York", "NYC: Downtown Brooklyn", "BROOKLYN"),
    ("nyc", "2103", "America/New_York", "NYC: Lower Manhattan", "LOWER MAN"),
    ("nyc", "2102", "America/New_York", "NYC: Staten Island", "STATEN IS"),
    ("northern-virginia", "0501", "America/New_York", "N. Virginia: Loudoun", "LOUDOUN"),
    ("northern-virginia", "0502", "America/New_York", "N. Virginia: Woodbridge", "WOODBRDG"),
    ("omaha", "1601", "America/Chicago", "Omaha: La Vista", "LA VISTA"),
    ("raleigh", "2201", "America/New_York", "Raleigh", "RALEIGH"),
    ("san-antonio", "0202", "America/Chicago", "San Antonio: Park North", "PARK NORTH"),
    ("san-antonio", "0203", "America/Chicago", "San Antonio: Stone Oak", "STONE OAK"),
    ("springfield", "2301", "America/Chicago", "Springfield, MO", "SPRINGFLD"),
    ("st-louis", "2601", "America/Chicago", "St. Louis: City Foundry", "ST LOUIS"),
    ("twin-cities", "2501", "America/Chicago", "Twin Cities: Woodbury", "WOODBURY"),
    ("winchester", "0301", "America/New_York", "Winchester, VA", "WINCHSTR"),
    ("yonkers", "0901", "America/New_York", "Yonkers", "YONKERS"),
]

DEFAULT_THEATER = "0801"
DEFAULT_DAY = "0"
DEFAULT_SPEED = "80"

WHITE = "#ffffff"
TIME_COLOR = "#5cd6ff"
FILM_COLOR = "#ffc233"  # 35mm / 70mm
SOLD_COLOR = "#a33333"
DIM = "#333333"
HEADER_COLOR = "#ff3b30"

def layout():
    """Sizes for 64x32 and 128x64 displays."""
    if canvas.is2x():
        return struct_(font = "5x8", char_w = 5, line_h = 8, poster_w = 30, poster_h = 44, gap = 4, header_h = 10, time_gap = 5, step = 2)
    return struct_(font = "tom-thumb", char_w = 4, line_h = 6, poster_w = 15, poster_h = 22, gap = 2, header_h = 6, time_gap = 3, step = 1)

def struct_(**kwargs):
    return kwargs

def find_theater(cinema_id):
    for t in THEATERS:
        if t[1] == cinema_id:
            return t
    return THEATERS[0]

def target_day(tz, offset):
    now = time.now().in_location(tz)

    # Out-of-range days roll over into the next month. Noon avoids DST edges.
    return time.time(year = now.year, month = now.month, day = now.day + offset, hour = 12, location = tz)

def poster_url(presentation, w, h):
    show = presentation.get("show") or {}
    event = presentation.get("event") or {}
    images = show.get("posterImages") or []
    uri = None
    if images:
        uri = images[0].get("uri")
    if not uri:
        uri = (event.get("posterImage") or {}).get("uri")
    if not uri:
        return None

    # The image host resizes on request, so only fetch a thumbnail.
    return "%s?w=%d&h=%d&fit=crop&fm=png" % (uri.split("?")[0], w, h)

def title_of(presentation):
    show = presentation.get("show") or {}
    event = presentation.get("event") or {}
    return show.get("title") or event.get("title") or presentation.get("slug", "?")

def movies_for(data, cinema_id, date, now_utc):
    """Groups one day's sessions by movie, ordered by first showtime."""
    presentations = {}
    for p in data.get("presentations", []):
        presentations[p["slug"]] = p

    movies = {}
    for s in data.get("sessions", []):
        if s.get("cinemaId") != cinema_id or s.get("businessDateClt") != date:
            continue
        if s.get("isHidden") or s.get("status") == "PAST" or s.get("showTimeUtc", "") < now_utc:
            continue
        p = presentations.get(s.get("presentationSlug"))
        if not p:
            continue

        # Different presentations of one film (e.g. a special event) share a title.
        title = title_of(p)
        if title not in movies:
            movies[title] = {"title": title, "presentation": p, "shows": {}}

        fmt = s.get("formatSlug") or ""
        color = TIME_COLOR
        if s.get("status") == "SOLDOUT":
            color = SOLD_COLOR
        elif "35mm" in fmt or "70mm" in fmt:
            color = FILM_COLOR

        # Keyed by time, so two screens starting together show once.
        key = s["showTimeClt"]
        old = movies[title]["shows"].get(key)
        if old == None or old == SOLD_COLOR:
            movies[title]["shows"][key] = color

    result = []
    for m in movies.values():
        m["times"] = sorted(m["shows"].items())
        result.append(m)
    return sorted(result, key = lambda m: (m["times"][0][0], m["title"]))

def format_time(iso):
    """2026-12-26T18:15:00 -> 6:15. Morning shows get an 'a'."""
    hour = int(iso[11:13])
    suffix = "a" if hour < 12 else ""
    return "%d:%s%s" % (hour % 12 or 12, iso[14:16], suffix)

def wrap(text, width, max_lines):
    lines = []
    line = ""
    for word in text.split(" "):
        chars = list(word.codepoints())
        candidate = word if not line else line + " " + word
        if len(list(candidate.codepoints())) <= width:
            line = candidate
            continue
        if line:
            lines.append(line)

        # Break words that are longer than a whole line.
        for _ in range(len(chars) // width):
            if len(chars) <= width:
                break
            lines.append("".join(chars[:width]))
            chars = chars[width:]
        line = "".join(chars)
    if line:
        lines.append(line)
    return lines[:max_lines]

def time_rows(times, text_w, lay):
    rows = []
    row = []
    used = 0
    for iso, color in times:
        label = format_time(iso)
        w = len(label) * lay["char_w"]
        if row and used + lay["time_gap"] + w > text_w:
            rows.append(row)
            row = []
            used = 0
        if row:
            used += lay["time_gap"]
            row.append(render.Box(width = lay["time_gap"], height = 1))
        row.append(render.Text(label, font = lay["font"], color = color))
        used += w
    if row:
        rows.append(row)
    return rows

def poster(movie, lay):
    url = poster_url(movie["presentation"], lay["poster_w"], lay["poster_h"])
    if url:
        res = http.get(url, ttl_seconds = POSTER_TTL)
        if res.status_code == 200:
            return render.Image(src = res.body(), width = lay["poster_w"], height = lay["poster_h"])
    return render.Box(width = lay["poster_w"], height = lay["poster_h"], color = DIM)

def movie_block(movie, width, lay):
    """Returns (widget, height) for one movie."""
    text_x = lay["poster_w"] + lay["gap"]
    text_w = width - text_x
    title = wrap(movie["title"], text_w // lay["char_w"], 3)
    rows = time_rows(movie["times"], text_w, lay)

    lines = [render.Text(t, font = lay["font"], color = WHITE) for t in title]
    lines += [render.Row(children = r) for r in rows]

    # At least as tall as the poster.
    height = max(lay["poster_h"], len(lines) * lay["line_h"]) + lay["gap"]
    widget = render.Box(
        width = width,
        height = height,
        child = render.Column(
            expanded = True,
            children = [
                render.Row(
                    expanded = True,  # keeps every poster flush left
                    children = [
                        poster(movie, lay),
                        render.Box(width = lay["gap"], height = 1),
                        render.Column(children = lines),
                    ],
                ),
            ],
        ),
    )
    return widget, height

def window(blocks, offset, width, view_h):
    """The part of the list visible after scrolling down `offset` pixels."""
    visible = []
    top = 0
    skip = 0
    for widget, h in blocks:
        if top + h > offset and top < offset + view_h:
            if not visible:
                skip = offset - top
            visible.append(widget)
        top += h
    return render.Stack(
        children = [
            render.Box(width = width, height = view_h),
            render.Padding(pad = (0, -skip, 0, 0), child = render.Column(children = visible)),
        ],
    )

def scroller(blocks, width, view_h, lay):
    total = 0
    for _, h in blocks:
        total += h
    distance = max(0, total - lay["gap"] - view_h)
    if distance == 0:
        return window(blocks, 0, width, view_h)

    # Pixlet stops at 2000 frames, so take bigger steps on very long lists.
    step = max(lay["step"], (distance + 1799) // 1800)
    offsets = [0] * 25  # hold at the top
    offsets += list(range(step, distance, step))
    offsets += [distance] * 25  # and at the bottom

    frames = []
    last = None
    frame = None
    for o in offsets:
        if o != last:
            frame = window(blocks, o, width, view_h)
            last = o
        frames.append(frame)
    return render.Animation(children = frames)

def header(label, lay):
    return render.Box(
        width = canvas.width(),
        height = lay["header_h"],
        child = render.Text(label, font = lay["font"], color = HEADER_COLOR),
    )

def screen(label, body, delay, lay):
    return render.Root(
        delay = delay,
        show_full_animation = True,
        child = render.Column(children = [header(label, lay), body]),
    )

def message(label, text, lay):
    body = render.Box(
        width = canvas.width(),
        height = canvas.height() - lay["header_h"],
        child = render.WrappedText(text, font = lay["font"], align = "center"),
    )
    return screen(label, body, 100, lay)

def main(config):
    lay = layout()
    market, cinema_id, tz, _, short = find_theater(config.get("theater") or DEFAULT_THEATER)
    offset = int(config.get("day") or DEFAULT_DAY)
    delay = int(config.get("speed") or DEFAULT_SPEED)

    day = target_day(tz, offset)
    day_label = ["TODAY", "TMRW"][offset] if offset < 2 else day.format("Mon").upper()
    label = "%s %s" % (short, day_label)

    res = http.get(FEED_URL % market, ttl_seconds = FEED_TTL)
    if res.status_code != 200:
        return message(label, "Alamo error %d" % res.status_code, lay)

    now_utc = time.now().in_location("UTC").format("2006-01-02T15:04:05")
    movies = movies_for(res.json().get("data", {}), cinema_id, day.format("2006-01-02"), now_utc)
    if not movies:
        return message(label, "No more shows" if offset == 0 else "No shows listed", lay)

    width = canvas.width()
    blocks = [movie_block(m, width, lay) for m in movies]
    body = scroller(blocks, width, canvas.height() - lay["header_h"], lay)
    return screen(label, body, delay, lay)

def get_schema():
    return schema.Schema(
        version = "1",
        fields = [
            schema.Dropdown(
                id = "theater",
                name = "Theater",
                desc = "Alamo Drafthouse location",
                icon = "locationDot",
                default = DEFAULT_THEATER,
                options = [schema.Option(display = t[3], value = t[1]) for t in THEATERS],
            ),
            schema.Dropdown(
                id = "day",
                name = "Day",
                desc = "Which day's showtimes",
                icon = "calendar",
                default = DEFAULT_DAY,
                options = [
                    schema.Option(display = "Today", value = "0"),
                    schema.Option(display = "Tomorrow", value = "1"),
                    schema.Option(display = "Day after tomorrow", value = "2"),
                ],
            ),
            schema.Dropdown(
                id = "speed",
                name = "Scroll speed",
                desc = "How fast the list scrolls",
                icon = "gaugeHigh",
                default = DEFAULT_SPEED,
                options = [
                    schema.Option(display = "Slow", value = "120"),
                    schema.Option(display = "Normal", value = "80"),
                    schema.Option(display = "Fast", value = "50"),
                ],
            ),
        ],
    )
